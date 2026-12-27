import logging

import httpx

from homenotif import cli, config, db, notify, npa
from homenotif.matching import evaluate, fingerprint, matches, parse_rent, parse_rooms, parse_street, same_flat
from homenotif.models import Listing
from homenotif.safelog import describe
from homenotif.sources import email_alerts
from homenotif.sources.email_alerts import listing_ref, parse_html

SEARCH = {"min_rent": 0, "min_area": 0, "min_rooms": 2.5, "max_rooms": 4.5, "max_rent": 2500, "exclude_keywords": ["WG"]}
CFG = {"search": SEARCH, "zones": [{"name": "City", "npa": [3011]}, {"name": "Around", "npa": [3072, 3084]}]}

ALERT_HTML = """
<a href="https://www.homegate.ch/mieten/4001234567?utm_source=alert"><img src="x.jpg" alt=""></a>
<a href="https://www.homegate.ch/mieten/4001234567?utm_source=alert">Helle 3.5-Zimmer-Wohnung mit Balkon</a>
<a href="https://www.homegate.ch/mieten/4001234567">CHF 2'150.– · 3.5 Zimmer · 82 m² · 3007 Bern</a>
<a href="https://click.mail.example/?u=https%3A%2F%2Fwww.comparis.ch%2Fimmobilien%2Fmarktplatz%2Fdetails%2Fshow%2F37536669">
  4.5 Zimmer, CHF 2400</a>
<a href="https://www.homegate.ch/unsubscribe/99999999">Abmelden</a>
<a href="https://www.homegate.ch/mieten/wohnung/ort-bern/trefferliste">Alle Treffer</a>
"""


def flat(**kw):
    return Listing(**({"source": "flatfox", "source_id": "1", "url": "u", "title": "Nice flat"} | kw))


def test_parsers():
    assert parse_rooms("Schöne 3,5-Zimmer-Wohnung") == 3.5
    assert parse_rooms("Appartement 4 pièces") == 4
    assert parse_rooms("Studio in Orbe") == 1
    assert parse_rent("CHF 2'150.– pro Monat") == 2150
    assert parse_rent("1'870.- pro Monat") == 1870
    assert parse_rent("CHF 950") == 950


def test_logs_do_not_reveal_the_search(caplog, capsys):
    caplog.set_level(logging.INFO)
    listing = {"zone": 1, "source": "flatfox", "rent": 1234, "rooms": 3, "zipcode": 3011, "city": "Bern",
               "title": "Secret flat", "url": "https://example.com/1"}
    notify.send({"notify": {"enabled": False}}, [listing], "1 new flat matching your search")
    out = caplog.text + "".join(capsys.readouterr())
    assert "1 new flat" in out
    assert not any(secret in out for secret in ("Secret", "1234", "1'234", "3011", "Bern", "example.com"))

    response = httpx.Response(500, request=httpx.Request("GET", "https://example.com/?south=46.7"))
    try:
        response.raise_for_status()
    except httpx.HTTPStatusError as e:
        assert describe(e).startswith("HTTPStatusError 500") and "46.7" not in describe(e)


def test_email_is_sent_through_kmail(monkeypatch):
    sent = []

    class FakeSMTP:
        def __init__(self, host, port, timeout):
            sent.append((host, port))
        def __enter__(self):
            return self
        def __exit__(self, *exc):
            pass
        def starttls(self):
            sent.append("tls")
        def login(self, user, password):
            sent.append((user, password))
        def send_message(self, msg):
            sent.append(msg)

    monkeypatch.setattr(notify.smtplib, "SMTP", FakeSMTP)
    for name in ("HOST", "PORT", "FROM"):
        monkeypatch.delenv(f"HOMENOTIF_SMTP_{name}", raising=False)
    monkeypatch.setenv("HOMENOTIF_SMTP_USER", "alerts@example.com")
    monkeypatch.setenv("HOMENOTIF_SMTP_PASSWORD", "pw")
    settings = {"search": SEARCH, "zones": [], "anibis_urls": [], "notify_to": "me@example.com"}
    monkeypatch.setattr(db, "load_settings", lambda conn: settings)
    listing = {"zone": None, "source": "flatfox", "rent": 1234, "rooms": 3, "area": 60, "zipcode": 3011, "city": "Bern",
               "street": "", "title": "Nice flat", "url": "https://example.com/1", "image_url": "", "published_at": "",
               "first_seen": None}
    notify.send(config.load(None), [listing], "1 new flat")
    assert sent[:3] == [("mail.infomaniak.com", 587), "tls", ("alerts@example.com", "pw")]
    assert sent[3]["To"] == "me@example.com" and sent[3]["From"] == "alerts@example.com"
    assert "Nice flat" in sent[3].as_string()


