const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');
const { JSDOM } = require('jsdom');

const code = readFileSync(path.join(__dirname, '../../static/js/organization_public.js'), 'utf8');
const flush = () => new Promise(resolve => setImmediate(resolve));

function tileFixture(fetch) {
  const start = code.indexOf('  function loadOrganizationMapTile(');
  const end = code.indexOf('  const start = async', start);
  assert.ok(start >= 0 && end > start, 'Organization tiles must validate the HTTP response');
  const created = [];
  const revoked = [];
  const context = vm.createContext({
    fetch, AbortController, setTimeout, clearTimeout,
    URL: {
      createObjectURL(blob) { created.push(blob); return 'blob:organization-tile'; },
      revokeObjectURL(url) { revoked.push(url); },
    },
  });
  vm.runInContext(code.slice(start, end), context);
  return { load: context.loadOrganizationMapTile, created, revoked };
}

test('organization tiles identify the site origin without sending credentials', async () => {
  let options;
  const blob = {};
  const fixture = tileFixture(async (_url, init) => {
    options = init;
    return { ok: true, blob: async () => blob };
  });
  const tile = {};
  const completed = [];
  const cancel = fixture.load(tile, 'https://tile.openstreetmap.org/11/1307/772.png', error => completed.push(error));
  await flush();
  assert.equal(options.referrerPolicy, 'strict-origin-when-cross-origin');
  assert.equal(options.credentials, 'omit');
  assert.equal(options.cache, undefined);
  assert.equal(tile.src, 'blob:organization-tile');
  assert.deepEqual(fixture.created, [blob]);
  tile.onload();
  assert.deepEqual(completed, [null]);
  assert.deepEqual(fixture.revoked, ['blob:organization-tile']);
  cancel();
});

test('a decodable HTTP 403 body is rejected before an organization tile is displayed', async () => {
  let readBody = false;
  const fixture = tileFixture(async () => ({ ok: false, status: 403, blob: async () => { readBody = true; } }));
  const tile = {};
  const errors = [];
  const cancel = fixture.load(tile, 'https://tile.openstreetmap.org/11/1307/772.png', error => errors.push(error));
  await flush();
  assert.equal(readBody, false);
  assert.equal(tile.src, undefined);
  assert.equal(fixture.created.length, 0);
  assert.equal(errors.length, 1);
  assert.match(errors[0].message, /403/);
  cancel();
});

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

test('an HTTP 403 tile switches the map to the branch list after Leaflet finishes loading', async () => {
  const dom = fixture();
  const listeners = {};
  let mapIsAttached = true;
  let finishedLoadWhileAttached;
  let failure;
  let finishRemoval;
  const removed = new Promise(resolve => { finishRemoval = resolve; });
  const tiles = {
    getTileUrl() { return 'https://tile.openstreetmap.org/11/1307/772.png'; },
    on(event, callback) { listeners[event] = callback; return this; },
    once(event, callback) { listeners[event] = callback; return this; },
    addTo() {
      this.createTile({}, error => {
        failure = error;
        listeners.load?.();
        finishedLoadWhileAttached = mapIsAttached; // Leaflet still reads the map after firing "load".
      });
      return this;
    },
  };
  dom.window.fetch = async () => ({ ok: false, status: 403 });
  dom.window.L = {
    map() {
      return {
        setView() {}, invalidateSize() {}, hasLayer() { return true; }, flyTo() {},
        remove() { mapIsAttached = false; finishRemoval(); },
      };
    },
    TileLayer: { extend: methods => function () { return Object.assign(tiles, methods); } },
    divIcon() {},
    marker() { return {addTo() { return this; }, bindPopup() {}, on() {}, getLatLng() { return [40.4, 49.8]; }}; },
  };
  dom.window.eval(code);
  await removed;
  assert.match(failure?.message, /403/);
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
      TileLayer: { extend: () => function () {
        return { on() {}, once(event, callback) { if (event === 'tileload') this.loaded = callback; },
          addTo() { queueMicrotask(this.loaded); } };
      } },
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
