const assert = require('node:assert/strict');
const { checkPhoneGroupControls } = require('./accessibility.cjs');

function installGoogleMapsFixture() {
  class Events {
    constructor() { this.listeners = new Map(); }
    addListener(name, handler) {
      const listeners = this.listeners.get(name) ?? new Set();
      this.listeners.set(name, listeners);
      listeners.add(handler);
      return { remove: () => listeners.delete(handler) };
    }
    emit(name) {
      for (const handler of this.listeners.get(name) ?? []) handler();
    }
  }

  class LatLng {
    constructor(point) { this.point = point instanceof LatLng ? point.point : point; }
    lat() { return this.point.lat; }
    lng() { return this.point.lng; }
  }

  class FixtureMap extends Events {
    constructor(element, { center, zoom }) {
      super();
      this.element = element;
      this.center = new LatLng(center);
      this.zoom = zoom;
      setTimeout(() => this.emit('tilesloaded'), 30);
      element.addEventListener('wheel', () => {
        this.fitBounds({ south: 41, west: 46, north: 41.5, east: 47 });
        setTimeout(() => this.emit('idle'), 0);
      }, { once: true, passive: true });
    }
    getDiv() { return this.element; }
    getBounds() { return this.bounds; }
    getCenter() { return this.center; }
    getZoom() { return this.zoom; }
    getProjection() { return null; }
    setCenter(center) { this.center = new LatLng(center); }
    fitBounds({ south, west, north, east }) {
      this.bounds = {
        contains: () => true,
        getSouthWest: () => new LatLng({ lat: south, lng: west }),
        getNorthEast: () => new LatLng({ lat: north, lng: east }),
      };
    }
  }

  class Marker extends Events {
    constructor({ position }) {
      super();
      this.position = new LatLng(position);
    }
    getPosition() { return this.position; }
    getMap() { return this.map; }
    setMap(map) { this.map = map; this.emit('map_changed'); }
    getZIndex() { return this.zIndex; }
    setZIndex(zIndex) { this.zIndex = zIndex; this.emit('zindex_changed'); }
  }

  class OverlayView {
    getPanes() { return { overlayMouseTarget: this.map.getDiv() }; }
    getProjection() {
      const center = () => ({ x: 145, y: 170 });
      return { fromLatLngToDivPixel: center, fromLatLngToContainerPixel: center };
    }
    setMap(map) {
      if (this.map) this.onRemove();
      this.map = map;
      if (map) {
        this.onAdd();
        this.draw();
      }
    }
  }

  window.markerClusterer = { dummy: true };
  window.google = { maps: {
    Map: FixtureMap, MVCObject: Events, Marker, LatLng, OverlayView,
    Point: class { constructor(x, y) { Object.assign(this, { x, y }); } },
    Size: class { constructor(width, height) { Object.assign(this, { width, height }); } },
    ControlPosition: { RIGHT_TOP: 1 },
    event: { trigger: (target, name) => target.emit(name) },
  } };
}

function mockGoogleMaps(page, callback) {
  return page.route(
    url => url.origin === 'https://maps.googleapis.com' && url.pathname === '/maps/api/js' &&
      url.searchParams.get('callback') === callback,
    route => route.fulfill({
      contentType: 'application/javascript',
      body: `(${installGoogleMapsFixture})(); window[${JSON.stringify(callback)}]();`,
    }),
  );
}

async function recordCatalogMapStyles(page) {
  await page.clock.resume();
  await mockGoogleMaps(page, 'kidsMapInitCatalogResultsMap');
  const panel = page.locator('#catalog-map-panel');
  await page.locator('[data-catalog-map-open]').click();
  await panel.waitFor({ state: 'visible' });

  const marker = page.locator('#catalog-results-map:not([aria-busy]) .kidsmap-marker-button');
  const chooser = page.locator('.kidsmap-map-chooser');
  const chooserStyles = '**/static/css/components/google_map_chooser.css';
  const abortStyles = route => route.abort('blockedbyclient');
  await page.route(chooserStyles, abortStyles);
  await marker.press('Enter');
  const fallback = page.locator('.kidsmap-map-chooser--fallback');
  await fallback.waitFor({ state: 'visible' });
  assert.deepEqual(await fallback.evaluate(node => {
    const { position, overflowY } = getComputedStyle(node);
    return { position, overflowY };
  }), { position: 'absolute', overflowY: 'auto' }, 'The fallback chooser is a scrollable overlay');
  await page.keyboard.press('Escape');
  await chooser.waitFor({ state: 'detached' });
  assert(await marker.evaluate(node => node === document.activeElement), 'Escape returns focus to the pin');
  await page.unroute(chooserStyles, abortStyles);

  await marker.press('Enter');
  await chooser.waitFor({ state: 'visible' });
  assert.equal(await fallback.count(), 0, 'Retry loads the styled chooser');
  const places = chooser.locator('li button');
  assert.equal(await places.count(), 2, 'A shared venue lists both places');
  await places.first().click();
  await chooser.waitFor({ state: 'detached' });

  const card = page.locator('[data-map-mobile-sheet]:visible, [data-map-desktop-card]:visible');
  assert.deepEqual(await card.locator('.catalog-map-members').evaluate(list => ({
    list: getComputedStyle(list).overflowY,
    frame: getComputedStyle(list.closest('.catalog-map-venue')).overflowY,
  })), { list: 'auto', frame: 'hidden' }, 'Only the list of places scrolls inside the map card');
  const phone = card.locator('[data-phone-reveal]');
  assert.deepEqual(await phone.evaluate(node => {
    const { fontSize, fontWeight } = getComputedStyle(node);
    return { fontSize, fontWeight };
  }), { fontSize: '13px', fontWeight: '750' }, 'The map card keeps its phone button typography');
  await phone.press('Enter');
  const call = card.locator('.km-phone-call-btn');
  await call.waitFor({ state: 'visible' });
  assert.equal(await call.getAttribute('href'), 'tel:+994501234567');
  await checkPhoneGroupControls(card.locator('.km-phone-group'), { touch: page.viewportSize().width === 390 });
  await card.locator('[data-map-card-close]').click();
  await card.waitFor({ state: 'hidden' });

  await page.locator('[data-catalog-map-expand]').click();
  await page.locator('#catalog-map-fullscreen').waitFor({ state: 'visible' });
  await page.locator('[data-catalog-map-exit]').click();
  await page.locator('#catalog-map-fullscreen').waitFor({ state: 'hidden' });

  await panel.locator('#catalog-results-map').dispatchEvent('wheel');
  const empty = panel.locator('[data-map-empty-status]:visible');
  await empty.waitFor({ state: 'visible' });
  assert((await empty.innerText()).trim(), 'The empty viewport has a localized status');
  assert.equal(await empty.evaluate(node => getComputedStyle(node).position), 'absolute');

  await page.locator('[data-catalog-list-view]').click();
  await panel.waitFor({ state: 'hidden' });
}

module.exports = { mockGoogleMaps, recordCatalogMapStyles };