def test_matches():
    assert matches(flat(rent=2000, rooms=3.5), SEARCH)
    assert not matches(flat(rent=2600, rooms=3.5), SEARCH)
    assert not matches(flat(rent=2000, rooms=1.5), SEARCH)
    assert not matches(flat(rent=2000, rooms=3.5, title="Zimmer in WG"), SEARCH)
    assert matches(flat(), SEARCH)  # unknown values pass


def test_zones():
    assert evaluate(flat(rent=2000, rooms=3.5, zipcode=3011), CFG) == (True, 1)
    assert evaluate(flat(rent=2000, rooms=3.5, zipcode=3084), CFG) == (True, 2)
    assert evaluate(flat(rent=2000, rooms=3.5, zipcode=8001), CFG) == (False, None)  # Zurich
    assert evaluate(flat(rent=2600, rooms=3.5, zipcode=3011), CFG) == (False, 1)
    assert evaluate(flat(rent=2000, rooms=3.5), CFG) == (True, None)  # unknown postcode passes
    assert "Ostermundigen" in npa.localities(3072)
    south, west, north, east = npa.bbox([3011, 3084])
    assert south < 46.93 < 46.95 < north and west < 7.44 < 7.45 < east


def test_listing_ref():
    assert listing_ref("https://www.immoscout24.ch/rent/4001999888?x=1") == (
        "immoscout24", "4001999888", "https://www.immoscout24.ch/rent/4001999888")
    assert listing_ref("https://flatfox.ch/de/flat/3007-bern/86543406/")[:2] == ("flatfox", "86543406")
    assert listing_ref("https://www.homegate.ch/mieten/wohnung/ort-bern/trefferliste") is None
    assert listing_ref("https://evil.example/homegate.ch/4001234567") is None


def test_alert_email():
    found = {l.source: l for l in parse_html(ALERT_HTML)}
    assert set(found) == {"homegate", "comparis"}
    h = found["homegate"]
    assert (h.source_id, h.rent, h.rooms, h.area, h.zipcode) == ("4001234567", 2150, 3.5, 82, 3007)
    assert h.url == "https://www.homegate.ch/mieten/4001234567"
    assert found["comparis"].source_id == "37536669" and found["comparis"].rent == 2400


class FakeClient:
    """Answers like SendGrid; opening a page of the portal is an error."""
    def __init__(self, targets):
        self.targets = targets

    def get(self, url, follow_redirects):
        assert "homegate.ch" not in url, "opened a page of the portal"
        return httpx.Response(302, headers={"location": self.targets[url]}, request=httpx.Request("GET", url))


def test_homegate_layout():
    """Tracking links only, with the price, size and rooms next to the links; then the search criteria."""
    def block(n, price, street, zip_town, size, rooms):
        return (f'<a href="https://t.example/img{n}"><img src="https://t.example/i.png" width="16"><img src="https://media.example/{n}.jpg" width="100%" alt=""></a><td>CHF {price}.–</td>'
                f'<a href="https://t.example/addr{n}"><span>{street}</span><span>{zip_town}</span></a>'
                f'<td>{size} m<sup>2</sup></td><td>{rooms} pièces</td><a href="https://t.example/go{n}">Découvrir l\'annonce</a>')

    html = ("<title>9 pièces</title><td>Nouvelle annonce</td>"
            + block(1, "1’450", "Rte Haute-Rive 9", "1723 Marly", 78, "3.5")
            + block(2, "1’700", "Rue Neuve 4", "1700 Fribourg", 91, 4)
            + '<td>Pièces: min 2, max 4.5</td><td>max CHF 1’800.–</td>'
              '<a href="https://t.example/manage">Gérer l’alerte</a><a href="https://t.example/del">Supprimer l’alerte</a>')
    targets = {f"https://t.example/{k}{n}": f"https://www.homegate.ch/louer/400000000{n}?utm=x"
               for n in (1, 2) for k in ("img", "addr", "go")}
    targets["https://t.example/manage"] = "https://www.homegate.ch/alerts/manage"
    a, b = parse_html(html, from_portal=True, client=FakeClient(targets))
    assert (a.source, a.source_id, a.rent, a.rooms, a.area, a.zipcode) == ("homegate", "4000000001", 1450, 3.5, 78, 1723)
    assert (a.street, a.city, a.title) == ("Rte Haute-Rive 9", "Marly", "Rte Haute-Rive 9 1723 Marly")
    assert (b.source_id, b.rent, b.rooms, b.area, b.zipcode, b.street) == ("4000000002", 1700, 4, 91, 1700, "Rue Neuve 4")
    assert (a.image_url, b.image_url) == ("https://media.example/1.jpg", "https://media.example/2.jpg")  # not the icon


