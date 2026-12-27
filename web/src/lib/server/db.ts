import { neon, type NeonQueryFunction } from '@neondatabase/serverless';
import { FLOORS, type ListingFilter, type Status } from '$lib/filters';
import type { Tags } from '$lib/tags';
import type { Criteria, ZoneInput } from './validation';

export type Sql = NeonQueryFunction<false, false>;
export { STATUSES, type Status } from '$lib/filters';

export interface Listing {
	id: number;
	source: string;
	url: string;
	title: string;
	rent: number | null;
	rooms: number | null;
	area: number | null;
	zipcode: number | null;
	city: string;
	street: string;
	lat: number | null;
	lon: number | null;
	image_url: string;
	date: string;
	matched: boolean;
	/** when it disappeared from its site, null while online or unknown */
	offline_since: string | null;
	zone: number | null;
	status: Status;
	also_on: { source: string; url: string }[];
	/** its own tags, completed with those of its duplicates on other sites */
	tags: Tags;
}

export interface Zone {
	position: number;
	name: string;
	npas: number[];
}

export interface Settings extends Criteria {
	updated_at: string;
}

export function db(platform: App.Platform | undefined): Sql {
	const url = platform?.env.DATABASE_URL;
	if (!url) throw new Error('DATABASE_URL is not set');
	return neon(url);
}

// The driver returns numeric columns as strings.
const num = (v: unknown) => (v == null ? null : Number(v));
const iso = (v: unknown) => (v == null ? null : new Date(v as string | Date).toISOString());

/** Makes % and _ in user text match literally inside ILIKE. */
const likeEscape = (text: string) => text.replace(/[\\%_]/g, (c) => '\\' + c);

const listingsQuery = (sql: Sql, f: ListingFilter) => {
	const floor = f.floor ? FLOORS[f.floor] : null;
	return sql`
	SELECT l.id, l.source, l.url, l.title, l.rent, l.rooms, l.area, l.zipcode, l.city, l.street,
	       l.lat, l.lon, l.image_url, COALESCE(l.published_at, l.first_seen) AS date, l.matched, l.offline_since,
	       l.zone, l.status,
	       (SELECT COALESCE(json_agg(json_build_object('source', d.source, 'url', d.url) ORDER BY d.id), '[]')
	          FROM listings d WHERE d.duplicate_of = l.id AND d.offline_since IS NULL) AS also_on,
	       t.tags
	FROM listings l
	CROSS JOIN LATERAL (
		SELECT COALESCE((SELECT jsonb_object_agg(e.key, e.value ORDER BY d.id DESC)
		                   FROM listings d, jsonb_each(d.tags) e WHERE d.duplicate_of = l.id), '{}') || l.tags AS tags
	) t
	WHERE l.duplicate_of IS NULL
	  AND (${f.includeUnmatched} OR l.matched)
	  AND (CASE WHEN ${f.status} = '' THEN l.status <> 'hidden' ELSE l.status = ${f.status} END)
	  AND (${f.includeOffline} OR l.offline_since IS NULL OR l.status IN ('favorite', 'applied'))
	  AND (${f.zone}::int = 0 OR l.zone = ${f.zone}::int)
	  AND (${f.source} = '' OR l.source = ${f.source})
	  AND (${f.maxRent}::numeric = 0 OR l.rent <= ${f.maxRent}::numeric)
	  AND (${f.minRooms}::numeric = 0 OR l.rooms >= ${f.minRooms}::numeric)
	  AND (${f.minArea}::numeric = 0 OR l.area >= ${f.minArea}::numeric)
	  AND (${f.days}::int = 0 OR l.first_seen >= now() - make_interval(days => ${f.days}::int))
	  AND (${f.q} = '' OR concat_ws(' ', l.title, l.description, l.street, l.city, l.zipcode::text)
	                      ILIKE '%' || ${likeEscape(f.q)} || '%')
	  AND (${floor === null} OR COALESCE((t.tags->'floor'->>'value')::int
	                                     BETWEEN ${floor?.min ?? 0}::int AND ${floor?.max ?? 0}::int, ${f.unmentioned}))
	  AND NOT EXISTS (
		SELECT 1 FROM unnest(${f.tags}::text[]) AS wanted
		WHERE NOT COALESCE(
			-- a garage is a place to park too
			CASE WHEN wanted = 'parking' AND (t.tags->'garage'->>'value')::boolean THEN true
			     ELSE (t.tags->wanted->>'value')::boolean END,
			${f.unmentioned}))
	ORDER BY
	  CASE WHEN ${f.sort} = 'price' THEN l.rent END ASC NULLS LAST,
	  CASE WHEN ${f.sort} = 'price_desc' THEN l.rent END DESC NULLS LAST,
	  CASE WHEN ${f.sort} = 'ppm2' THEN l.rent / NULLIF(l.area, 0) END ASC NULLS LAST,
	  CASE WHEN ${f.sort} = 'area' THEN l.area END DESC NULLS LAST,
	  CASE WHEN ${f.sort} = 'rooms' THEN l.rooms END DESC NULLS LAST,
	  CASE WHEN ${f.sort} = 'zone' THEN l.zone END ASC NULLS LAST,
	  CASE WHEN ${f.sort} = 'oldest' THEN COALESCE(l.published_at, l.first_seen) END ASC,
	  COALESCE(l.published_at, l.first_seen) DESC
	LIMIT 300`;
};

