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

await page.goto(`${BASE}/legacy`, { waitUntil: 'domcontentloaded' });
await page.waitForTimeout(4000);
if (!(await page.getByText('STRATEGY DASHBOARD').count())) failures.push('/legacy: old dashboard did not render');
console.log('checked /legacy');

await browser.close();
if (failures.length) {
  console.error(`\n${failures.length} problem(s):\n- ${failures.join('\n- ')}`);
  process.exit(1);
}
console.log('\nAll screens OK');