def test_dropped_mail_connection_is_retried(monkeypatch):
    tries = []

    def read(c, password):
        tries.append(1)
        if len(tries) < 3:
            raise email_alerts.imaplib.IMAP4.abort("dropped")
        yield "listing"

    monkeypatch.setattr(email_alerts, "_read_mailbox", read)
    monkeypatch.setattr(email_alerts.time, "sleep", lambda s: None)
    monkeypatch.setenv("PW", "x")
    assert list(email_alerts.fetch({"email_alerts": {"password_env": "PW"}})) == ["listing"]
    assert len(tries) == 3


def test_only_mails_with_listings_are_marked_read(monkeypatch):
    def mail(html):
        return f"From: alert@homegate.ch\r\nContent-Type: text/html; charset=utf-8\r\n\r\n{html}".encode()

    mails = {b"1": mail('<a href="https://www.homegate.ch/activate?token=abc">Activate</a>'),
             b"2": mail('<a href="https://www.homegate.ch/rent/4001234567">CHF 2150.- 3.5 rooms</a>'),
             b"3": mail('<a href="https://www.anibis.ch/fr/vi/12345678">CHF 1400.- 3 pièces</a>')}
    seen = []

    class FakeIMAP:
        def __init__(self, host, timeout): pass
        def __enter__(self): return self
        def __exit__(self, *exc): pass
        def login(self, user, password): pass
        def select(self, folder): pass
        def search(self, *args):
            assert "UNSEEN" not in args  # a mail you opened first still counts
            return "OK", [b" ".join(mails)]
        def fetch(self, num, what):
            assert "PEEK" in what
            return "OK", [(b"", mails[num])]
        def store(self, num, *args):
            assert email_alerts.DONE in args[1]
            seen.append(num)

    monkeypatch.setattr(email_alerts.imaplib, "IMAP4_SSL", FakeIMAP)
    monkeypatch.setenv("PW", "x")
    cfg = {"email_alerts": {"host": "h", "user": "u", "password_env": "PW", "folder": "INBOX"}}
    found = [(l.source, l.source_id, l.rent) for l in email_alerts.fetch(cfg)]
    assert found == [("homegate", "4001234567", 2150), ("anibis", "12345678", 1400)]
    assert seen == [b"2", b"3"]


def test_db_dedup_and_notify(conn):
    a = flat(rent=2150, rooms=3.5, zipcode=3007)
    b = flat(source="homegate", source_id="9", rent=2150, rooms=3.5, zipcode=3007)
    assert fingerprint(a) == fingerprint(b)
    assert db.insert(conn, a, True, 1, silent=False)
    assert not db.insert(conn, a, True, 1, silent=False)
    assert db.insert(conn, b, True, 1, silent=False)
    pending = db.pending(conn)
    assert [r["source"] for r in pending] == ["flatfox"]  # the duplicate is not announced
    db.mark_notified(conn, [r["id"] for r in pending])
    assert db.pending(conn) == []
    dup = conn.execute("SELECT duplicate_of FROM listings WHERE source = 'homegate'").fetchone()
    assert dup["duplicate_of"] == pending[0]["id"]


