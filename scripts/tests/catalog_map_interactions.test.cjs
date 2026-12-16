const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const {JSDOM} = require(process.env.KIDSMAP_JSDOM || 'jsdom');
const source = fs.readFileSync('static/js/catalog_map.js', 'utf8');

function loadCatalogInternals(window) {
  window.eval(source.replace(/\}\)\(\);\s*$/,
    '  window.catalogTest = {resetCatalogPaging, rebindActiveCard, openActiveCard, closeActiveCard};\n})();'));
  return window.catalogTest;
}

test('the catalog starts its SDK on map open and retries a partial failure without losing the results', async () => {
  const sdkUrl = 'https://maps.googleapis.com/maps/api/js?callback=kidsMapInitCatalogResultsMap';
  const dom = new JSDOM(`
    <button data-catalog-map-open></button>
    <section id="map-panel" data-catalog-map-panel data-map-provider="google"
      data-catalog-google-src="${sdkUrl}" data-error-message="Unavailable" data-retry-label="Retry" hidden>
      <div data-catalog-map></div><button data-catalog-map-close></button>
      <div data-map-pagination="catalog" data-map-endpoint="/api/catalog/map/" data-language="ru" data-count="1">
        <span data-map-status></span><button data-map-more></button>
      </div>
    </section>
  `, {url: 'https://example.test/catalog/', runScripts: 'outside-only'});
  const {window} = dom;
  const {document} = window;
  try {
    window.matchMedia = () => ({matches: false, addEventListener() {}});
    window.requestAnimationFrame = callback => callback();
    let finishPoints;
    window.fetch = () => new Promise(resolve => { finishPoints = resolve; });
    window.eval(fs.readFileSync('static/js/map_paging.js', 'utf8'));
    window.eval(source);
    const scripts = () => document.querySelectorAll('script[data-catalog-google-sdk]');
    const open = document.querySelector('[data-catalog-map-open]');
    const close = document.querySelector('[data-catalog-map-close]');
    assert.equal(scripts().length, 0);
    window.kidsMapOpenCatalogMap();
    assert.equal(scripts().length, 1);
    const first = scripts()[0];
    assert.equal(first.src, sdkUrl);
    assert.equal(first.referrerPolicy, 'strict-origin');
    close.click();
    open.click();
    assert.equal(scripts()[0], first);

    window.google = {maps: {}};
    first.dispatchEvent(new window.Event('error'));
    document.querySelector('[data-map-sdk-retry]').click();
    assert.equal(scripts().length, 1);
    assert.notEqual(scripts()[0], first);
    assert.equal(document.querySelector('.catalog-map-loading') !== null, true);

    finishPoints({ok: true, json: async () => ({count: 1, points: [{id: 1, lat: 40, lng: 49}]})});
    await new Promise(resolve => setImmediate(resolve));
    window.google.maps.Map = class {};
    window.google.maps.ControlPosition = {RIGHT_TOP: 1};
    window.kidsMapInitCatalogResultsMap();
    assert.ok(document.querySelector('script[src*="markerclusterer"]'));
    assert.equal(document.querySelector('[data-map-sdk-retry]'), null);
  } finally {
    window.close();
  }
});

test('opening the catalog while the Google SDK is loading waits for the map API before clustering', async () => {
  const dom = new JSDOM(`
    <button data-catalog-map-open></button>
    <section id="map-panel" data-catalog-map-panel data-map-provider="google" hidden>
      <div data-catalog-map></div><button data-catalog-map-close></button>
      <div data-catalog-map-feedback hidden><p data-catalog-map-progress></p></div>
      <div data-map-pagination="catalog" data-map-endpoint="/api/catalog/map/" data-language="ru" data-count="1">
        <span data-map-status></span><button data-map-more></button>
      </div>
    </section>

  `, {url: 'https://example.test/catalog/', runScripts: 'outside-only'});
  const {window} = dom;
  const {document} = window;
  try {
    window.matchMedia = () => ({matches: false, addEventListener() {}});
    window.requestAnimationFrame = callback => callback();
    window.google = {maps: {}};
    const urls = [];
    window.fetch = async url => {
      urls.push(url);
      return {ok: urls.length > 1, json: async () => ({count: 1, points: [{id: 1, lat: 40, lng: 49}]})};
    };
    window.eval(fs.readFileSync('static/js/map_paging.js', 'utf8'));
    window.eval(source);
    assert.equal(urls.length, 0);
    window.kidsMapOpenCatalogMap();
    await new Promise(resolve => setImmediate(resolve));
    const retry = document.querySelector('[data-map-more]');
    assert.equal(retry.hidden, false);
    assert.equal(retry.textContent, 'Retry');
    retry.click();
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(urls.length, 2);
    assert.equal(new URL(urls[1], window.location.href).searchParams.get('lang'), 'ru');
    const clusterScript = () => document.querySelector('script[src*="markerclusterer"]');
    assert.equal(document.querySelector('[data-catalog-map-feedback]').hidden, false);
    assert.equal(document.querySelector('[data-catalog-map]').getAttribute('aria-busy'), 'true');
    assert.equal(clusterScript(), null, 'starting the cluster library early can disable clustering');
    window.google.maps.Map = class {};
    window.google.maps.ControlPosition = {RIGHT_TOP: 1};
    window.kidsMapInitCatalogResultsMap();
    assert.ok(clusterScript());
  } finally {
    window.close();
  }
});

