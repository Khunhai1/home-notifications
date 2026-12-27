export type Status = 'new' | 'favorite' | 'applied' | 'hidden';
export const STATUSES: Status[] = ['new', 'favorite', 'applied', 'hidden'];

export const SORTS = {
	newest: 'Newest first',
	oldest: 'Oldest first',
	price: 'Rent: low to high',
	price_desc: 'Rent: high to low',
	ppm2: 'Rent per m²: lowest',
	area: 'Largest',
	rooms: 'Most rooms',
	zone: 'Best zone first'
} as const;
export type Sort = keyof typeof SORTS;

export const PERIODS = { 0: 'Any time', 1: 'Last 24 hours', 3: 'Last 3 days', 7: 'Last week', 30: 'Last month' } as const;

/** Tags you can ask for. The job works them out: homenotif/tags.py. */
export const TAG_FILTERS = {
	balcony: 'Balcony',
	garden: 'Garden',
	parking: 'Parking or garage',
	garage: 'Garage',
	lift: 'Lift',
	pets: 'Pets allowed'
} as const;
export type TagName = keyof typeof TAG_FILTERS;

export const FLOORS = {
	'0': { label: 'Ground floor', min: -99, max: 0 },
	'1': { label: '1st floor', min: 1, max: 1 },
	'1up': { label: '1st floor or higher', min: 1, max: 99 },
	'2up': { label: '2nd floor or higher', min: 2, max: 99 },
	'3up': { label: '3rd floor or higher', min: 3, max: 99 }
} as const;
export type FloorChoice = keyof typeof FLOORS;

export interface ListingFilter {
	/** '' = everything except hidden */
	status: Status | '';
	zone: number;
	source: string;
	includeUnmatched: boolean;
	/** also show flats that are no longer online (favorites and applications always are) */
	includeOffline: boolean;
	sort: Sort;
	/** case-insensitive text in title, description, street, city or postcode; '' = any */
	q: string;
	/** 0 = no limit; listings with an unknown value are left out once a limit is set */
	maxRent: number;
	minRooms: number;
	minArea: number;
	/** only listings first seen in the last N days, 0 = any */
	days: number;
	/** the flat must have all of these */
	tags: TagName[];
	floor: FloorChoice | '';
	/** also keep flats whose ad doesn't mention the chosen tags or floor */
	unmentioned: boolean;
}

const positive = (v: string | null) => {
	const n = Number(v);
	return Number.isFinite(n) && n > 0 ? n : 0;
};

export function parseFilter(p: URLSearchParams): ListingFilter {
	const status = p.get('status') as Status;
	const sort = p.get('sort') as Sort;
	const floor = p.get('floor') as FloorChoice;
	const tags = p.getAll('tags').flatMap((v) => v.split(','));
	const days = Math.trunc(positive(p.get('days')));
	return {
		status: STATUSES.includes(status) ? status : '',
		zone: Math.trunc(positive(p.get('zone'))),
		source: p.get('source') ?? '',
		includeUnmatched: p.get('all') === '1',
		includeOffline: p.get('offline') === '1',
		sort: sort in SORTS ? sort : 'newest',
		q: (p.get('q') ?? '').trim().slice(0, 100),
		maxRent: positive(p.get('max_rent')),
		minRooms: positive(p.get('min_rooms')),
		minArea: positive(p.get('min_area')),
		days: days in PERIODS ? days : 0,
		tags: (Object.keys(TAG_FILTERS) as TagName[]).filter((t) => tags.includes(t)),
		floor: Object.hasOwn(FLOORS, floor) ? floor : '',
		unmentioned: p.get('unmentioned') === '1'
	};
}

/** The filter as URL params, leaving out defaults so links stay short. */
export function filterParams(f: ListingFilter, over: Record<string, string> = {}): string {
	const all: Record<string, string> = {
		status: f.status,
		zone: f.zone ? String(f.zone) : '',
		source: f.source,
		all: f.includeUnmatched ? '1' : '',
		offline: f.includeOffline ? '1' : '',
		sort: f.sort === 'newest' ? '' : f.sort,
		q: f.q,
		max_rent: f.maxRent ? String(f.maxRent) : '',
		min_rooms: f.minRooms ? String(f.minRooms) : '',
		min_area: f.minArea ? String(f.minArea) : '',
		days: f.days ? String(f.days) : '',
		tags: f.tags.join(','),
		floor: f.floor,
		unmentioned: f.unmentioned && (f.tags.length || f.floor) ? '1' : '',
		...over
	};
	const params = new URLSearchParams();
	for (const [k, v] of Object.entries(all)) if (v) params.set(k, v);
	return params.toString();
}

/** How many of the optional "more filters" are active (for the toggle's label). */
export const extraFilterCount = (f: ListingFilter) =>
	[f.q, f.maxRent, f.minRooms, f.minArea, f.days, f.floor].filter(Boolean).length + f.tags.length;
