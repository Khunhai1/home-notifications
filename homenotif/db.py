"""Postgres storage. The schema itself lives in migrations/ (see migrate.py)."""
from dataclasses import asdict
from types import SimpleNamespace

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg.types.numeric import FloatLoader

from . import tags
from .matching import find_original, fingerprint
from .models import Listing

STATUSES = ("new", "favorite", "applied", "hidden")
SEARCH_FIELDS = ("min_rooms", "max_rooms", "min_rent", "max_rent", "min_area", "exclude_keywords")


def connect(url):
    conn = psycopg.connect(url, row_factory=dict_row, autocommit=True)
    conn.adapters.register_loader("numeric", FloatLoader)
    return conn


def load_settings(conn):
    """The search settings and zones, in the shape config.py uses."""
    s = conn.execute("SELECT * FROM settings WHERE id = 1").fetchone()
    zones = conn.execute(
        "SELECT z.name, coalesce(array_agg(n.npa ORDER BY n.npa) FILTER (WHERE n.npa IS NOT NULL), '{}') AS npa "
        "FROM zones z LEFT JOIN zone_npas n ON n.zone_id = z.id GROUP BY z.id ORDER BY z.position"
    ).fetchall()
    return {
        "search": {k: s[k] for k in SEARCH_FIELDS},
        "zones": [dict(z) for z in zones],
        "anibis_urls": s["anibis_urls"],
        "notify_to": s["notify_to"],
    }


def save_settings(conn, search, zones, anibis_urls, notify_to):
    with conn.transaction():
        conn.execute(
            "UPDATE settings SET min_rooms = %s, max_rooms = %s, min_rent = %s, max_rent = %s, min_area = %s, "
            "exclude_keywords = %s, anibis_urls = %s, notify_to = %s, updated_at = now() WHERE id = 1",
            (*(search[k] for k in SEARCH_FIELDS), anibis_urls, notify_to))
        conn.execute("DELETE FROM zones")
        for position, zone in enumerate(zones, 1):
            zone_id = conn.execute("INSERT INTO zones (position, name) VALUES (%s, %s) RETURNING id",
                                   (position, zone["name"])).fetchone()["id"]
            for code in zone.get("npa", []):
                conn.execute("INSERT INTO zone_npas (zone_id, npa) VALUES (%s, %s)", (zone_id, code))


def _listing(row):
    return Listing(**{k: row[k] for k in Listing.__dataclass_fields__})


def rematch(conn, evaluate):
    """Re-apply the current criteria to every stored listing, so settings changes take
    effect immediately. Old listings that start matching are not announced."""
    fields = ", ".join(Listing.__dataclass_fields__)
    changes = []
    for row in conn.execute(f"SELECT id, matched, zone, {fields} FROM listings").fetchall():
        row["published_at"] = row["published_at"].isoformat() if row["published_at"] else ""
        matched, zone = evaluate(_listing(row))
        if (row["matched"], row["zone"]) != (matched, zone):
            changes.append((matched, zone, row["id"]))
    if changes:
        with conn.transaction(), conn.cursor() as cur:
            cur.executemany(
                "UPDATE listings SET matched = %s, zone = %s, notified_at = coalesce(notified_at, now()) WHERE id = %s",
                changes)
    return len(changes)


def retag(conn):
    """Work out the tags of every stored listing again, so better rules reach old listings too.
    Returns how many changed."""
    fields = ", ".join(Listing.__dataclass_fields__)
    changes = []
    for row in conn.execute(f"SELECT id, tags, {fields} FROM listings").fetchall():
        new = tags.tag(_listing(row))
        if new != row["tags"]:
            changes.append((Jsonb(new), row["id"]))
    if changes:
        with conn.transaction(), conn.cursor() as cur:
            cur.executemany("UPDATE listings SET tags = %s WHERE id = %s", changes)
    return len(changes)


def get_state(conn, key):
    row = conn.execute("SELECT value FROM state WHERE key = %s", (key,)).fetchone()
    return row["value"] if row else None


def set_state(conn, key, value):
    conn.execute("INSERT INTO state (key, value) VALUES (%s, %s) "
                 "ON CONFLICT (key) DO UPDATE SET value = excluded.value, updated_at = now()", (key, value))


def known_ids(conn, source):
    return {r["source_id"] for r in conn.execute("SELECT source_id FROM listings WHERE source = %s", (source,))}


