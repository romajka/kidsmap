const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const {JSDOM} = require(process.env.KIDSMAP_JSDOM || 'jsdom');
const bundle = '/static/js/catalog_map_bundle.js';
const settled = () => new Promise(resolve => setImmediate(resolve));

function setup(hash = '', lateShell = false) {
  const dom = new JSDOM(`
    <template data-catalog-map-styles><link rel="stylesheet" href="/map.css"></template>
    <button data-catalog-list-view>List</button><button data-catalog-map-open>Map</button>
    <div data-catalog-map-status role="status" hidden></div>
    <section id="catalog-map-panel" data-catalog-map-panel data-catalog-map-bundle="${bundle}"
      data-loading-message="Loading map…" data-error-message="Map unavailable" hidden></section>
  `, {url: 'https://example.test/catalog/?category=ART' + hash, runScripts: 'outside-only'});
  const {window} = dom;
  const doc = window.document;
  const panel = doc.querySelector('[data-catalog-map-panel]');
  const open = doc.querySelector('[data-catalog-map-open]');
  const status = doc.querySelector('[data-catalog-map-status]');
  const loadShell = () => window.eval(fs.readFileSync('static/js/lazy_sections.js', 'utf8'));
  if (!lateShell) loadShell();
  const style = () => doc.querySelector('link[href="/map.css"]');
  window.eval(fs.readFileSync('static/js/catalog_map_boot.js', 'utf8'));
  return {window, doc, panel, open, status, style, loadShell, script: () => doc.querySelector('script[src="' + bundle + '"]')};
}

test('a closed catalog waits for an explicit map request, then starts the bundle and styles together and opens only when both are ready', async () => {
  const s = setup();
  try {
    assert.equal(s.script(), null);
    assert.equal(s.style(), null);
    s.open.click();
    const script = s.script();
    assert.ok(script);
    assert.equal(s.doc.querySelector('template').nextElementSibling, s.style());
    assert.equal(s.open.getAttribute('aria-busy'), 'true');
    assert.equal(s.status.textContent, 'Loading map…');
    assert.equal(s.panel.hidden, true);

    let calls = 0;
    s.window.kidsMapOpenCatalogMap = () => { calls++; s.panel.hidden = false; };
    script.dispatchEvent(new s.window.Event('load'));
    await settled();
    assert.equal(calls, 0);
    assert.equal(s.panel.hidden, true);
    assert.equal(s.open.getAttribute('aria-busy'), 'true');
    s.style().dispatchEvent(new s.window.Event('load'));
    await settled();
    assert.equal(calls, 1);
    assert.equal(s.open.getAttribute('aria-busy'), null);
    assert.equal(s.status.hidden, true);
    s.open.click();
    assert.equal(calls, 1, 'only the map UI should handle clicks after handoff');
    assert.equal(s.script(), script);
  } finally {
    s.window.close();
  }
});

test('a direct map link waits for the shared loader when the bootstrap executes first', async () => {
  const s = setup('#catalog-map-panel', true);
  try {
    assert.equal(s.style(), null);
    assert.ok(s.script(), 'the bundle can start while public shell scripts execute');
    s.loadShell();
    s.window.kidsMapOpenCatalogMap = () => { s.panel.hidden = false; };
    s.script().dispatchEvent(new s.window.Event('load'));
    await settled();
    assert.ok(s.style());
    assert.equal(s.panel.hidden, true);
    s.style().dispatchEvent(new s.window.Event('load'));
    await settled();
    assert.equal(s.panel.hidden, false);
  } finally {
    s.window.close();
  }
});