test('a delayed catalog viewport response preserves the current selection and camera', () => {
  const dom = new JSDOM('<section><div data-map-pagination="catalog"></div></section><script id="catalog-map-page">{}</script>', {runScripts: 'outside-only'});
  const {window} = dom;
  try {
    const {resetCatalogPaging} = loadCatalogInternals(window);
    const selected = {id: 1};
    let apply, synced = false, cancels = 0;
    window.KidsMapPaging = {create(options) { apply = options.onChange; return {}; }};
    const state = {
      panel: window.document.querySelector('section'), places: [selected], activePlace: selected,
      googleMap: {}, initialized: true, motion: {cancel() { cancels++; }, select() {}},
      syncGooglePlaces() { synced = true; },
    };
    resetCatalogPaging(state);
    apply([selected], {bounds: {north: 41, south: 40, west: 49, east: 50}});
    assert.equal(state.activePlace, selected);
    assert.equal(cancels, 0);
    assert.equal(synced, true);
    apply([], {bounds: null});
    assert.equal(state.activePlace, null, 'a new filter result still dismisses the old selection');
  } finally {
    window.close();
  }
});

async function checkCatalogCamera(clusterEvent) {
  const dom = new JSDOM(`
    <button data-catalog-map-open></button>
    <section id="map-panel" data-catalog-map-panel data-map-provider="google" hidden>
      <div data-catalog-map></div><button data-catalog-map-close></button>
      <div data-map-pagination="catalog" data-language="ru" data-count="1"></div>
    </section>
  `, {url: 'https://example.test/catalog/', runScripts: 'outside-only'});
  const {window} = dom;
  const {document} = window;
  try {
    const moves = [];
    const place = {id: 1, lat: 40.41, lng: 49.87, url: '/museum/'};
    const map = {
      addListener: () => ({remove() {}}),
      setCenter: center => moves.push({center}),
      setZoom: zoom => moves.push({zoom}),
      fitBounds: bounds => moves.push({...bounds}),
      getBounds: () => ({contains: () => false}),
    };
    window.matchMedia = () => ({matches: false, addEventListener() {}});
    window.requestAnimationFrame = callback => callback();
    window.google = {maps: {
      Map: function () { return map; }, ControlPosition: {RIGHT_TOP: 1},
      Size: class {}, Point: class {}, OverlayView: class {setMap() {}},
      event: {trigger() {}},
    }};
    if (!clusterEvent) window.markerClusterer = {dummy: true};
    window.KidsMapGoogleMotion = {
      create: () => ({cancel() {}, select() {}}),
      chooser: () => ({close() {}}),
    };
    window.kidsMapCreateGoogleMarker = () => {
      let owner;
      return {addListener() {}, getPosition: () => place, getMap: () => owner, setMap(next) { owner = next; }};
    };
    let apply;
    window.KidsMapPaging = {create(options) {
      apply = options.onChange;
      return {replace: async () => apply([place], {})};
    }};
    window.eval(fs.readFileSync('static/js/public_map_camera.js', 'utf8'));
    window.eval(source);
    window.kidsMapOpenCatalogMap();
    await new Promise(resolve => setImmediate(resolve));
    if (clusterEvent) {
      const script = document.querySelector('script[src*="markerclusterer"]');
      assert.ok(script);
      script.dispatchEvent(new window.Event(clusterEvent));
      // Stop a broken loader from starving the test runner by reusing a settled promise.
      script.remove();
      await new Promise(resolve => setImmediate(resolve));
      assert.equal(document.querySelector('script[src*="markerclusterer"]'), null, 'Do not load the same script again');
    }
    assert.deepEqual(moves, [{south: 38.39, west: 44.75, north: 41.92, east: 50.85}]);

    map.setCenter({lat: 39.21, lng: 45.41});
    map.setZoom(12);
    document.querySelector('[data-catalog-map-close]').click();
    document.querySelector('[data-catalog-map-open]').click();
    apply([place, {...place, id: 2, url: '/park/'}], {append: true});
    assert.deepEqual(moves.slice(1), [{center: {lat: 39.21, lng: 45.41}}, {zoom: 12}]);
  } finally {
    window.close();
  }
}

