const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const test = require('node:test');
const { JSDOM } = require(process.env.KIDSMAP_JSDOM || 'jsdom');

const source = readFileSync(join(__dirname, '../../static/js/home_sections.js'), 'utf8');

async function setup(t, { hash = '#faq', navigation = 'navigate' } = {}) {
  const dom = new JSDOM(
    '<template id="home-rail-card-refinements"></template>'
      + '<template id="home-rail-card-styles"></template>'
      + '<template id="home-specialist-styles"></template>'
      + '<template id="home-event-controls-styles"></template>'
      + '<template id="home-afisha-card-styles"></template>'
      + '<template id="home-section-styles"></template>'
      + '<template id="home-scene-layout-styles"></template>'
      + '<template id="home-phone-styles"></template>'
      + '<section id="home-afisha"></section><section id="faq"></section>',
    { url: 'https://kidsmap.test/ru/' + hash, runScripts: 'outside-only' },
  );
  t.after(() => dom.window.close());
  const { window } = dom;
  const { document } = window;
  const scrolls = [];
  const requested = [];
  let finishStyles;
  let finishFonts;
  const pending = new Promise(resolve => { finishStyles = resolve; });
  const fontsReady = new Promise(resolve => { finishFonts = resolve; });
  Object.defineProperty(document, 'fonts', { value: { ready: fontsReady } });
  window.performance.getEntriesByType = () => [{ type: navigation }];
  window.requestAnimationFrame = callback => queueMicrotask(callback);
  window.KidsMapLoadDeferredStyle = anchor => {
    requested.push(anchor.id);
    return pending;
  };
  const target = document.getElementById(hash.slice(1));
  if (target) target.scrollIntoView = options => scrolls.push({ ...options });

  const ready = new Promise(resolve => document.addEventListener('DOMContentLoaded', resolve, { once: true }));
  window.eval(source);
  await ready;
  return { window, requested, scrolls, finishStyles, finishFonts };
}

const settle = () => new Promise(resolve => setImmediate(resolve));

test('realigns a direct FAQ link once after the earlier sections have styles', async t => {
  const { requested, scrolls, finishStyles, finishFonts } = await setup(t);
  assert.deepEqual(requested, [
    'home-rail-card-refinements', 'home-rail-card-styles', 'home-specialist-styles',
    'home-event-controls-styles', 'home-afisha-card-styles', 'home-section-styles', 'home-scene-layout-styles',
    'home-phone-styles',
  ]);
  assert.deepEqual(scrolls, []);

  finishStyles(true);
  await settle();
  assert.deepEqual(scrolls, []);
  finishFonts();
  await settle();
  assert.deepEqual(scrolls, [{ block: 'start', behavior: 'instant' }]);
});

test('an Afisha deep link leaves the scene styles deferred', async t => {
  const { requested, scrolls, finishStyles, finishFonts } = await setup(t, { hash: '#home-afisha' });
  assert.deepEqual(requested, [
    'home-rail-card-refinements', 'home-rail-card-styles', 'home-specialist-styles',
    'home-event-controls-styles', 'home-afisha-card-styles', 'home-section-styles', 'home-phone-styles',
  ]);
  finishStyles(true);
  finishFonts();
  await settle();
  assert.deepEqual(scrolls, [{ block: 'start', behavior: 'instant' }]);
});

test('manual scrolling cancels pending fragment realignment', async t => {
  const { window, scrolls, finishStyles, finishFonts } = await setup(t);
  window.dispatchEvent(new window.WheelEvent('wheel', { deltaY: 1500 }));
  finishStyles(true);
  finishFonts();
  await settle();
  assert.deepEqual(scrolls, []);
});

test('history navigation and the ordinary home URL keep native loading', async t => {
  for (const options of [{ navigation: 'back_forward' }, { hash: '' }]) {
    const { requested, scrolls } = await setup(t, options);
    assert.deepEqual(requested, []);
    assert.deepEqual(scrolls, []);
  }
});
