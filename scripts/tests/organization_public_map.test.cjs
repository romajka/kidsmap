const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const { JSDOM } = require('jsdom');

const code = readFileSync(path.join(__dirname, '../../static/js/organization_public.js'), 'utf8');

function fixture() {
  return new JSDOM(`
    <div data-orgv-viewswitch><button data-orgv-view="split">Map</button><button data-orgv-view="list">List</button></div>
    <p data-orgv-map-fallback role="status" data-message="Map unavailable. Find addresses below." hidden></p>
    <script id="orgv-map-points" type="application/json">[{"id":1,"lat":40.4,"lng":49.8}]</script>
    <div data-orgv-branches data-view="split">
      <div data-orgv-map><div data-orgv-map-canvas></div></div>
      <ul id="public-branches-list"><li class="public-branch-item" data-branch-id="1">First branch</li></ul>
    </div>`, { runScripts: 'outside-only' });
}

function assertVisibleList(doc) {
  assert.equal(doc.querySelector('[data-orgv-branches]').dataset.view, 'list');
  assert.equal(doc.querySelector('[data-orgv-viewswitch]').hidden, true);
  const message = doc.querySelector('[data-orgv-map-fallback]');
  assert.equal(message.hidden, false);
  assert.equal(message.textContent, 'Map unavailable. Find addresses below.');
  assert.equal(doc.querySelector('[data-branch-id="1"]').hidden, false);
}

test('an unavailable map switches to the intact branch list and announces the failure', async () => {
  const dom = fixture();
  dom.window.eval(code);
  const doc = dom.window.document;
  for (const node of doc.head.querySelectorAll('link, script')) node.dispatchEvent(new dom.window.Event('error'));
  await new Promise(resolve => setImmediate(resolve));
  assertVisibleList(doc);
  dom.window.close();
});

test('a map whose initial tiles all fail switches to the branch list', async () => {
  const dom = fixture();
  const listeners = {};
  let mapIsAttached = true;
  let finishedLoadWhileAttached;
  let finishRemoval;
  const removed = new Promise(resolve => { finishRemoval = resolve; });
  const tiles = {
    on(event, callback) { listeners[event] = callback; return this; },
    once(event, callback) { listeners[event] = callback; return this; },
    addTo() {
      queueMicrotask(() => {
        listeners.load?.();
        finishedLoadWhileAttached = mapIsAttached; // Leaflet still reads the map after firing "load".
      });
      return this;
    },
  };
  dom.window.L = {
    map() {
      return {
        setView() {}, invalidateSize() {}, hasLayer() { return true; }, flyTo() {},
        remove() { mapIsAttached = false; finishRemoval(); },
      };
    },
    tileLayer() { return tiles; },
    divIcon() {},
    marker() { return {addTo() { return this; }, bindPopup() {}, on() {}, getLatLng() { return [40.4, 49.8]; }}; },
  };
  dom.window.eval(code);
  await removed;
  assert.equal(finishedLoadWhileAttached, true);
  assertVisibleList(dom.window.document);
  dom.window.close();
});

test('opening a branch popup keeps the map in view and highlights its card until closed', () => {
  const dom = fixture();
  try {
    const doc = dom.window.document;
    const card = doc.querySelector('[data-branch-id="1"]');
    const pin = doc.createElement('div');
    const events = {};
    let scrolls = 0;
    card.scrollIntoView = () => { scrolls++; };
    dom.window.L = {
      map: () => ({ setView() {}, invalidateSize() {}, hasLayer: () => true, flyTo() {} }),
      tileLayer: () => ({ once(event, callback) { if (event === 'tileload') this.loaded = callback; },
        addTo() { queueMicrotask(this.loaded); } }),
      divIcon() {},
      marker: () => ({
        addTo() { return this; }, bindPopup() {},
        on(event, handler) { events[event] = handler; },
        getElement() { return pin; }, getLatLng: () => [40.4, 49.8],
      }),
    };
    dom.window.eval(code);
    events.click?.();
    events.popupopen?.();
    events.mouseout();
    assert.equal(scrolls, 0);
    assert.equal(card.classList.contains('is-hot'), true);
    assert.equal(pin.classList.contains('is-hot'), true);
    events.popupclose();
    assert.equal(card.classList.contains('is-hot'), false);
    assert.equal(pin.classList.contains('is-hot'), false);
  } finally {
    dom.window.close();
  }
});