const zonesQuery = (sql: Sql) => sql`
	SELECT z.position, z.name,
	       COALESCE(array_agg(n.npa ORDER BY n.npa) FILTER (WHERE n.npa IS NOT NULL), '{}') AS npas
	FROM zones z LEFT JOIN zone_npas n ON n.zone_id = z.id
	GROUP BY z.id ORDER BY z.position`;

const lastFetchQuery = (sql: Sql) => sql`SELECT value FROM state WHERE key = 'last_fetch'`;

const toZones = (rows: Record<string, unknown>[]): Zone[] =>
	rows.map((r) => ({
		position: Number(r.position),
		name: String(r.name),
		npas: (r.npas as unknown[]).map(Number)
	}));

/** Everything the dashboard needs, in one round trip. */
export async function dashboard(sql: Sql, filter: ListingFilter) {
	const [listings, sources, zones, lastFetch] = await sql.transaction(
		[
			listingsQuery(sql, filter),
			sql`SELECT DISTINCT source FROM listings ORDER BY source`,
			zonesQuery(sql),
			lastFetchQuery(sql)
		],
		{ readOnly: true }
	);
	return {
		listings: listings.map(
			(r): Listing => ({
				id: Number(r.id),
				source: r.source,
				url: r.url,
				title: r.title,
				rent: num(r.rent),
				rooms: num(r.rooms),
				area: num(r.area),
				zipcode: num(r.zipcode),
				city: r.city,
				street: r.street,
				lat: num(r.lat),
				lon: num(r.lon),
				image_url: r.image_url,
				date: iso(r.date)!,
				matched: r.matched,
				offline_since: iso(r.offline_since),
				zone: num(r.zone),
				status: r.status,
				also_on: r.also_on,
				tags: r.tags
			})
		),
		sources: sources.map((r) => String(r.source)),
		zones: toZones(zones),
		lastFetch: (lastFetch[0]?.value as string | undefined) ?? null
	};
}

export async function setStatus(sql: Sql, id: number, status: Status) {
	// the page may be older than the last check: mark the ad that is shown for the flat now
	await sql`UPDATE listings SET status = ${status}
		WHERE id = (SELECT COALESCE(duplicate_of, id) FROM listings WHERE id = ${id})`;
}

export async function settingsPage(sql: Sql) {
	const [settings, zones, lastFetch] = await sql.transaction(
		[sql`SELECT * FROM settings WHERE id = 1`, zonesQuery(sql), lastFetchQuery(sql)],
		{ readOnly: true }
	);
	const s = settings[0];
	if (!s) throw new Error('settings row is missing');
	return {
		settings: {
			min_rooms: Number(s.min_rooms),
			max_rooms: Number(s.max_rooms),
			min_rent: Number(s.min_rent),
			max_rent: Number(s.max_rent),
			min_area: Number(s.min_area),
			exclude_keywords: s.exclude_keywords,
			anibis_urls: s.anibis_urls,
			notify_to: s.notify_to,
			updated_at: iso(s.updated_at)!
		} satisfies Settings,
		zones: toZones(zones),
		lastFetch: (lastFetch[0]?.value as string | undefined) ?? null
	};
}

export async function saveCriteria(sql: Sql, c: Criteria) {
	await sql`
		UPDATE settings SET
			min_rooms = ${c.min_rooms}, max_rooms = ${c.max_rooms},
			min_rent = ${c.min_rent}, max_rent = ${c.max_rent}, min_area = ${c.min_area},
			exclude_keywords = ${c.exclude_keywords}, anibis_urls = ${c.anibis_urls},
			notify_to = ${c.notify_to}, updated_at = now()
		WHERE id = 1`;
}

/** Replaces all zones and their postcodes; positions are 1..n in the given order. */
export async function replaceZones(sql: Sql, zones: ZoneInput[]) {
	await sql.transaction([
		sql`DELETE FROM zones`, // zone_npas rows go with ON DELETE CASCADE
		...zones.map(
			(z, i) => sql`
				WITH z AS (INSERT INTO zones (position, name) VALUES (${i + 1}, ${z.name}) RETURNING id)
				INSERT INTO zone_npas (zone_id, npa) SELECT z.id, unnest(${z.npas}::int[]) FROM z`
		)
	]);
}
