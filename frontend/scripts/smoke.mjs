// Smoke test for the v2 screens. Uses the globally installed `playwright` package.
// Usage: BASE_URL=http://localhost:3000 node scripts/smoke.mjs
import { createRequire } from 'module';

const require = createRequire(import.meta.url);
const { chromium } = require('playwright');

const BASE = (process.env.BASE_URL || 'http://localhost:3000').replace(/\/$/, '');
const ERAS = (process.env.ERAS || '2026,2023-2025').split(',');
const PAGES = ['/lab', '/tires', '/replay', '/report'];
const BAD = /\bNaN\b|\bundefined\b|\bnull\b|Infinity/;

const failures = [];
const rejected = [];   // requests the API refused: the app should never send another circuit's plans
const browser = await chromium.launch();
const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
await context.grantPermissions(['clipboard-read', 'clipboard-write'], { origin: BASE });
const page = await context.newPage();
page.on('pageerror', (e) => failures.push(`page error: ${e.message}`));
page.on('response', (r) => {
  if (r.status() === 422) rejected.push(`${r.url().replace(/^.*\/api\/v2/, '')} ${r.request().postData()}`);
});

for (const era of ERAS) {
  for (const path of PAGES) {
    const url = `${BASE}${path}?era=${era}`;
    await page.goto(url, { waitUntil: 'networkidle' });
    await page.waitForTimeout(1500);
    await page.waitForFunction(() => !document.querySelector('[role="status"]'), null, { timeout: 30000 }).catch(() => {
      failures.push(`${url}: still loading after 30 s`);
    });
    const text = await page.locator('main').innerText();
    if (BAD.test(text)) failures.push(`${url}: placeholder value found: "${text.match(BAD)[0]}"`);
    if (await page.locator('[data-testid="error-state"]').count()) failures.push(`${url}: error state shown`);
    if (text.trim().length < 200) failures.push(`${url}: page looks empty`);
    console.log(`checked ${url}`);
  }
}

const settle = async () => {
  await page.waitForTimeout(800);
  await page.waitForFunction(() => !document.querySelector('[role="status"]'), null, { timeout: 30000 }).catch(() => {});
};
const navigate = async (path) => {
  await page.evaluate((p) => { window.history.pushState({}, '', p); window.dispatchEvent(new PopStateEvent('popstate')); }, path);
  await settle();
};

// A pit lap typed for a long race must not carry over to a shorter one.
await page.goto(`${BASE}/lab?era=2023-2025&circuit=monte-carlo&tab=compare`, { waitUntil: 'networkidle' });
await settle();
// The first-visit guide shows once; closing it keeps it closed after a reload.
if (!(await page.getByTestId('welcome').count())) failures.push('welcome: no first-visit guide');
await page.getByRole('button', { name: 'Got it' }).click();
await page.reload({ waitUntil: 'networkidle' });
await settle();
if (await page.getByTestId('welcome').count()) failures.push('welcome: guide came back after being closed');
await page.locator('section[aria-labelledby="own-title"] input[type="number"]').first().fill('60');
await navigate('/lab?era=2023-2025&circuit=spa-francorchamps&tab=compare');
await page.getByRole('button', { name: 'Simulate plan' }).click();
await settle();
if (await page.locator('[role="alert"]').count()) {
  const laps = await page.locator('section[aria-labelledby="own-title"] input[type="number"]').evaluateAll((els) => els.map((e) => e.value));
  failures.push(`own plan after a circuit change: ${await page.locator('[role="alert"]').first().innerText()} `
    + `(at ${page.url()}, pit laps ${laps})`);
}
console.log('checked own plan resets on a circuit change');

// Switching era on Race Replay shows a race from the new era; a malformed race id falls back.
await page.goto(`${BASE}/replay?era=2023-2025&race=2024-8`, { waitUntil: 'networkidle' });
await settle();
await page.getByRole('radio', { name: '2026 cars' }).click();
await settle();
const sub = await page.locator('main header .muted').first().innerText().catch(() => '');
if (!sub.startsWith('2026')) failures.push(`replay after era switch shows "${sub}", expected a 2026 race`);
await page.goto(`${BASE}/replay?era=2026&race=x`, { waitUntil: 'networkidle' });
await settle();
if (!(await page.locator('main h1').count())) failures.push('replay with a malformed race id shows no race');
console.log('checked replay follows the era');