def over_budget(conn, source, max_rent):
    """source_id -> stored rent, for listings that don't match and cost more than max_rent."""
    rows = conn.execute("SELECT source_id, rent FROM listings WHERE source = %s AND NOT matched AND rent > %s",
                        (source, max_rent))
    return {r["source_id"]: r["rent"] for r in rows}


def _homegate_key(source, source_id, homegate_id):
    """The Homegate id of the flat, if known: listings that share it are the same flat, whatever else differs."""
    return source_id if source == "homegate" else homegate_id


def _original(conn, l: Listing, fp):
    """The id of the stored listing that `l` is a duplicate of, or None. Flats that went offline don't count:
    a new ad for one of them means it is available again, which is news."""
    key = _homegate_key(l.source, l.source_id, l.homegate_id)
    if key:
        same = conn.execute(
            "SELECT o.id FROM listings l JOIN listings o ON o.id = coalesce(l.duplicate_of, l.id) "
            "WHERE NOT (l.source = %s AND l.source_id = %s) AND o.offline_since IS NULL "
            "AND ((l.source = 'homegate' AND l.source_id = %s) OR l.homegate_id = %s) ORDER BY l.id LIMIT 1",
            (l.source, l.source_id, key, key)).fetchone()
        if same:
            return same["id"]
    if not fp:
        return None
    groups = {}
    for r in conn.execute("SELECT o.id, l.source, l.street, l.area FROM listings l "
                          "JOIN listings o ON o.id = coalesce(l.duplicate_of, l.id) WHERE l.fingerprint = %s "
                          "AND NOT (l.source = %s AND l.source_id = %s) AND o.offline_since IS NULL ORDER BY l.id",
                          (fp, l.source, l.source_id)):
        groups.setdefault(r["id"], []).append(r)
    return find_original(asdict(l), groups)


def remerge(conn):
    """Decide again which stored listings are duplicates, after the rules changed. Nothing is announced.
    The ads shown now go first, so they stay the ones shown (see choose_originals).
    Returns (listings no longer duplicates, new duplicates)."""
    split = merged = 0
    with conn.transaction():
        rows = conn.execute("SELECT id, source, source_id, homegate_id, street, area, zipcode, rooms, rent, fingerprint, "
                            "duplicate_of, status, first_seen, offline_since FROM listings "
                            "ORDER BY duplicate_of IS NOT NULL, id FOR UPDATE").fetchall()
        by_fingerprint, by_homegate = {}, {}
        offline = {r["id"]: r["offline_since"] for r in rows if r["offline_since"]}
        for r in rows:
            fp = fingerprint(SimpleNamespace(**r))
            groups = by_fingerprint.setdefault(fp, {}) if fp else {}
            key = _homegate_key(r["source"], r["source_id"], r["homegate_id"])
            relisted = {i for i, since in offline.items() if since < r["first_seen"]}  # gone before this ad: see _original
            original = by_homegate.get(key)
            if original is None or original in relisted:
                original = find_original(r, {i: g for i, g in groups.items() if i not in relisted})
            if r["duplicate_of"] is None and r["status"] != "new":
                original = None  # you marked it: keep it visible
            groups.setdefault(original or r["id"], []).append(r)
            if key:
                by_homegate.setdefault(key, original or r["id"])
            if (fp, original) != (r["fingerprint"], r["duplicate_of"]):
                conn.execute("UPDATE listings SET fingerprint = %s, duplicate_of = %s, "
                             "notified_at = COALESCE(notified_at, now()) WHERE id = %s", (fp, original, r["id"]))
                split += r["duplicate_of"] is not None and original is None
                merged += r["duplicate_of"] is None and original is not None
    return split, merged


def choose_originals(conn):
    """Of the ads for one flat, show the one we know most about: one that fits the criteria, then Flatfox (full text,
    and we see when it goes offline), online before offline. The mark you gave the flat moves along, and a flat that
    was announced isn't announced again. Returns how many flats changed ad."""
    with conn.transaction():
        swaps = conn.execute(
            "SELECT id AS old, best AS new FROM (SELECT id, duplicate_of, first_value(id) OVER ("
            "  PARTITION BY coalesce(duplicate_of, id) ORDER BY matched DESC, "
            "  (source = 'flatfox' AND offline_since IS NULL) DESC, (source = 'flatfox') DESC, "
            "  duplicate_of IS NOT NULL, id) AS best FROM listings) ranked "
            "WHERE duplicate_of IS NULL AND best <> id").fetchall()
        for swap in swaps:
            conn.execute(
                "UPDATE listings n SET duplicate_of = NULL, "
                "status = CASE WHEN o.status = 'new' THEN n.status ELSE o.status END, "
                "notified_at = coalesce(o.notified_at, n.notified_at), first_seen = least(o.first_seen, n.first_seen) "
                "FROM listings o WHERE o.id = %(old)s AND n.id = %(new)s", swap)
            conn.execute("UPDATE listings SET duplicate_of = %(new)s, status = CASE WHEN id = %(old)s THEN 'new' ELSE status END "
                         "WHERE id = %(old)s OR (duplicate_of = %(old)s AND id <> %(new)s)", swap)
    return len(swaps)


