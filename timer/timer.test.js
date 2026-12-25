import assert from 'node:assert/strict';
import { afterEach, mock, test } from 'node:test';
import worker, { isDue, startFetch } from './timer.js';

const HOURS = '7,12,16,20';
const env = { HOURS, GITHUB_REPO: 'me/repo', GITHUB_TOKEN: 'test' };
const answers = (...statuses) =>
	mock.method(globalThis, 'fetch', async () => new Response(null, { status: statuses.shift() }));

afterEach(() => mock.restoreAll());

const dueUtcHours = (day) =>
	[...Array(24).keys()].filter((h) => isDue(new Date(`${day}T${String(h).padStart(2, '0')}:00:00Z`), HOURS));

test('four Swiss hours in winter and summer', () => {
	assert.deepEqual(dueUtcHours('2027-01-15'), [6, 11, 15, 19]);
	assert.deepEqual(dueUtcHours('2027-07-15'), [5, 10, 14, 18]);
});

test('still four checks on the days the clocks change', () => {
	assert.equal(dueUtcHours('2027-03-28').length, 4);
	assert.equal(dueUtcHours('2027-10-31').length, 4);
});

test('midnight is hour 0', () => {
	assert.ok(isDue(new Date('2027-01-15T23:00:00Z'), '0'));
});

test('only calls GitHub when due', async () => {
	const fetch = answers(204);
	await worker.scheduled({ scheduledTime: Date.parse('2027-01-15T08:00:00Z') }, env);
	assert.equal(fetch.mock.callCount(), 0);
	await worker.scheduled({ scheduledTime: Date.parse('2027-01-15T11:00:00Z') }, env);
	assert.equal(fetch.mock.callCount(), 1);
	assert.match(fetch.mock.calls[0].arguments[0], /me\/repo\/actions\/workflows\/fetch\.yml\/dispatches$/);
});

test('retries when GitHub is down, not when the token is refused', async () => {
	const down = answers(502, 204);
	await startFetch(env, { wait: 0 });
	assert.equal(down.mock.callCount(), 2);
	mock.restoreAll();
	const refused = answers(401, 204);
	await assert.rejects(startFetch(env, { wait: 0 }), /401/);
	assert.equal(refused.mock.callCount(), 1);
});
