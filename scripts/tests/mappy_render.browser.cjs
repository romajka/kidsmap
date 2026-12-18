const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const path = require('node:path');
const {test} = require('node:test');
const {chromium} = require('playwright');

test('home Mappy greets without a click and accepts a tap anywhere on his button', async () => {
  const browser = await chromium.launch({
    channel: process.env.CHROME_CHANNEL || undefined,
    args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader'],
  });
  try {
    const page = await browser.newPage({hasTouch: true});
    const hint = readFileSync(path.join(__dirname, '../../src/catalog/templates/includes/mappy_tap_hint.html'), 'utf8');
    await page.route('https://mappy.invalid/**', route => {
      const file = new URL(route.request().url()).pathname;
      if (file === '/') return route.fulfill({contentType: 'text/html', body: `
        <link rel="stylesheet" href="/css/motion.css">
        <link rel="stylesheet" href="/css/components/mappy_home.css">
        <body class="page-home">
        <div data-mappy-helper>
          <template data-mappy-tip-copy><span>Next tip</span></template>
          <div data-mappy-content>
            <button class="mappy-portrait" data-mappy3d="welcome" style="width:112px;height:132px">
              <span data-mappy-fallback>Bear</span>${hint}
            </button>
            <span data-mappy-text>First tip</span><button data-mappy-dismiss hidden></button>
          </div>
          <button data-mappy-restore hidden></button>
        </div>
        <script src="/js/mappy.js"></script>
        <script src="/js/mappy3d_boot.js" data-module="/3d/mappy3d.js" data-model="/3d/mappy.glb"></script>`});
      return route.fulfill({path: path.join(__dirname, '../../static', file)});
    });
    await page.goto('https://mappy.invalid/');
    const portrait = page.locator('[data-mappy3d]');
    await page.waitForSelector('[data-mappy3d-state="ready"]', {timeout: 10000});
    assert.equal(await portrait.locator('canvas').count(), 1);
    assert.equal(await page.locator('[data-mappy-tap-hint]').isVisible(), true);
    assert.equal(await portrait.locator('.mappy-tap-hand').evaluate(el => getComputedStyle(el).animationIterationCount), '2');
    assert.equal(await portrait.locator('.mappy-tap-wave').evaluate(el => getComputedStyle(el).animationName), 'mappy-tap-ripple');
    await portrait.evaluate(el => {
      window.touches = [];
      el.mappy.on('touch', zone => window.touches.push(zone));
    });
    // The visible glove extends past the 3D mesh, inside the button.
    await portrait.tap({position: {x: 105, y: 123}});
    assert.deepEqual(await page.evaluate(() => window.touches), ['belly']);
    assert.equal(await page.locator('[data-mappy-tap-hint]').isHidden(), true);
    await portrait.press('Enter');
    assert.equal(await page.evaluate(() => window.touches.length), 2);

    await page.setViewportSize({width: 390, height: 844});
    await page.reload();
    await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
    assert.equal(await portrait.getAttribute('data-mappy3d-state'), null);
    await portrait.tap();
    await page.waitForSelector('[data-mappy3d-state="ready"]', {timeout: 10000});
    assert.equal(await portrait.locator('canvas').count(), 1);
    assert.equal(await page.locator('[data-mappy-tap-hint]').isHidden(), true);

    await page.emulateMedia({reducedMotion: 'reduce'});
    await page.reload();
    assert.equal(await portrait.evaluate(el => el.getAnimations({subtree: true}).length), 0);
    await portrait.press('Space');
    assert.notEqual(await page.locator('[data-mappy-text]').textContent(), 'First tip');
    assert.equal(await portrait.getAttribute('data-mappy3d-state'), null);
  } finally {
    await browser.close();
  }
});

test('a visible Mappy renders once per frame, including after scrolling back', async () => {
  const browser = await chromium.launch({
    channel: process.env.CHROME_CHANNEL || undefined,
    args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader'],
  });
  try {
    const page = await browser.newPage();
    let releaseModel;
    const modelGate = new Promise(resolve => { releaseModel = resolve; });
    await page.route('https://mappy.invalid/**', async route => {
      const file = new URL(route.request().url()).pathname;
      if (file === '/') return route.fulfill({contentType:'text/html', body:`
        <body style="min-height:300vh"><div data-mappy3d style="width:120px;height:140px"></div>
        <script src="/js/mappy3d_boot.js" data-module="/3d/mappy3d.js" data-model="/3d/mappy.glb"></script>`});
      if (file === '/3d/mappy.glb') await modelGate;
      return route.fulfill({path:path.join(__dirname, '../../static', file)});
    });
    await page.addInitScript(() => {
      window.frameCounts = [];
      const request = window.requestAnimationFrame.bind(window);
      let lastTime, seen;
      window.requestAnimationFrame = callback => request(time => {
        if (time !== lastTime) {
          seen = new Map();
          lastTime = time;
          window.frameCounts.push(0);
        }
        const count = (seen.get(callback) || 0) + 1;
        seen.set(callback, count);
        const last = window.frameCounts.length - 1;
        window.frameCounts[last] = Math.max(window.frameCounts[last], count);
        callback(time);
      });
    });
    const modelRequested = page.waitForRequest('**/mappy.glb');
    await page.goto('https://mappy.invalid/', {waitUntil:'domcontentloaded'});
    await modelRequested;
    await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
    releaseModel();
    await page.waitForFunction(() => document.querySelector('[data-mappy3d]').mappy?.ready);

    async function checkFrames() {
      await page.evaluate(() => { window.frameCounts.length = 0; });
      await page.waitForFunction(() => window.frameCounts.length >= 6, null, {polling:25});
      const counts = await page.evaluate(() => window.frameCounts.slice(1));
      assert.ok(counts.every(count => count === 1), `callbacks per frame: ${counts}`);
    }
    await checkFrames();
    await page.evaluate(() => scrollTo(0, innerHeight * 2));
    await page.waitForFunction(() => document.querySelector('[data-mappy3d]').getBoundingClientRect().bottom < 0);
    await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
    await page.evaluate(() => scrollTo(0, 0));
    await checkFrames();
  } finally {
    await browser.close();
  }
});