// A race with a safety car shows the track row and says who pitted under it; the top ten is complete.
await page.goto(`${BASE}/replay?era=2023-2025&race=2023-2`, { waitUntil: 'networkidle' });
await settle();
if (!(await page.getByText(/pitted under the safety car/).count())) failures.push('replay: no safety-car pit note for Saudi Arabia 2023');
if ((await page.locator('#strats-title ~ ol > li').count()) !== 10) failures.push('replay: Saudi Arabia 2023 does not list ten drivers');
console.log('checked replay safety cars');

// Lusail's top plans sit within a fraction of a second: no "dead heat". When the runner-up is the same two tyres
// reversed, the card says "Either order" and the reverse leaves the other plans list.
await page.goto(`${BASE}/lab?era=2026&circuit=lusail`, { waitUntil: 'networkidle' });
await settle();
if (await page.getByText('Dead heat').count()) failures.push('lab: still says "Dead heat"');
const mirrorShown = await page.getByText('Either order', { exact: true }).count();   // the top card, not a grouped pair lower down
if (!mirrorShown && !(await page.getByText('Too close to call').count())) failures.push('lab: Lusail near-tie not called out');
const others = await page.locator('section:has(#others-title) li').allInnerTexts();
if (mirrorShown && others.some((t) => /\btie\b/.test(t))) failures.push('lab: the recommended plan reversed is still listed under other plans');
if (!(await page.getByText(/Measured from 1 race only/).count())) failures.push('lab: no thin-data note for a one-race circuit');
console.log('checked mirror plans');

// A tyre that never ran at a circuit is flagged instead of drawn as if measured.
await page.goto(`${BASE}/tires?era=2026&circuit=lusail`, { waitUntil: 'networkidle' });
await settle();
if (!(await page.getByText(/Soft was not run here/).count())) failures.push('tyres: no note for the unrun soft at Lusail');
console.log('checked unmeasured tyres');

// Strategy Lab plays one of the simulated races and can draw another.
await page.goto(`${BASE}/lab?era=2023-2025&circuit=jeddah&tab=watch`, { waitUntil: 'networkidle' });
await settle();
const race = page.locator('section[aria-labelledby=sample-title]');
const raceNo = async () => (await race.getByText(/^Race [\d,]+ of 2,000$/).textContent().catch(() => null));
const first = await raceNo();
if (!first) failures.push('lab: no simulated race shown');
const lapNow = async () => Number((await race.getByRole('slider', { name: 'Lap' }).inputValue().catch(() => '0')) || 0);
const clockNow = async () => ((await race.getByTestId('race-clock').textContent().catch(() => '')) || '').match(/\d+:\d\d:\d\d/)?.[0];
// It plays at the real pace of the race by default: the race clock runs, a lap takes about a minute and a half.
if ((await race.getByRole('combobox', { name: 'Playback speed' }).inputValue().catch(() => '')) !== '1') {
  failures.push('lab: the race does not start at real pace');
}
const clockAtStart = await clockNow();
await page.waitForTimeout(2500);
if (!clockAtStart || (await clockNow()) === clockAtStart) failures.push('lab: the race clock is not running');
// At the quick speed the laps tick by.
await race.getByRole('combobox', { name: 'Playback speed' }).selectOption('quick');
const lapAtStart = await lapNow();
await page.waitForTimeout(3000);
if (!((await lapNow()) > lapAtStart)) failures.push('lab: simulated race is not playing at the quick speed');
if (!(await race.getByRole('img', { name: /^Track map/ }).count())) failures.push('lab: no track map for Jeddah');
await race.getByRole('slider', { name: 'Lap' }).fill('50');
await page.waitForTimeout(1500);
if (!(await race.getByText('Finish').count())) failures.push('lab: moving to the last lap does not show the finish');
for (let i = 0; i < 3 && (await raceNo()) === first; i++) {
  await race.getByRole('button', { name: 'Draw another race' }).click();
  await settle();
}
if ((await raceNo()) === first) failures.push('lab: drawing another race kept the same race');
console.log('checked simulated race');