def test_same_flat():
    assert parse_street("Rte de la Glâne 114") == parse_street("Route de la glane 114") == ("route glane", "114")
    assert parse_street("Rue de l’Hôpital 35a") == parse_street("rue de l'Hôpital 35 A")
    assert parse_street("Bahnhofstr. 5") == parse_street("Bahnhofstrasse 5")
    assert parse_street(None) == ("", "")

    def same(street_a, area_a, street_b, area_b, other_site=False):
        return same_flat({"source": "flatfox", "street": street_a, "area": area_a},
                         {"source": "homegate" if other_site else "flatfox", "street": street_b, "area": area_b})

    assert same("Rue A 1", None, "Rue A 1", 50) == 2
    assert not same("Rue A 1", 50, "Rue B 1", 50, other_site=True)
    assert not same("Rue A 1", 50, "Rue A 2", 50, other_site=True)
    assert same("Rue A", 50, "Rue A 2", 51) == 1  # house number missing: the size decides
    assert same("", 50, "Rue A 1", 50) and not same("", 50, "Rue A 1", 60, other_site=True)
    assert same("", None, "Rue A 1", 60, other_site=True) and not same("", None, "Rue A 1", 60)


def duplicates(conn):
    rows = conn.execute("SELECT d.source_id AS dup, o.source_id AS original FROM listings d "
                        "JOIN listings o ON o.id = d.duplicate_of ORDER BY d.id")
    return [(r["dup"], r["original"]) for r in rows]


def test_different_addresses_are_not_merged(conn):
    base = {"rent": 1400, "rooms": 2.5, "zipcode": 3011}
    for source_id, street, area in (("1", "Rue A 1", 50), ("2", "Rue B 2", 50), ("3", "rue b 2", None)):
        db.insert(conn, flat(source_id=source_id, street=street, area=area, **base), True, 1, silent=False)
    # no address: could be either, joins the one whose size fits every listing in the group
    db.insert(conn, flat(source="homegate", source_id="4", area=80, **base), True, 1, silent=False)
    assert duplicates(conn) == [("3", "2")]
    assert [r["source_id"] for r in db.pending(conn)] == ["1", "2", "4"]


def test_remerge(conn):
    base = {"rent": 1400, "rooms": 2.5, "zipcode": 3011}
    for source_id, street in (("1", "Rue A 1"), ("2", "Rue B 2"), ("3", "Rue B 2")):
        db.insert(conn, flat(source_id=source_id, street=street, **base), True, 1, silent=False)
    conn.execute("UPDATE listings SET duplicate_of = (SELECT id FROM listings WHERE source_id = '1'), notified_at = NULL "
                 "WHERE source_id <> '1'")  # what the old rule did
    db.mark_notified(conn, [])
    conn.execute("UPDATE listings SET notified_at = now()")
    assert db.remerge(conn) == (1, 0)
    assert duplicates(conn) == [("3", "2")]
    assert db.pending(conn) == [] and db.remerge(conn) == (0, 0)


def test_homegate_id_merges_despite_different_details(conn):
    db.insert(conn, flat(rent=1420, rooms=2, zipcode=3011, homegate_id="400"), True, 1, silent=False)
    db.insert(conn, flat(source="homegate", source_id="400", rent=1420, rooms=2.5, zipcode=3011), True, 1, silent=False)
    db.insert(conn, flat(source="homegate", source_id="500", rent=990, rooms=3, zipcode=3011), True, 1, silent=False)
    db.insert(conn, flat(source_id="2", rent=1000, rooms=3.5, zipcode=3011, homegate_id="500"), True, 1, silent=False)
    assert duplicates(conn) == [("400", "1"), ("2", "500")]
    assert db.remerge(conn) == (0, 0)
    conn.execute("UPDATE listings SET duplicate_of = NULL")
    assert db.remerge(conn) == (0, 2)
    assert duplicates(conn) == [("400", "1"), ("2", "500")]


def test_tags_are_stored_and_refreshed(conn):
    db.insert(conn, flat(description="Balcon. Pas de place de parc.", floor=2, features=["lift"]), True, 1, silent=False)
    stored = lambda: conn.execute("SELECT tags FROM listings").fetchone()["tags"]
    first = stored()
    assert {k: v["value"] for k, v in first.items()} == {"floor": 2, "balcony": True, "parking": False, "lift": True}
    assert db.retag(conn) == 0
    conn.execute("UPDATE listings SET tags = '{}'")
    assert db.retag(conn) == 1 and stored() == first


