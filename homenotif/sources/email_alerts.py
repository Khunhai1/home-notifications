"""Reads the portals' own saved-search alert emails over IMAP and extracts the listings.

Listings are recognised by their links: a link to a known portal whose path contains
a numeric listing id. The details (price, rooms ...) come from the text of those links
and everything between the first and the last link to the same listing.
"""
import email
import email.policy
import imaplib
import logging
import os
import re
import time
from datetime import date, timedelta
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from urllib.parse import parse_qsl, urlsplit

from ..matching import parse_area, parse_rent, parse_rooms, parse_zip
from ..models import Listing
from . import http_client

log = logging.getLogger(__name__)

PORTALS = {
    "immoscout24.ch": "immoscout24",
    "homegate.ch": "homegate",
    "comparis.ch": "comparis",
    "newhome.ch": "newhome",
    "flatfox.ch": "flatfox",
    "anibis.ch": "anibis",
}
SKIP_RE = re.compile(
    r"unsubscribe|abmelden|abbestellen|d[ée]sabonn|d[ée]sinscri|disiscri|preferences|einstellungen|"
    r"supprimer|l[öo]schen|deaktivieren|d[ée]sactiver|delete|"
    r"privacy|datenschutz|impressum", re.I)
LISTING_HINT_RE = re.compile(r"CHF|Fr\.|zimmer|pi[eè]ce|locali|rooms|m²|m2", re.I)
ADDRESS_RE = re.compile(r"(\S.*?)[\s,]+[1-9]\d{3}\s+([A-ZÀ-Ý][^\d,]+)")  # "Rue Neuve 3, 1700 Fribourg"
MIN_PHOTO = 60  # pixels
MAX_RESOLVES = 30
MAX_HOPS = 5
DAYS = 7  # how far back to look for alerts
DONE = "HomenotifDone"  # IMAP keyword on the alerts already imported: opening a mail yourself must not hide it
ATTEMPTS = 3  # the mail server sometimes drops the connection


class _Links(HTMLParser):
    """Collects (href, visible text, picture, start, end) for every <a>; start and end are positions in `texts`."""

    def __init__(self):
        super().__init__()
        self.links = []
        self.texts = []  # all visible text of the mail, in order
        self._hidden = None
        self._href = None
        self._text = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in ("style", "script", "title"):
            self._hidden = tag
        if tag == "a" and attrs.get("href"):
            self._href, self._text, self._image, self._start = attrs["href"], [], "", len(self.texts)
        elif tag == "img" and self._href:
            if attrs.get("alt"):
                self._text.append(attrs["alt"])
            if not self._image and _is_photo(attrs):
                self._image = attrs["src"]

    def handle_data(self, data):
        if self._hidden:
            return
        self.texts.append(data)
        if self._href:
            self._text.append(data)

    def handle_endtag(self, tag):
        if tag == self._hidden:
            self._hidden = None
        if tag == "a" and self._href:
            self.links.append((self._href, _squash(self._text), self._image, self._start, len(self.texts)))
            self._href = None


def _is_photo(attrs):
    """A picture on the web (not one attached to the mail), and not a small icon or a tracking pixel."""
    sizes = [int(m[0]) for k in ("width", "height") if (m := re.match(r"\d+(?!\d*\s*%)", attrs.get(k) or ""))]
    return (attrs.get("src") or "").startswith("https://") and all(size >= MIN_PHOTO for size in sizes)


def _squash(texts):
    return " ".join(" ".join(texts).split())


def _is_site(url):
    """A page of the portal itself, as opposed to a tracking link."""
    host = (urlsplit(url).hostname or "").lower()
    return host.removeprefix("www.") in PORTALS


def _portal(host):
    host = (host or "").lower()
    for domain, name in PORTALS.items():
        if host == domain or host.endswith("." + domain):
            return name
    return None


def listing_ref(url, _nested=False):
    """(source, listing id, clean url) if the url points at a listing, else None."""
    parts = urlsplit(url)
    source = _portal(parts.hostname)
    if source:
        ids = [seg for seg in parts.path.split("/") if seg.isdigit() and len(seg) >= 5]
        if ids:
            return source, ids[-1], f"https://{parts.hostname}{parts.path}"
    if not _nested:
        # tracking links often carry the real target in a query parameter
        for _, value in parse_qsl(parts.query):
            if value.startswith("http"):
                ref = listing_ref(value, _nested=True)
                if ref:
                    return ref
    return None