test('the map can load its stylesheet when the shared shell is unavailable', async () => {
  const s = setup('#catalog-map-panel', true);
  try {
    s.window.kidsMapOpenCatalogMap = () => { s.panel.hidden = false; };
    s.script().dispatchEvent(new s.window.Event('load'));
    await settled();
    const style = s.style();
    assert.ok(style);
    assert.equal(s.doc.querySelector('template').nextElementSibling, style);
    assert.equal(s.panel.hidden, true);
    style.dispatchEvent(new s.window.Event('load'));
    await settled();
    assert.equal(s.panel.hidden, false);
  } finally {
    s.window.close();
  }
});

test('Escape cancels a direct map link while its styles are pending and keeps the catalog filters', async () => {
  const s = setup('#catalog-map-panel');
  try {
    const script = s.script();
    assert.ok(script);
    s.window.kidsMapOpenCatalogMap = () => assert.fail('canceled open must stay closed');
    script.dispatchEvent(new s.window.Event('load'));
    await settled();
    s.doc.dispatchEvent(new s.window.KeyboardEvent('keydown', {key: 'Escape', cancelable: true}));
    assert.equal(s.window.location.hash, '');
    assert.equal(s.window.location.search, '?category=ART');
    assert.equal(s.doc.activeElement, s.open);
    assert.equal(s.status.hidden, true);

    s.style().dispatchEvent(new s.window.Event('load'));
    await settled();
    assert.equal(s.panel.hidden, true);
  } finally {
    s.window.close();
  }
});

test('leaving a direct map link while loading leaves the results list selected', async () => {
  const s = setup('#catalog-map-panel');
  try {
    const script = s.script();
    s.window.location.hash = '#results';
    s.window.dispatchEvent(new s.window.Event('hashchange'));
    assert.equal(s.status.hidden, true);
    s.window.kidsMapOpenCatalogMap = () => assert.fail('navigation has already changed the target');
    script.dispatchEvent(new s.window.Event('load'));
    s.style().dispatchEvent(new s.window.Event('load'));
    await settled();
    assert.equal(s.panel.hidden, true);
  } finally {
    s.window.close();
  }
});

test('a failed bundle leaves the list available and the latest map button can retry', async () => {
  const s = setup();
  try {
    s.open.click();
    const first = s.script();
    s.style().dispatchEvent(new s.window.Event('load'));
    first.dispatchEvent(new s.window.Event('error'));
    await settled();
    assert.equal(s.script(), null);
    assert.equal(s.panel.hidden, true);
    assert.equal(s.status.textContent, 'Map unavailable');
    assert.equal(s.open.getAttribute('aria-busy'), null);
    const replacement = s.open.cloneNode();
    s.open.replaceWith(replacement);
    replacement.click();
    assert.notEqual(s.script(), first);
    assert.equal(replacement.getAttribute('aria-busy'), 'true');

    s.window.kidsMapOpenCatalogMap = () => { s.panel.hidden = false; };
    s.script().dispatchEvent(new s.window.Event('load'));
    await settled();
    assert.equal(s.panel.hidden, false);
    assert.equal(replacement.getAttribute('aria-busy'), null);
  } finally {
    s.window.close();
  }
});

test('failed map styles can be retried while keeping the evaluated map bundle', async () => {
  const s = setup();
  try {
    s.open.click();
    const script = s.script();
    const firstStyle = s.style();
    s.window.kidsMapOpenCatalogMap = () => { s.panel.hidden = false; };
    firstStyle.dispatchEvent(new s.window.Event('error'));
    script.dispatchEvent(new s.window.Event('load'));
    await settled();
    assert.equal(s.panel.hidden, true);
    assert.equal(s.status.textContent, 'Map unavailable');
    assert.equal(s.open.getAttribute('aria-busy'), null);
    assert.equal(s.style(), null);

    s.open.click();
    assert.equal(s.script(), script);
    assert.ok(s.style());
    assert.notEqual(s.style(), firstStyle);
    s.style().dispatchEvent(new s.window.Event('load'));
    await settled();
    assert.equal(s.panel.hidden, false);
    assert.equal(s.status.hidden, true);
  } finally {
    s.window.close();
  }
});
