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
  await page.route('**/*', route => route.request().url().startsWith('file:') ? route.continue() : route.abort());
  await page.goto(index);
  await page.evaluate(() => document.fonts.ready);
  if (javaScriptEnabled) await page.evaluate(() => Promise.all(document.getAnimations().map(a => a.finished)));
  const clipped = await page.locator('h1 i').evaluateAll(lines => lines.map(line =>
    line.getBoundingClientRect().bottom > line.parentElement.getBoundingClientRect().bottom + 1));
  const buttons = await page.locator('.filters button:visible').count();
  assert.deepEqual({ clipped, buttons }, { clipped: [false, false], buttons: javaScriptEnabled ? 8 : 0 });
  assert.equal(await page.locator('#applist li:visible').count(), 60);
  if (javaScriptEnabled) {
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
