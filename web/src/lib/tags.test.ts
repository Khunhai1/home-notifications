import { describe, expect, it } from 'vitest';
import { chips, floorLabel } from './tags';

describe('floorLabel', () => {
	it('names floors', () => {
		expect([-1, 0, 1, 2, 3, 4, 11, 12, 21].map(floorLabel)).toEqual([
			'Basement', 'Ground floor', '1st floor', '2nd floor', '3rd floor', '4th floor', '11th floor', '12th floor', '21st floor'
		]);
	});
});

describe('chips', () => {
	it('shows the floor, then what the flat has, then what it lacks', () => {
		const why = 'w';
		const tags = { pets: { value: false, why }, lift: { value: true, why }, floor: { value: 0, why } };
		expect(chips(tags)).toEqual([
			{ label: 'Ground floor', no: false, why },
			{ label: 'Lift', no: false, why },
			{ label: 'No pets', no: true, why }
		]);
	});

	it('shows nothing for features the ad does not mention', () => {
		expect(chips({})).toEqual([]);
	});
});
