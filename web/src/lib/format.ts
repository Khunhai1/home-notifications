export const ZONE_COLORS: Record<number, string> = {
	1: '#2e8540',
	2: '#1a5fb4',
	3: '#c46200',
	4: '#8a3ab9'
};
export const NO_ZONE_COLOR = '#77776f';

export const zoneColor = (zone: number | null | undefined) =>
	(zone && ZONE_COLORS[zone]) || NO_ZONE_COLOR;

const DAY = 24 * 60 * 60 * 1000;

/** The label for an ad that is gone, or that is old on a site we can't check. Null when it should be online. */
export function offlineLabel(
	l: { source: string; date: string; offline_since: string | null },
	now = Date.now()
): { text: string; why: string } | null {
	if (l.offline_since) return { text: 'Offline', why: `No longer on ${l.source} since ${when(l.offline_since)}` };
	if (l.source !== 'flatfox' && now - Date.parse(l.date) > 30 * DAY)
		return { text: 'May be offline', why: `Over 30 days old, and ${l.source} can't be checked automatically` };
	return null;
}

/** 1234.5 -> "1'235", null -> "?" */
export function chf(value: number | null): string {
	if (value == null) return '?';
	return String(Math.round(value)).replace(/\B(?=(\d{3})+(?!\d))/g, "'");
}

const dateFormat = new Intl.DateTimeFormat('en-GB', {
	day: '2-digit',
	month: 'short',
	hour: '2-digit',
	minute: '2-digit',
	timeZone: 'Europe/Zurich'
});

/** ISO timestamp -> "14 Nov 09:30" (Swiss time), "" when missing or invalid. */
export function when(iso: string | null | undefined): string {
	if (!iso) return '';
	const d = new Date(iso);
	return Number.isNaN(d.getTime()) ? '' : dateFormat.format(d);
}