def mark_online(conn, source, online_ids):
    """Record which stored listings of `source` are still online. One goes offline when two checks at least an hour
    apart don't find it, and comes back as soon as it is found. Returns (went offline, came back)."""
    ids = list(online_ids)
    with conn.transaction():
        back = conn.execute(
            "WITH was AS (SELECT id, offline_since FROM listings WHERE source = %s AND source_id = ANY(%s) "
            "AND missing_since IS NOT NULL) "
            "UPDATE listings l SET missing_since = NULL, offline_since = NULL FROM was WHERE l.id = was.id "
            "RETURNING was.offline_since", (source, ids)).fetchall()
        gone = conn.execute(
            "UPDATE listings SET offline_since = now() WHERE source = %s AND source_id <> ALL(%s) "
            "AND offline_since IS NULL AND missing_since < now() - interval '1 hour'", (source, ids)).rowcount
        conn.execute("UPDATE listings SET missing_since = now() WHERE source = %s AND source_id <> ALL(%s) "
                     "AND missing_since IS NULL", (source, ids))
    return gone, sum(r["offline_since"] is not None for r in back)


def update_rent(conn, l: Listing, matched: bool, zone):
    """Store a new rent. A listing that starts matching because it got cheaper is news: it is announced."""
    fp = fingerprint(l)
    conn.execute(
        "UPDATE listings SET rent = %s, matched = %s, zone = %s, fingerprint = %s, "
        # a listing that others are duplicates of stays the original
        "duplicate_of = CASE WHEN EXISTS (SELECT 1 FROM listings d WHERE d.duplicate_of = listings.id) "
        "THEN NULL ELSE %s::bigint END, "
        "notified_at = CASE WHEN %s AND NOT matched THEN NULL ELSE notified_at END "
        "WHERE source = %s AND source_id = %s",
        (l.rent, matched, zone, fp, _original(conn, l, fp), matched, l.source, l.source_id))


def insert(conn, l: Listing, matched: bool, zone, silent: bool, status="new") -> bool:
    """Store a listing. Returns False if it was already known. `silent` stores it
    as already notified (used for the first import of a source)."""
    fp = fingerprint(l)
    row = asdict(l) | {
        "published_at": l.published_at or None, "fingerprint": fp, "duplicate_of": _original(conn, l, fp),
        "matched": matched, "zone": zone, "status": status, "tags": Jsonb(tags.tag(l)),
    }
    columns = ", ".join(row)
    values = ", ".join(f"%({k})s" for k in row)
    inserted = conn.execute(
        f"INSERT INTO listings ({columns}, notified_at) VALUES ({values}, CASE WHEN %(silent)s THEN now() END) "
        "ON CONFLICT (source, source_id) DO NOTHING RETURNING id", row | {"silent": silent}
    ).fetchone()
    return inserted is not None


def pending(conn):
    """Matched listings nobody has been told about yet."""
    return conn.execute(
        "SELECT * FROM listings WHERE matched AND notified_at IS NULL AND duplicate_of IS NULL "
        "AND offline_since IS NULL "
        "ORDER BY zone IS NULL, zone, id"
    ).fetchall()


def mark_notified(conn, ids):
    with conn.transaction():
        conn.execute("UPDATE listings SET notified_at = now() WHERE id = ANY(%s)", (list(ids),))
        # duplicates never get their own notification
        conn.execute("UPDATE listings SET notified_at = now() WHERE notified_at IS NULL AND duplicate_of IS NOT NULL")


def since(conn, when):
    return conn.execute(
        "SELECT * FROM listings WHERE matched AND duplicate_of IS NULL AND status != 'hidden' "
        "AND offline_since IS NULL "
        "AND first_seen >= %s ORDER BY zone IS NULL, zone, id DESC", (when,)
    ).fetchall()
