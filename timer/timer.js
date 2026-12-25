// Cloudflare Worker that starts the "Fetch listings" workflow at fixed Swiss hours.
// GitHub's own schedule is best effort and runs hours late.
const zurichHour = new Intl.DateTimeFormat('en-GB', { timeZone: 'Europe/Zurich', hour: 'numeric', hourCycle: 'h23' });

export function isDue(time, hours) {
	return hours.split(',').map(Number).includes(Number(zurichHour.format(time)));
}

export async function startFetch(env, { attempts = 3, wait = 5000 } = {}) {
	for (let attempt = 1; ; attempt++) {
		let problem;
		let retry = true;
		try {
			const res = await fetch(
				`https://api.github.com/repos/${env.GITHUB_REPO}/actions/workflows/fetch.yml/dispatches`,
				{
					method: 'POST',
					headers: {
						Authorization: `Bearer ${env.GITHUB_TOKEN}`,
						Accept: 'application/vnd.github+json',
						'User-Agent': 'home-notifications',
						'Content-Type': 'application/json'
					},
					body: JSON.stringify({ ref: 'main' })
				}
			);
			if (res.ok) return;
			problem = `GitHub answered ${res.status}`;
			retry = res.status >= 500 || res.status === 429; // a bad or expired token won't fix itself
		} catch (e) {
			problem = `GitHub not reachable: ${e.message}`;
		}
		if (!retry || attempt >= attempts) throw new Error(problem);
		await new Promise((resolve) => setTimeout(resolve, wait));
	}
}

export default {
	async scheduled(event, env) {
		if (!isDue(new Date(event.scheduledTime), env.HOURS)) return;
		if (!env.GITHUB_TOKEN) throw new Error('GITHUB_TOKEN is not set');
		await startFetch(env);
		console.log('started the fetch workflow');
	}
};