def _resolve(url, client):
    """Follow a tracking link's redirects until it reveals a listing url. Never opens a page of
    the portal itself: it could be the one that deletes the alert."""
    for _ in range(MAX_HOPS):
        if _is_site(url) or not url.startswith("http"):
            return None
        try:
            r = client.get(url, follow_redirects=False)
        except Exception:
            return None
        url = r.headers.get("location")
        if not r.is_redirect or not url:
            return None
        url = str(r.url.join(url))
        ref = listing_ref(url)
        if ref:
            return ref
    return None


def parse_html(html, from_portal=False, client=None, published_at=""):
    parser = _Links()
    parser.feed(html)
    found = {}  # (source, id) -> {"url", "texts": link texts, "image", "start", "end"}
    resolves = 0
    for href, text, image, start, end in parser.links:
        if SKIP_RE.search(href) or SKIP_RE.search(text):
            continue
        ref = listing_ref(href)
        if not ref and client and from_portal and resolves < MAX_RESOLVES:
            resolves += 1
            ref = _resolve(href, client)
        if ref:
            entry = found.setdefault(ref[:2], {"url": ref[2], "texts": [], "image": "", "start": start})
            entry["end"] = end
            entry["image"] = entry["image"] or image
            if text and text not in entry["texts"]:
                entry["texts"].append(text)
    starts = [entry["start"] for entry in found.values()]
    for (source, source_id), entry in found.items():
        # Some portals (Homegate) write the price and rooms next to the links, not inside them.
        # Stop where another listing begins, so that its details are never mixed in.
        end = min([entry["end"], *(s for s in starts if s > entry["start"])])
        context = _squash(entry["texts"] + parser.texts[entry["start"]:end])
        titles = [t for t in entry["texts"] if len(t) <= 150]
        address = next((m for t in titles if not LISTING_HINT_RE.search(t) and (m := ADDRESS_RE.fullmatch(t))), None)
        yield Listing(
            source=source,
            source_id=source_id,
            url=entry["url"],
            title=max(titles, key=len) if titles else f"New listing on {source}",
            description=context[:1000],
            rent=parse_rent(context),
            rooms=parse_rooms(context),
            area=parse_area(context),
            zipcode=parse_zip(context),
            street=address[1] if address else "",
            city=address[2].strip() if address else "",
            image_url=entry["image"],
            published_at=published_at,
        )


def parse_message(msg, client=None):
    body = msg.get_body(preferencelist=("html",))
    if body is None:
        return
    sender = str(msg.get("From", ""))
    from_portal = any(domain in sender.lower() for domain in PORTALS)
    try:
        published = parsedate_to_datetime(str(msg["Date"])).isoformat()
    except (TypeError, ValueError):
        published = ""
    yield from parse_html(body.get_content(), from_portal, client, published)


def _imap_date(day):
    months = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()  # strftime("%b") depends on the locale
    return f"{day.day}-{months[day.month - 1]}-{day.year}"


def fetch(cfg, known_ids=None):
    c = cfg["email_alerts"]
    password = os.environ.get(c["password_env"])
    if not password:
        raise RuntimeError(f"email_alerts: environment variable {c['password_env']} is not set")
    for attempt in range(1, ATTEMPTS + 1):
        try:
            yield from _read_mailbox(c, password)  # reading a mail twice is harmless: known listings are ignored
            return
        except (imaplib.IMAP4.abort, OSError):  # a refused login is another error, and is not retried
            if attempt == ATTEMPTS:
                raise
            log.warning("email alerts: the mail server dropped the connection, trying again")
            time.sleep(5 * attempt)


def _read_mailbox(c, password):
    with imaplib.IMAP4_SSL(c["host"], timeout=30) as imap, http_client() as client:
        imap.login(c["user"], password)
        imap.select(c["folder"])
        since = _imap_date(date.today() - timedelta(days=DAYS))
        _, data = imap.search(None, "UNKEYWORD", DONE, "SINCE", since)
        nums = data[0].split()
        alerts = 0
        for num in nums:
            _, parts = imap.fetch(num, "(BODY.PEEK[])")  # PEEK: leaves the mail unread
            msg = email.message_from_bytes(parts[0][1], policy=email.policy.default)
            listings = list(parse_message(msg, client))
            yield from listings
            if listings:  # only now, once they are stored; other mails (activation links ...) stay unread for you
                imap.store(num, "+FLAGS", f"(\\Seen {DONE})")
                alerts += 1
        log.info("email alerts: %d mails to check, %d with listings", len(nums), alerts)
