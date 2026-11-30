const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { context } = require('../place_addition/helpers.cjs');
const { chromium } = require(process.env.KIDSMAP_PLAYWRIGHT_MODULE || 'playwright');

async function capture(browser, fixture, origin, name, route, width, output, menu) {
  const authenticated = ['account-ru', 'place-add-ru'].includes(name);
  const viewport = { width, height: width === 390 ? 844 : 900 };
  const browserContext = await context(browser, origin, width);
  try {
    // Use the real QA session only for the protected pages.
    if (authenticated) {
      await browserContext.addCookies([{ ...fixture.session, url: origin }]);
    }
    const page = await browserContext.newPage();
    await page.setViewportSize(viewport);
    const time = Date.parse(fixture.now);
    await page.clock.install({ time: new Date(time - 2000) });
    await page.clock.pauseAt(new Date(time));
    // Force lazy photos to load during parsing so offscreen content is ready
    // without scrolling. Removing sizes=auto is required for eager srcsets.
    await page.route(url => url.origin === origin, async route => {
      if (route.request().resourceType() !== 'document') return route.fallback();
      const response = await route.fetch({ maxRedirects: 0 });
      if (!response.ok() || !response.headers()['content-type']?.includes('text/html')) {
        return route.fulfill({ response });
      }
      const html = (await response.text()).replace(/<img\b[^>]*>/gi, tag => {
        if (!/\bloading=(["'])lazy\1/i.test(tag)) return tag;
        return tag.replace(/\bloading=(["'])lazy\1/i, 'loading="eager"')
          .replace(/\bsizes=(["'])auto,\s*/i, 'sizes=$1');
      });
      return route.fulfill({ response, body: html });
    });
    const failures = new Set();
    page.on('pageerror', error => failures.add(error.message));
    page.on('console', message => {
      if (message.type() === 'error' && !message.text().includes('net::ERR_BLOCKED_BY_CLIENT')) {
        failures.add(message.text());
      }
    });
    page.on('response', response => {
      const url = new URL(response.url());
      if (url.origin === origin && response.status() >= 400) {
        failures.add(`HTTP ${response.status()} ${url.pathname}`);
      }
    });
    const destination = new URL(route, origin);
    const response = await page.goto(destination.href, { waitUntil: 'load' });
    assert.equal(response?.status(), 200);
    assert.equal(new URL(page.url()).pathname, destination.pathname);
    assert.equal(await page.locator('html').getAttribute('lang'), name.endsWith('-az') ? 'az' : 'ru');
    const heading = fixture.markers[name];
    if (heading) {
      assert(await page.getByText(heading, { exact: false }).first().isVisible(), `Missing fixture: ${heading}`);
    }
    if (menu) {
      const toggle = page.locator('button[aria-controls="km-mobile-drawer"]');
      await toggle.click();
      assert.equal(await toggle.getAttribute('aria-expanded'), 'true');
      await page.locator('#km-mobile-drawer').waitFor({ state: 'visible' });
    }
    // Freeze decorative CSS as well as the JS clock before layout is sampled.
    await page.addStyleTag({
      content: '*, *::before, *::after { animation: none !important; transition: none !important; }',
    });
    await page.evaluate(() => document.fonts.ready.then(() => {}));
    await page.waitForFunction(() => [...document.images].every(image => {
      if (!image.getClientRects().length || !image.getAttribute('src')) return true;
      if (new URL(image.src).origin !== location.origin) return true;
      return image.complete && image.naturalWidth > 0;
    }), null, { polling: 50 });
    await page.waitForLoadState('networkidle');
    await page.evaluate(async () => {
      const images = [...document.images].filter(image => image.naturalWidth && image.getClientRects().length);
      await Promise.all(images.map(image => image.decode()));
    });
    const overflow = await page.evaluate(() => ({
      viewport: document.documentElement.clientWidth,
      width: document.documentElement.scrollWidth,
      height: Math.max(document.body.scrollHeight, document.documentElement.scrollHeight,
        document.body.offsetHeight, document.documentElement.offsetHeight, document.documentElement.clientHeight),
    }));
    assert(overflow.width <= overflow.viewport, `Horizontal overflow (${overflow.width} > ${overflow.viewport}px)`);
    const filename = `${name}${menu ? '-menu' : ''}-${width}.png`;
    await page.screenshot({
      path: path.join(output, filename), fullPage: !menu, animations: 'disabled',
      caret: 'hide', scale: 'css',
      // Invisible off-canvas descendants can enlarge Playwright's full-page rectangle.
      clip: menu ? undefined : { x: 0, y: 0, width, height: overflow.height },
    });
    assert.deepEqual([...failures], [], 'Browser console, exceptions and same-origin HTTP errors');
    console.log(`Captured ${filename}`);
  } catch (error) {
    throw new Error(`${name} at ${width}px: ${error.message}`, { cause: error });
  } finally {
    await browserContext.close();
  }
}

async function main() {
  const [manifest, origin, output] = process.argv.slice(2);
  const fixture = JSON.parse(fs.readFileSync(manifest, 'utf8'));
  const browser = await chromium.launch({ headless: true, args: ['--disable-webgl', '--disable-gpu', '--force-color-profile=srgb'] });
  try {
    for (const [name, route] of fixture.routes) {
      for (const width of [390, 1366]) {
        await capture(browser, fixture, origin, name, route, width, output, false);
      }
    }
    await capture(browser, fixture, origin, 'home-ru', '/ru/', 390, output, true);
  } finally {
    await browser.close();
  }
}

main().catch(error => { console.error(error); process.exitCode = 1; });