def test_flatfox_takes_over_from_homegate(conn):
    base = {"rent": 1400, "rooms": 2.5, "zipcode": 3011}
    db.insert(conn, flat(source="homegate", source_id="400", **base), True, 1, silent=False)
    db.insert(conn, flat(source="anibis", source_id="7", **base), True, 1, silent=False)
    db.mark_notified(conn, [r["id"] for r in db.pending(conn)])
    conn.execute("UPDATE listings SET status = 'favorite', first_seen = now() - interval '5 days' WHERE source_id = '400'")
    db.insert(conn, flat(source_id="1", **base), True, 1, silent=False)
    assert duplicates(conn) == [("7", "400"), ("1", "400")]
    assert db.choose_originals(conn) == 1 and db.choose_originals(conn) == 0
    assert duplicates(conn) == [("400", "1"), ("7", "1")]
    assert db.pending(conn) == []  # announced already
    main = conn.execute("SELECT status, first_seen < now() - interval '4 days' AS old FROM listings WHERE source_id = '1'").fetchone()
    assert (main["status"], main["old"]) == ("favorite", True)
    assert db.remerge(conn) == (0, 0) and duplicates(conn) == [("400", "1"), ("7", "1")]


def test_new_flat_on_two_sites_is_announced_once_from_flatfox(conn):
    base = {"rent": 1400, "rooms": 2.5, "zipcode": 3011}
    db.insert(conn, flat(source="homegate", source_id="400", **base), True, 1, silent=False)
    db.insert(conn, flat(source_id="1", **base), True, 1, silent=False)
    db.choose_originals(conn)
    assert [r["source"] for r in db.pending(conn)] == ["flatfox"]


def test_an_ad_that_fits_is_not_replaced_by_one_that_does_not(conn):
    db.insert(conn, flat(source="homegate", source_id="400", rent=1400, rooms=2.5, zipcode=3011), True, 1, silent=False)
    db.insert(conn, flat(rent=1400, rooms=1.5, zipcode=3011, homegate_id="400"), False, 1, silent=False)
    assert duplicates(conn) == [("1", "400")] and db.choose_originals(conn) == 0


def offline(conn):
    return {r["source_id"] for r in conn.execute("SELECT source_id FROM listings WHERE offline_since IS NOT NULL")}


def hours_later(conn):
    conn.execute("UPDATE listings SET missing_since = missing_since - interval '4 hours'")


def test_offline_after_two_checks_and_back(conn):
    for source_id in ("1", "2"):
        db.insert(conn, flat(source_id=source_id), True, 1, silent=False)
    db.insert(conn, flat(source="homegate", source_id="3"), True, 1, silent=False)
    assert db.mark_online(conn, "flatfox", {"1"}) == (0, 0)
    assert db.mark_online(conn, "flatfox", {"1"}) == (0, 0)  # "Check now" right after: too soon to be sure
    hours_later(conn)
    assert db.mark_online(conn, "flatfox", {"1"}) == (1, 0)
    assert offline(conn) == {"2"}  # not the Homegate one: we can't know
    assert [r["source_id"] for r in db.pending(conn)] == ["1", "3"]
    assert db.mark_online(conn, "flatfox", {"1", "2"}) == (0, 1) and offline(conn) == set()


def test_found_again_before_the_second_check(conn):
    db.insert(conn, flat(), True, 1, silent=False)
    db.mark_online(conn, "flatfox", {"9"})
    hours_later(conn)
    assert db.mark_online(conn, "flatfox", {"1"}) == (0, 0)
    assert db.mark_online(conn, "flatfox", {"9"}) == (0, 0) and offline(conn) == set()


def test_online_ad_replaces_the_offline_one(conn):
    base = {"rent": 1400, "rooms": 2.5, "zipcode": 3011, "street": "Rue A 1"}
    for source_id in ("1", "2"):
        db.insert(conn, flat(source_id=source_id, **base), True, 1, silent=False)
    db.mark_online(conn, "flatfox", {"2"})
    hours_later(conn)
    db.mark_online(conn, "flatfox", {"2"})
    assert db.choose_originals(conn) == 1 and duplicates(conn) == [("1", "2")]