test('the first catalog map frames Azerbaijan even for one result and keeps the visitor camera', () =>
  checkCatalogCamera());

test('the catalog still opens if the cluster script loads without registering the library', () =>
  checkCatalogCamera('load'));

test('the catalog still opens if the cluster script fails to load', () =>
  checkCatalogCamera('error'));

test('a refreshed pin keeps its selected member and dismisses a member missing from the results', () => {
  const dom = new JSDOM('<div id="card"></div>', {runScripts: 'outside-only'});
  const {window} = dom;
  try {
    window.matchMedia = () => ({matches: false});
    const {rebindActiveCard} = loadCatalogInternals(window);
    const place = {url: '/place/one/', name: 'Museum'};
    const oldPin = {__kidsMapPlace: {members: [place]}};
    const updated = {...place, name: 'Updated Museum'};
    const newPin = {__kidsMapPlace: {members: [updated]}};
    const card = window.document.getElementById('card');
    let selected;
    const state = {activePlace: place, activeMarker: oldPin, desktopCardEl: card,
      motion: {select(marker) { selected = marker; }}};
    rebindActiveCard(state, newPin);
    assert.equal(state.activePlace, updated);
    assert.equal(selected, newPin);
    assert.match(card.textContent, /Updated Museum/);
    rebindActiveCard(state, {__kidsMapPlace: {members: [{url: '/place/two/'}]}});
    assert.equal(state.activePlace, null);
    assert.equal(selected, null);
    assert.equal(card.hidden, true);
  } finally {
    window.close();
  }
});

test('loading the catalog bundle leaves controls and a direct map link idle before handoff', () => {
  const dom = new JSDOM(`
    <button data-catalog-map-open></button>
    <section id="map-panel" data-catalog-map-panel data-map-provider="fallback"
      data-fallback-message="Provider unavailable" hidden>
      <div data-catalog-map></div><button data-catalog-map-close></button>
    </section>
  `, {url: 'https://example.test/catalog/#map-panel', runScripts: 'outside-only'});
  const {window} = dom;
  const {document} = window;
  try {
    window.matchMedia = () => ({matches: false, addEventListener() {}});
    window.requestAnimationFrame = callback => callback();
    window.eval(source);
    const panel = document.querySelector('[data-catalog-map-panel]');
    window.kidsMapRefreshCatalogResultsMap();
    document.querySelector('[data-catalog-map-open]').click();
    assert.equal(panel.hidden, true);

    window.kidsMapOpenCatalogMap();
    assert.equal(panel.hidden, false);
    assert.match(document.querySelector('[data-catalog-map]').textContent, /Provider unavailable/);
    document.querySelector('[data-catalog-map-close]').click();
    assert.equal(panel.hidden, true);
    document.querySelector('[data-catalog-map-open]').click();
    assert.equal(panel.hidden, false);
  } finally {
    window.close();
  }
});

