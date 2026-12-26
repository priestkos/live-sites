const assert = require('node:assert/strict');
const { pathToFileURL } = require('node:url');
const { resolve } = require('node:path');
const { chromium } = require('playwright-core');
const index = pathToFileURL(resolve(__dirname, '../index.html')).href;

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