def test_flat_advertised_again_is_news(conn):
    base = {"rent": 1400, "rooms": 2.5, "zipcode": 3011, "street": "Rue A 1", "homegate_id": "400"}
    db.insert(conn, flat(**base), True, 1, silent=False)
    db.insert(conn, flat(source="homegate", source_id="400", rent=1400, rooms=2.5, zipcode=3011), True, 1, silent=False)
    db.mark_notified(conn, [r["id"] for r in db.pending(conn)])
    db.mark_online(conn, "flatfox", {"9"})
    hours_later(conn)
    db.mark_online(conn, "flatfox", {"9"})
    db.insert(conn, flat(source_id="2", **base), True, 1, silent=False)
    assert db.choose_originals(conn) == 0 and [r["source_id"] for r in db.pending(conn)] == ["2"]
    conn.execute("UPDATE listings SET first_seen = now() + interval '1 day' WHERE source_id = '2'")
    assert db.remerge(conn) == (0, 0) and duplicates(conn) == [("400", "1")]


def test_short_list_is_ignored_once(conn):
    ids = [str(n) for n in range(10)]
    for source_id in ids:
        db.insert(conn, flat(source_id=source_id), True, 1, silent=False)
    missing = lambda: conn.execute("SELECT count(*) AS n FROM listings WHERE missing_since IS NOT NULL").fetchone()["n"]
    cli.mark_offline(conn, "flatfox", set(ids), "3011")
    cli.mark_offline(conn, "flatfox", set(), "3011")
    assert missing() == 0
    cli.mark_offline(conn, "flatfox", set(ids), "3011")
    cli.mark_offline(conn, "flatfox", {"0"}, "3011")
    assert missing() == 0
    cli.mark_offline(conn, "flatfox", {"0"}, "3011")
    assert missing() == 9


def test_silent_insert_is_not_announced(conn):
    assert db.insert(conn, flat(rent=2000, rooms=3, zipcode=3011), True, 1, silent=True)
    assert db.pending(conn) == []


def test_rematch_does_not_announce_old_listings(conn):
    db.insert(conn, flat(rent=2000, rooms=3.5, zipcode=8001), False, None, silent=False)
    assert db.rematch(conn, lambda l: evaluate(l, CFG)) == 0
    assert db.pending(conn) == []
    assert db.rematch(conn, lambda l: (True, 1)) == 1
    row = conn.execute("SELECT matched, zone, notified_at FROM listings").fetchone()
    assert (row["matched"], row["zone"]) == (True, 1) and row["notified_at"]
    assert db.pending(conn) == []


def test_price_drop_is_announced(conn):
    db.insert(conn, flat(rent=2900, rooms=3.5, zipcode=3011), False, 1, silent=True)
    db.insert(conn, flat(source_id="2", rent=2000, rooms=3.5, zipcode=3011), True, 1, silent=True)
    assert db.over_budget(conn, "flatfox", 2500) == {"1": 2900}
    cheaper = flat(rent=2400, rooms=3.5, zipcode=3011)
    db.update_rent(conn, cheaper, *evaluate(cheaper, CFG))
    assert [(r["source_id"], r["rent"]) for r in db.pending(conn)] == [("1", 2400)]
    assert db.over_budget(conn, "flatfox", 2500) == {}


def test_settings_round_trip(conn):
    search = {"min_rooms": 2, "max_rooms": 3.5, "min_rent": 0, "max_rent": 1800, "min_area": 40,
              "exclude_keywords": ["WG"]}
    zones = [{"name": "City", "npa": [3012, 3011]}, {"name": "Around", "npa": [3084]}]
    db.save_settings(conn, search, zones, ["https://www.anibis.ch/de/q/x"], "me@example.com")
    s = db.load_settings(conn)
    assert s["search"] == search
    assert s["zones"] == [{"name": "City", "npa": [3011, 3012]}, {"name": "Around", "npa": [3084]}]
    assert s["anibis_urls"] == ["https://www.anibis.ch/de/q/x"] and s["notify_to"] == "me@example.com"
    db.save_settings(conn, search, zones[1:], [], "")
    assert [z["name"] for z in db.load_settings(conn)["zones"]] == ["Around"]


def test_state(conn):
    assert db.get_state(conn, "k") is None
    db.set_state(conn, "k", "1")
    db.set_state(conn, "k", "2")
    assert db.get_state(conn, "k") == "2"