// The report shows the calibration histogram from the backtest.
await page.goto(`${BASE}/report?era=2023-2025`, { waitUntil: 'networkidle' });
await settle();
if (!(await page.getByText('Calibration by decile').count())) failures.push('report: no calibration-by-decile chart');
if (!(await page.getByText('Wear error by stint age').count())) failures.push('report: no wear-error-by-age table');
console.log('checked report diagnostics');

// A shared link restores the whole scenario; the head-to-head pair is recorded and survives a reload; the copy
// button copies this scenario; another circuit starts clean.
const SHARED = `${BASE}/lab?era=2023-2025&circuit=miami&sc=2.5&pit=24&plan=M21-H&race=126`;
await page.goto(SHARED, { waitUntil: 'networkidle', timeout: 120000 });
await settle();
// A link from before the tabs, with a plan in it, opens on Compare.
if ((await page.getByRole('tab', { selected: true }).textContent().catch(() => '')) !== 'Compare') failures.push('shared link: did not open on Compare');
if ((await page.locator('section[aria-labelledby="own-title"] input[type="number"]').first().inputValue()) !== '21') failures.push('shared link: own plan not restored');
const h2h = page.locator('[data-testid="h2h-result"]');
await h2h.waitFor({ timeout: 60000 }).catch(() => failures.push('head-to-head: no result'));
if (!/finishes ahead in \d+% of 2,000 races/.test(await h2h.innerText().catch(() => ''))) failures.push('head-to-head: no win rate');
if (!(await page.locator('select[aria-labelledby="h2h-a"] option', { hasText: 'Your plan:' }).count())) {
  failures.push('head-to-head: your plan is not offered');
}
const pickB = page.locator('select[aria-labelledby="h2h-b"]');
const third = await pickB.locator('option').nth(2).getAttribute('value');
await pickB.selectOption(third);
await settle();
const vs = new URL(page.url()).searchParams.get('vs');
if (!vs || !vs.endsWith(`~${third}`)) failures.push(`head-to-head: pair not in the link (vs=${vs})`);
await page.reload({ waitUntil: 'networkidle', timeout: 120000 });
await settle();
if ((await pickB.inputValue()) !== third) failures.push('head-to-head: pair lost on reload');
await page.getByRole('tab', { name: 'Plan' }).click();
await page.locator('#panel-plan input[type="range"]').first().waitFor({ timeout: 30000 }).catch(() => {});
const sliders = await page.locator('#panel-plan input[type="range"]').evaluateAll((els) => els.map((e) => e.value));
if (!(sliders.includes('2.5') && sliders.includes('24'))) failures.push(`shared link: sliders show ${sliders}`);
// Arrow keys move along the tabs; the Watch tab shows the race from the link.
await page.getByRole('tab', { name: 'Plan' }).press('ArrowRight');
await settle();
if ((await page.getByRole('tab', { selected: true }).textContent()) !== 'Watch') failures.push('tabs: ArrowRight did not move to Watch');
await page.getByText('Race 127 of 2,000').waitFor({ timeout: 60000 }).catch(() => failures.push('shared link: simulated race 127 not shown'));
await page.getByRole('button', { name: 'Copy link to this scenario' }).click();
const copied = await page.evaluate(() => navigator.clipboard.readText()).catch(() => '');
const cp = new URL(copied || 'http://x/');
if (cp.searchParams.get('circuit') !== 'miami' || cp.searchParams.get('vs') !== vs || cp.searchParams.get('race') !== '126'
    || cp.searchParams.get('tab') !== 'watch') {
  failures.push(`copy link: copied "${copied}"`);
}
await page.getByRole('option', { name: /Belgian Grand Prix/ }).click();
await settle();
const left = [...new URL(page.url()).searchParams.keys()].filter((k) => ['sc', 'pit', 'plan', 'vs'].includes(k));
if (left.length) failures.push(`circuit change kept ${left.join(', ')} from the last circuit`);
if (new URL(page.url()).searchParams.get('tab') !== 'watch') failures.push('circuit change: left the Watch tab');
console.log('checked shared scenario links and head-to-head');

// The real race plays on the track map from the real lap times: Bahrain 2023 ends with the real result, and a race
// whose timing has a long gap says so instead.
await page.goto(`${BASE}/replay?era=2023-2025&race=2023-1`, { waitUntil: 'networkidle', timeout: 120000 });
await settle();
const real = page.locator('section[aria-labelledby="real-title"]');
await real.locator('ol[aria-label="Running order"] li').nth(19).waitFor({ timeout: 60000 })
  .catch(() => failures.push('real race: no running order for 20 cars'));
