const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const { JSDOM } = require('jsdom');

const code = readFileSync(path.join(__dirname, '../../static/js/organization_public.js'), 'utf8');
const googleSrc = 'https://maps.googleapis.com/maps/api/js?key=synthetic&callback=kidsMapInitOrganizationMap';
const points = [
  { id: 1, lat: 40.4, lng: 49.8, name: 'First <branch>', address: 'Sample 1', url: '/place/first/' },
  { id: 2, lat: 40.5, lng: 49.9, name: 'Second branch', address: 'Sample 2', url: '/place/second/' },
];

function fixture(t, src = googleSrc) {
  const dom = new JSDOM(`
    <div data-orgv-viewswitch><button data-orgv-view="split">Map</button><button data-orgv-view="list">List</button></div>
    <p data-orgv-map-fallback role="status" tabindex="-1" data-message="Map unavailable. Find addresses below." hidden></p>
    <script id="orgv-map-points" type="application/json">${JSON.stringify(points)}</script>
    <div data-orgv-branches data-view="split">
      <div data-orgv-map data-google-src="${src}"><div data-orgv-map-canvas></div></div>
      <ul id="public-branches-list">
        <li class="public-branch-item" data-branch-id="1">First branch · Sample 1</li>
        <li class="public-branch-item" data-branch-id="2">Second branch · Sample 2</li>
      </ul>
    </div>`, { runScripts: 'outside-only', pretendToBeVisual: true, url: 'https://example.test/' });
  dom.window.HTMLElement.prototype.scrollIntoView = () => {};
  t.after(() => dom.window.close());
  return dom.window;
}

function assertVisibleList(doc) {
  assert.equal(doc.querySelector('[data-orgv-branches]').dataset.view, 'list');
  assert.equal(doc.querySelector('[data-orgv-viewswitch]').hidden, true);
  const message = doc.querySelector('[data-orgv-map-fallback]');
  assert.equal(message.hidden, false);
  assert.equal(message.textContent, 'Map unavailable. Find addresses below.');
  const first = doc.querySelector('[data-branch-id="1"]');
  assert.equal(first.hidden, false);
  assert.match(first.textContent, /Sample 1/);
}

function fakeGoogle(win) {
  const mapEvents = {};
  const markers = [];
  let popup;
  let afterFit;
  win.google = { maps: {
    Map: class {
      addListener(name, callback) {
        mapEvents[name] = callback;
        return { remove() { delete mapEvents[name]; } };
      }
      setCenter(center) { afterFit = center; }
      setZoom() {}
      fitBounds(bounds) { afterFit = bounds.points; }
    },
    InfoWindow: class {
      addListener(_event, callback) { this.onClose = callback; }
      setContent(content) { this.content = content; }
      open(options) { popup = { ...options, content: this.content }; }
      close() { popup = null; this.onClose?.(); }
    },
    LatLngBounds: class {
      points = [];
      extend(position) { this.points.push(position); }
    },
    Size: class {},
    Point: class {},
  } };
  win.kidsMapCreateGoogleMarker = options => {
    const handlers = {};
    const marker = {
      options,
      map: options.map,
      addListener(event, handler) { handlers[event] = handler; },
      setMap(map) { this.map = map; },
      getMap() { return this.map; },
      dispatch(event) { handlers[event]?.(); },
    };
    markers.push(marker);
    return marker;
  };
  return { mapEvents, markers, popup: () => popup, afterFit: () => afterFit };
}

test('loads Google only and preserves numbered pins and branch links', t => {
  const win = fixture(t);
  win.eval(code);
  const scripts = [...win.document.head.querySelectorAll('script[src]')];
  assert.deepEqual(scripts.map(script => script.src), [googleSrc]);
  assert.equal(win.document.head.querySelector('link'), null);

  const google = fakeGoogle(win);
  win.kidsMapInitOrganizationMap();
  const box = win.document.querySelector('[data-orgv-map]');
  assert.equal(box.classList.contains('is-ready'), false);
  google.mapEvents.tilesloaded();
  assert.equal(box.classList.contains('is-ready'), true);
  assert.deepEqual(google.markers.map(marker => marker.options.visual.textContent), ['1', '2']);
  google.markers[0].options.visual.dispatchEvent(new win.Event('mouseenter'));
  assert.equal(win.document.querySelector('[data-branch-id="1"]').classList.contains('is-hot'), true);
  const card = win.document.querySelector('[data-branch-id="1"]');
  card.scrollIntoView = () => assert.fail('Opening a pin should keep the map in view');
  google.markers[0].dispatch('click');
  google.markers[0].options.visual.dispatchEvent(new win.Event('mouseleave'));
  assert.equal(card.classList.contains('is-hot'), true);
  const link = google.popup().content;
  assert.equal(link.getAttribute('href'), '/place/first/');
  assert.equal(link.querySelector('strong').textContent, 'First <branch>');
  assert.equal(link.querySelector('strong').children.length, 0);
});

test('preserves numbered pins and refits to the branches matching the filters', async t => {
  const win = fixture(t);
  const google = fakeGoogle(win);
  win.eval(code);
  const first = win.document.querySelector('[data-branch-id="1"]');
  google.markers[0].dispatch('click');
  first.hidden = true;
  await new Promise(resolve => win.requestAnimationFrame(() => win.requestAnimationFrame(resolve)));
  assert.equal(google.markers[0].getMap(), null);
  assert.ok(google.markers[1].getMap());
  assert.equal(google.popup(), null);
  assert.equal(first.classList.contains('is-hot'), false);
  assert.equal(google.afterFit().lat, 40.5);
  assert.equal(google.afterFit().lng, 49.9);

  first.hidden = false;
  await new Promise(resolve => win.requestAnimationFrame(() => win.requestAnimationFrame(resolve)));
  assert.ok(google.markers[0].getMap());
  assert.equal(google.markers[0].options.visual.textContent, '1');
  assert.equal(google.afterFit().length, 2);
});

test('missing Google configuration leaves a usable list with addresses', t => {
  const win = fixture(t, '');
  win.eval(code);
  assertVisibleList(win.document);
  assert.equal(win.document.head.querySelector('script[src]'), null);
});

test('an unavailable SDK reveals addresses and keeps focus in the branch section', t => {
  const win = fixture(t);
  const doc = win.document;
  doc.querySelector('[data-orgv-view="split"]').focus();
  win.eval(code);
  doc.head.querySelector('script[src]').dispatchEvent(new win.Event('error'));
  assertVisibleList(doc);
  assert.equal(doc.activeElement, doc.querySelector('[data-orgv-map-fallback]'));
});

test('authentication failure reveals the list and detaches the map pins', t => {
  const win = fixture(t);
  const google = fakeGoogle(win);
  win.eval(code);
  google.mapEvents.tilesloaded();
  win.gm_authFailure();
  assertVisibleList(win.document);
  assert.ok(google.markers.every(marker => marker.getMap() === null));
});

test('a stalled map switches to the list with addresses', t => {
  const win = fixture(t);
  const scheduled = new Map();
  let nextTimer = 0;
  win.setTimeout = callback => { scheduled.set(++nextTimer, callback); return nextTimer; };
  win.clearTimeout = handle => scheduled.delete(handle);
  fakeGoogle(win);
  win.eval(code);
  for (const callback of [...scheduled.values()]) callback();
  assertVisibleList(win.document);
});
