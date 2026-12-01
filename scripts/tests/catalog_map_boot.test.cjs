const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const {JSDOM} = require(process.env.KIDSMAP_JSDOM || 'jsdom');
const bundle = '/static/js/catalog_map_bundle.js';

function setup(hash = '') {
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
  const styles = [];
  window.KidsMapLoadDeferredStyle = anchor => styles.push(anchor.content.querySelector('link').getAttribute('href'));
  window.eval(fs.readFileSync('static/js/catalog_map_boot.js', 'utf8'));
  return {window, doc, panel, open, status, styles, script: () => doc.querySelector('script[src="' + bundle + '"]')};
}

test('a closed catalog waits for an explicit map request, then starts the bundle and styles together', () => {
  const s = setup();
  try {
    assert.equal(s.script(), null);
    assert.deepEqual(s.styles, []);
    s.open.click();
    const script = s.script();
    assert.ok(script);
    assert.deepEqual(s.styles, ['/map.css']);
    assert.equal(s.open.getAttribute('aria-busy'), 'true');
    assert.equal(s.status.textContent, 'Loading map…');
    assert.equal(s.panel.hidden, true);

    let calls = 0;
    s.window.kidsMapOpenCatalogMap = () => { calls++; s.panel.hidden = false; };
    script.dispatchEvent(new s.window.Event('load'));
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

test('Escape cancels a direct map link while its script is pending and keeps the catalog filters', () => {
  const s = setup('#catalog-map-panel');
  try {
    const script = s.script();
    assert.ok(script);
    s.doc.dispatchEvent(new s.window.KeyboardEvent('keydown', {key: 'Escape', cancelable: true}));
    assert.equal(s.window.location.hash, '');
    assert.equal(s.window.location.search, '?category=ART');
    assert.equal(s.doc.activeElement, s.open);
    assert.equal(s.status.hidden, true);

    s.window.kidsMapOpenCatalogMap = () => assert.fail('canceled open must stay closed');
    script.dispatchEvent(new s.window.Event('load'));
    assert.equal(s.panel.hidden, true);
  } finally {
    s.window.close();
  }
});

test('leaving a direct map link while loading leaves the results list selected', () => {
  const s = setup('#catalog-map-panel');
  try {
    const script = s.script();
    s.window.location.hash = '#results';
    s.window.dispatchEvent(new s.window.Event('hashchange'));
    assert.equal(s.status.hidden, true);
    s.window.kidsMapOpenCatalogMap = () => assert.fail('navigation has already changed the target');
    script.dispatchEvent(new s.window.Event('load'));
    assert.equal(s.panel.hidden, true);
  } finally {
    s.window.close();
  }
});

test('a failed bundle leaves the list available and the latest map button can retry', () => {
  const s = setup();
  try {
    s.open.click();
    const first = s.script();
    first.dispatchEvent(new s.window.Event('error'));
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
    assert.equal(s.panel.hidden, false);
    assert.equal(replacement.getAttribute('aria-busy'), null);
  } finally {
    s.window.close();
  }
});
