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
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
page.on('pageerror', (e) => failures.push(`page error: ${e.message}`));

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
await page.goto(`${BASE}/lab?era=2023-2025&circuit=monte-carlo`, { waitUntil: 'networkidle' });
await settle();
await page.locator('input[type="number"]').first().fill('60');
await navigate('/lab?era=2023-2025&circuit=spa-francorchamps');
await page.getByRole('button', { name: 'Simulate plan' }).click();
await settle();
if (await page.locator('[role="alert"]').count()) {
  failures.push(`own plan after a circuit change: ${await page.locator('[role="alert"]').first().innerText()}`);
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
const mirrorShown = await page.getByText('Either order').count();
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
await page.goto(`${BASE}/lab?era=2023-2025&circuit=jeddah`, { waitUntil: 'networkidle' });
await settle();
const race = page.locator('section[aria-labelledby=sample-title]');
const raceNo = async () => (await race.getByText(/^Race [\d,]+ of 2,000$/).textContent().catch(() => null));
const first = await raceNo();
if (!first) failures.push('lab: no simulated race shown');
const lapNow = async () => Number((await race.getByRole('slider', { name: 'Lap' }).inputValue().catch(() => '0')) || 0);
const lapAtStart = await lapNow();
await page.waitForTimeout(3000);
if (!((await lapNow()) > lapAtStart)) failures.push('lab: simulated race is not playing');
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

await page.goto(`${BASE}/legacy`, { waitUntil: 'networkidle' });
if (!page.url().endsWith('/lab')) failures.push(`/legacy: expected a redirect to /lab, got ${page.url()}`);
console.log('checked /legacy redirects to /lab');

await browser.close();
if (failures.length) {
  console.error(`\n${failures.length} problem(s):\n- ${failures.join('\n- ')}`);
  process.exit(1);
}
console.log('\nAll screens OK');
