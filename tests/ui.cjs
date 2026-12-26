const assert = require('node:assert/strict');
const { pathToFileURL } = require('node:url');
const { resolve } = require('node:path');
const { chromium } = require('playwright-core');
const index = pathToFileURL(resolve(__dirname, '../index.html')).href;

async function checkProgress(page) {
  const [actual, expected] = await page.evaluate(async () => {
    await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    const bar = document.querySelector('#progress');
    return [bar.getBoundingClientRect().width / innerWidth,
      scrollY / (document.documentElement.scrollHeight - innerHeight)];
  });
  assert.ok(expected > 0 && Math.abs(actual - expected) < .001, `${actual} vs ${expected}`);
}

async function check(browser, javaScriptEnabled) {
  const page = await browser.newPage({ javaScriptEnabled, viewport: { width: 1280, height: 800 } });
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  let lookups = 0;
  await page.route('**/*', route => {
    const url = new URL(route.request().url());
    if (url.protocol === 'file:') return route.continue();
    if (url.hostname !== 'api.github.com') return route.abort();
    lookups++;
    if (lookups > 1) return route.abort();
    return route.fulfill({ headers: { 'Access-Control-Allow-Origin': '*' }, json: [
      { name: 'kosmos', pushed_at: '2026-01-01T12:00:00Z' },
      { name: 'cool-tech', pushed_at: 'invalid' },
    ] });
  });
  await page.goto(index);
  await page.evaluate(() => document.fonts.ready);
  if (javaScriptEnabled) await page.evaluate(() => Promise.all(document.getAnimations().map(a => a.finished)));
  const clipped = await page.locator('h1 i').evaluateAll(lines => lines.map(line =>
    line.getBoundingClientRect().bottom > line.parentElement.getBoundingClientRect().bottom + 1));
  const buttons = await page.locator('.filters button:visible').count();
  assert.deepEqual({ clipped, buttons }, { clipped: [false, false], buttons: javaScriptEnabled ? 8 : 0 });
  assert.equal(await page.locator('#applist li:visible').count(), 60);
  const saved = page.locator('[data-f=push]').filter({ hasText: 'Saved' });
  if (javaScriptEnabled) {
    assert.equal(await page.locator('.state.unknown + time:visible').count(), 5);
    assert.equal(await saved.count(), 4);
    assert.match(await page.locator('#kosmos [data-f=push]').textContent(), /GitHub/);
    const first = await page.locator('.state + time').first().getAttribute('datetime');
    assert.ok(Number.isFinite(Date.parse(first)));
    await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')));
    await page.setViewportSize({ width: 390, height: 844 });
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= 390));
    await page.setViewportSize({ width: 1280, height: 800 });
    assert.equal(lookups, 1);
    await page.clock.setFixedTime(new Date(Date.parse(first) + 360000));
    await page.evaluate(() => {
      document.dispatchEvent(new Event('visibilitychange'));
    });
    await page.waitForFunction(() => [...document.querySelectorAll('[data-f=push]')]
      .every(el => el.textContent.includes('Saved')), null, { timeout: 3000 });
    assert.equal(lookups, 2);
    assert.match(await page.locator('#kosmos [data-f=push]').textContent(), /19 Dec 2026/);
    await page.locator('.state.unknown + time').last().waitFor();
    const next = await page.locator('.state + time').first().getAttribute('datetime');
    assert.equal(Date.parse(next) - Date.parse(first), 360000);
    await page.locator('.filters').evaluate(el => el.scrollIntoView({ behavior: 'instant' }));
    await checkProgress(page);
    await page.locator('button[data-kind=tools]').press('Enter');
    assert.equal(await page.locator('#applist li:visible').count(), 14);
    assert.equal(await page.locator('#apps-live[aria-live=polite]').textContent(), 'Showing 14 apps');
    await checkProgress(page);
    await page.setViewportSize({ width: 1280, height: 540 });
    await checkProgress(page);
    await page.locator('button[data-kind=all]').click();
    assert.equal(await page.locator('#applist li:visible').count(), 60);
    await checkProgress(page);
  } else {
    assert.equal(await saved.count(), 5);
    assert.equal(lookups, 0);
  }
  assert.deepEqual(errors, []);
  await page.close();
}

(async () => {
  const browser = await chromium.launch({ headless: true, executablePath: process.env.CHROME_PATH,
    args: ['--host-resolver-rules=MAP * ~NOTFOUND'] });
  try {
    for (const enabled of [false, true]) {
      await check(browser, enabled);
      console.log(`Passed: JavaScript ${enabled ? 'on' : 'off'}`);
    }
  } finally { await browser.close(); }
})();
