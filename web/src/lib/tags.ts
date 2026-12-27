import type { TagName } from './filters';

/** As stored by the job (homenotif/tags.py); an absent tag means "not mentioned". */
export type Tags = Partial<Record<TagName, { value: boolean; why: string }>> & {
	floor?: { value: number; why: string };
};

export interface Chip {
	label: string;
	/** the ad says the flat doesn't have it */
	no: boolean;
	/** where the tag comes from, shown on hover */
	why: string;
}

const LABELS: Record<TagName, [yes: string, no: string]> = {
	balcony: ['Balcony', 'No balcony'],
	garden: ['Garden', 'No garden'],
	parking: ['Parking', 'No parking'],
	garage: ['Garage', 'No garage'],
	lift: ['Lift', 'No lift'],
	pets: ['Pets allowed', 'No pets']
};

const ordinals = new Intl.PluralRules('en', { type: 'ordinal' });
const SUFFIXES: Record<string, string> = { one: 'st', two: 'nd', few: 'rd' };

export function floorLabel(floor: number): string {
	if (floor < 0) return 'Basement';
	if (floor === 0) return 'Ground floor';
	return `${floor}${SUFFIXES[ordinals.select(floor)] ?? 'th'} floor`;
}

/** The tags to show on a card: the floor, then what it has, then what it doesn't. */
export function chips(tags: Tags): Chip[] {
	const found = (Object.keys(LABELS) as TagName[]).flatMap((name): Chip[] => {
		const t = tags[name];
		return t ? [{ label: LABELS[name][t.value ? 0 : 1], no: !t.value, why: t.why }] : [];
	});
	const floor = tags.floor ? [{ label: floorLabel(tags.floor.value), no: false, why: tags.floor.why }] : [];
	return [...floor, ...found.filter((c) => !c.no), ...found.filter((c) => c.no)];
}
