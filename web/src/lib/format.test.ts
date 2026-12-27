import { describe, expect, it } from 'vitest';
import { offlineLabel } from './format';

const now = Date.parse('2026-12-27T12:00:00Z');
const label = (source: string, date: string, offline_since: string | null = null) =>
	offlineLabel({ source, date, offline_since }, now)?.text;

describe('offlineLabel', () => {
	it('says when an ad is gone', () => {
		expect(label('flatfox', '2026-12-20T12:00:00Z', '2026-12-26T12:00:00Z')).toBe('Offline');
	});

	it('only doubts old ads on sites that cannot be checked', () => {
		expect(label('homegate', '2026-11-20T12:00:00Z')).toBe('May be offline');
		expect(label('homegate', '2026-12-10T12:00:00Z')).toBeUndefined();
		expect(label('flatfox', '2026-10-01T12:00:00Z')).toBeUndefined();
	});
});