test('the shared marker chooser waits for catalog styles and ignores a closed panel', async () => {
  const copy = {
    language: 'ru',
    chooser: {location: 'Fixture location', close: 'Close the fixture list'},
    counts: {
      places: {one: '{count} spot', few: '{count} spots', many: '{count} total spots'},
      chooser: {one: '{count} row', few: '{count} rows from the server', many: '{count} rows'},
    },
  };
  const dom = new JSDOM('<div id="map"><button id="marker">Marker</button></div>' +
    '<script type="application/json" id="km-public-map-copy">' + JSON.stringify(copy) + '</script>',
    {url: 'https://example.test/catalog/', runScripts: 'outside-only'});
  const {window} = dom;
  const {document} = window;
  try {
    window.matchMedia = () => ({matches: false, addEventListener() {}});
    window.eval(fs.readFileSync('static/js/public_map_copy.js', 'utf8'));
    window.eval(fs.readFileSync('static/js/google_maps_motion.js', 'utf8'));
    const map = document.getElementById('map');
    const markerButton = document.getElementById('marker');
    const marker = {
      getElement: () => markerButton,
      __kidsMapPlace: {members: [{id: 1, name: 'First'}, {id: 2, name: 'Second'}]},
    };
    const requests = [];
    const selected = [];
    const chooser = window.KidsMapGoogleMotion.chooser(map, place => selected.push(place.id),
      () => new Promise(resolve => requests.push(resolve)));
    const flush = () => new Promise(resolve => setImmediate(resolve));

    markerButton.focus();
    chooser.show([marker], marker);
    assert.equal(map.querySelector('.kidsmap-map-chooser').hidden, true);
    assert.equal(map.querySelector('.kidsmap-map-chooser').getAttribute('aria-label'), 'Fixture location: 2 rows from the server');
    assert.equal(map.querySelector('.kidsmap-map-chooser__close-btn').getAttribute('aria-label'), 'Close the fixture list');
    assert.equal(window.KidsMapGoogleMotion.clusterTitle(21), '21 spot');
    assert.equal(window.KidsMapGoogleMotion.clusterTitle(12), '12 total spots');
    assert.equal(document.activeElement, markerButton);
    chooser.close(true);
    requests[0](true);
    await flush();
    assert.equal(map.querySelector('.kidsmap-map-chooser'), null);
    assert.equal(document.activeElement, markerButton);

    chooser.show([marker], marker);
    requests[1](false);
    await flush();
    const fallback = map.querySelector('.kidsmap-map-chooser--fallback');
    assert.equal(fallback.hidden, false);
    assert.equal(document.activeElement, fallback.querySelector('li button'));
    fallback.querySelectorAll('li button')[1].click();
    assert.deepEqual(selected, [2]);

    markerButton.focus();
    chooser.show([marker], marker);
    requests[2](true);
    await flush();
    const ready = map.querySelector('.kidsmap-map-chooser');
    assert.equal(ready.hidden, false);
    assert.equal(ready.classList.contains('kidsmap-map-chooser--fallback'), false);
    assert.equal(document.activeElement, ready.querySelector('li button'));
  } finally {
    window.close();
  }
});

test('a map card waits for its styles and a closed selection does not reopen', async () => {
  const dom = new JSDOM(`
    <template data-catalog-map-card-styles></template>
    <template data-catalog-map-phone-styles></template>
    <section><div id="map"></div></section>
  `, {runScripts:'outside-only'});
  const {window} = dom;
  try {
    window.matchMedia = () => ({matches: false});
    const {openActiveCard, closeActiveCard} = loadCatalogInternals(window);
    const mapEl = window.document.querySelector('#map');
    const state = {mapEl, panel: mapEl.parentElement};
    const loads = [];
    let finishCard;
    const cardReady = new Promise(resolve => { finishCard = resolve; });
    window.KidsMapLoadDeferredStyle = anchor => {
      loads.push(anchor.attributes[0].name);
      return cardReady;
    };
    const place = {id: 1, url: '/place/one/', name: 'Museum'};
    const marker = {};
    openActiveCard(state, place, marker);
    assert.deepEqual(loads, ['data-catalog-map-card-styles']);
    assert.equal(state.activePlace, undefined);
    closeActiveCard(state);
    finishCard(true);
    await cardReady;
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(state.activePlace, null);
    assert.equal(mapEl.textContent, '');
  } finally {
    window.close();
  }
});

test('opening a map card with a phone only loads the card stylesheet', async () => {
  const dom = new JSDOM(`
    <template data-catalog-map-card-styles></template>
    <template data-catalog-map-phone-styles></template>
    <section><div id="map"></div></section>
  `, {runScripts:'outside-only'});
  const {window} = dom;
  try {
    window.matchMedia = () => ({matches: false});
    window.kidsMapPhoneButton = () => '<button>Phone</button>';
    const {openActiveCard} = loadCatalogInternals(window);
    const mapEl = window.document.querySelector('#map');
    const state = {mapEl, panel: mapEl.parentElement};
    const loads = [];
    window.KidsMapLoadDeferredStyle = anchor => {
      loads.push(anchor.attributes[0].name);
      return Promise.resolve(false);
    };
    const first = {id: 1, url: '/place/one/', name: 'Museum'};
    const next = {id: 2, url: '/place/two/', name: 'Gallery', has_phone: true};
    openActiveCard(state, first, {});
    openActiveCard(state, next, {});
    await new Promise(resolve => setImmediate(resolve));
    assert.deepEqual(loads, [
      'data-catalog-map-card-styles', 'data-catalog-map-card-styles',
    ]);
    assert.equal(state.activePlace, next);
    assert.match(mapEl.textContent, /Gallery/);
    assert.match(mapEl.textContent, /Phone/);
  } finally {
    window.close();
  }
});