if (!(await real.locator('svg[role="img"] circle').count())) failures.push('real race: no cars on the track map');
if (!(await real.getByRole('combobox', { name: 'Playback speed' }).count())) failures.push('real race: no playback speed');
await real.locator('input[type="range"]').fill('57');
await page.waitForTimeout(500);
const podium = (await real.locator('ol[aria-label="Running order"]').innerText()).split('\n').slice(0, 6).join(' ');
if (!/1\s+VER\s+Winner\s+2\s+PER\s+\+12\.0 s/.test(podium)) failures.push(`real race: wrong result at the flag (${podium})`);
await page.goto(`${BASE}/replay?era=2023-2025&race=2025-6`, { waitUntil: 'networkidle', timeout: 120000 });
await page.locator('[data-testid="trace-unavailable"]').waitFor({ timeout: 60000 })
  .catch(() => failures.push('real race: Miami 2025 should explain that its timing is incomplete'));
console.log('checked the real-race replay');

await page.goto(`${BASE}/legacy`, { waitUntil: 'networkidle' });
if (new URL(page.url()).pathname !== '/lab') failures.push(`/legacy: expected a redirect to /lab, got ${page.url()}`);
console.log('checked /legacy redirects to /lab');

// Team pace: every team ranked with a gap, a season switch, teammates; a season left in the link from the other
// era gives way to the era's latest season.
await page.goto(`${BASE}/pace?era=2023-2025&season=2023`, { waitUntil: 'networkidle' });
await settle();
if ((await page.locator('ol[aria-label="Teams, fastest first"] > li').count()) < 10) failures.push('pace: fewer than ten teams ranked');
if (!(await page.getByRole('heading', { name: /^2023: average gap/ }).count())) failures.push('pace: season from the link not shown');
if (!(await page.getByRole('radio', { name: '2025', exact: true }).count())) failures.push('pace: no season switch');
if (!(await page.getByText(/faster than|too close to call/).count())) failures.push('pace: no teammate comparison');
await page.goto(`${BASE}/pace?era=2026&season=2023`, { waitUntil: 'networkidle' });
await settle();
if (!(await page.getByRole('heading', { name: /^2026: average gap/ }).count())) failures.push('pace: 2026 era still shows a 2023 season');
console.log('checked team pace');

// Undercut: the Lab's circuit facts say what passing takes, and the tool answers both ways.
await page.goto(`${BASE}/lab?era=2023-2025&circuit=monte-carlo&tab=craft`, { waitUntil: 'networkidle' });
await settle();
if (!(await page.getByText('To pass here').count())) failures.push('undercut: no passing fact for the circuit');
await page.getByRole('button', { name: 'Compare the options' }).click();
await page.getByText('Overcut: they pit first, you stay out').waitFor({ timeout: 20000 }).catch(() => {});
if ((await page.locator('section[aria-labelledby="undercut-title"] tbody tr').count()) !== 6) failures.push('undercut: expected six options');
console.log('checked undercut');

// Race the field: the plan on a full grid gives a finishing place.
await page.getByRole('button', { name: 'Race the field' }).click();
await page.getByTestId('traffic-place').waitFor({ timeout: 30000 }).catch(() => {});
if (!/^P\d+/.test((await page.getByTestId('traffic-place').textContent().catch(() => '')) || '')) failures.push('traffic: no finishing place');
console.log('checked race the field');

// Rank the top plans from that slot: a table with one row per plan.
await page.getByRole('button', { name: 'Rank the top plans from this slot' }).click();
await page.getByTestId('traffic-ranking').waitFor({ timeout: 60000 }).catch(() => {});
const rows = await page.getByTestId('traffic-ranking').locator('tbody tr').count().catch(() => 0);
if (rows < 1) failures.push('traffic ranking: no plans ranked');
console.log(`checked the traffic ranking (${rows} plans)`);

await browser.close();
for (const r of rejected) failures.push(`the API refused a request the app made: ${r}`);
if (failures.length) {
  console.error(`\n${failures.length} problem(s):\n- ${failures.join('\n- ')}`);
  process.exit(1);
}
console.log('\nAll screens OK');
