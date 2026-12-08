const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const test = require('node:test');
const { JSDOM } = require(process.env.KIDSMAP_JSDOM || 'jsdom');

function setup(t, extraFields = "", beforeBundle) {
  const dom = new JSDOM(`
    <template data-catalog-filter-sheet-styles><link rel="stylesheet" href="/sheet.css"></template>
    <template data-catalog-filter-menu-styles><link rel="stylesheet" href="/menus.css"></template>
    <button data-quick-filter-toggle data-quick-menu-target="district" aria-expanded="false">District</button>
    <div data-quick-menu="district" hidden><button data-quick-menu-close>Close districts</button></div>
    <button data-filters-open>Filters</button>
    <div data-filters-backdrop hidden></div>
    <form id="filters-form" data-filters-drawer>
      <button type="button" data-filters-close>Close</button>
      <input name="age_from">
      ${extraFields}
    </form>`, { url: 'https://kidsmap.test/ru/catalog/', runScripts: 'outside-only' });
  const { window } = dom;
  const { document } = window;
  const media = { matches: true, addEventListener(event, callback) { this.change = callback; } };
  window.matchMedia = () => media;
  window.requestAnimationFrame = callback => callback();
  window.eval(readFileSync('static/js/lazy_sections.js', 'utf8'));
  beforeBundle?.(window, document);
  window.eval(readFileSync('static/js/catalog_filters.js', 'utf8'));
  t.after(() => window.close());
  return {
    window, document, media, button: document.querySelector('[data-filters-open]'),
    close: document.querySelector('[data-filters-close]'), drawer: document.querySelector('form'),
    stylesheet: () => document.querySelector('link[href="/sheet.css"]'),
  };
}

const settle = () => new Promise(resolve => setImmediate(resolve));

test('slider bubbles use the labels supplied by the server for each age', async t => {
  const { window, document } = setup(t, `
    <div data-range data-kmr-age-labels='["zero years","one year","two years"]'>
      <div class="range-filter-track">
        <input type="range" data-range-from-range min="0" max="2" value="1">
        <input type="range" data-range-to-range min="0" max="2" value="2">
      </div>
    </div>`, window => {
    window.requestAnimationFrame = callback => {
      if (window.document) callback();
    };
    window.eval(readFileSync('static/js/km_controls.js', 'utf8'));
  });
  window.kidsMapEnhanceControls(document);
  const track = document.querySelector('.range-filter-track');
  await settle();
  assert.equal(track.querySelector('.kmr__thumb--from .kmr__bubble').textContent, 'one year');

  const lower = track.querySelector('[data-range-from-range]');
  lower.value = '0';
  lower.dispatchEvent(new window.Event('input', { bubbles: true }));
  assert.equal(track.querySelector('.kmr__thumb--from .kmr__bubble').textContent, 'zero years');
  await settle();
});

function tapBeforeFilters(window, document) {
  document.body.classList.add('page-place_list');
  Object.defineProperty(document, 'currentScript', {value: {dataset: {}}});
  window.eval(readFileSync('static/js/public_head.js', 'utf8'));
  document.querySelector('[data-filters-open]').click();
}

test('a mobile tap before the catalog bundle opens the filter sheet when it is ready', async t => {
  const {window, button, drawer, stylesheet} = setup(t, '', tapBeforeFilters);
  assert.equal(button.getAttribute('aria-busy'), 'true');
  const link = stylesheet();
  assert.ok(link);
  assert.equal(drawer.inert, true);
  link.dispatchEvent(new window.Event('load'));
  await settle();
  assert.equal(button.hasAttribute('aria-busy'), false);
  assert.equal(button.getAttribute('aria-expanded'), 'true');
  assert.equal(drawer.getAttribute('role'), 'dialog');
});

test('Escape dismisses a filter tap queued before the catalog bundle arrives', t => {
  const {button, drawer, stylesheet} = setup(t, '', (window, document) => {
    tapBeforeFilters(window, document);
    document.dispatchEvent(new window.KeyboardEvent('keydown', {key: 'Escape', cancelable: true}));
  });
  assert.equal(button.hasAttribute('aria-busy'), false);
  assert.equal(drawer.inert, true);
  assert.equal(stylesheet(), null);
});

for (const [pattern, expected] of [
  ['Qiymət: {price}-dən', 'Qiymət: 25 ₼-dən'],
  ['от {price}', 'от 25 ₼'],
  ['from {price}', 'from 25 ₼'],
]) {
  test(`the catalog announces the open price range using "${pattern}"`, t => {
    const { window, document } = setup(t, `
      <div data-range data-min="0" data-max="100" data-unit="₼"
        data-price-range data-open-price-caption="${pattern}">
        <span data-range-caption></span>
        <input type="hidden" data-range-from-input value="25">
        <input type="hidden" data-range-to-input value="100">
        <input type="range" data-range-from-range min="0" max="100">
        <input type="range" data-range-to-range min="0" max="100">
      </div>`);
    const caption = document.querySelector('[data-range-caption]');
    const upper = document.querySelector('[data-range-to-range]');
    assert.equal(caption.textContent, expected);
    assert.equal(upper.getAttribute('aria-valuetext'), expected);

    upper.value = '70';
    upper.dispatchEvent(new window.Event('input', { bubbles: true }));
    assert.equal(caption.textContent, '25–70 ₼');
    assert.equal(upper.getAttribute('aria-valuetext'), '70 ₼');
  });
}

test('mobile filters share one request and open after the sheet is styled', async t => {
  const { window, document, button, close, drawer, stylesheet } = setup(t);
  assert.equal(stylesheet(), null);
  button.focus();
  const link = stylesheet();
  assert.ok(link);
  button.click();
  assert.equal(stylesheet(), link);
  assert.equal(button.getAttribute('aria-busy'), 'true');
  assert.equal(drawer.inert, true);
  link.dispatchEvent(new window.Event('load'));
  await settle();
  assert.equal(button.hasAttribute('aria-busy'), false);
  assert.equal(button.getAttribute('aria-expanded'), 'true');
  assert.equal(drawer.getAttribute('role'), 'dialog');
  assert.equal(document.activeElement, close);
});

test('Escape cancels a pending open and a failed enhancement remains usable', async t => {
  const { window, document, button, close, drawer, stylesheet } = setup(t);
  button.focus();
  button.click();
  const first = stylesheet();
  document.dispatchEvent(new window.KeyboardEvent('keydown', { key: 'Escape', cancelable: true }));
  first.dispatchEvent(new window.Event('error'));
  await settle();
  assert.equal(button.hasAttribute('aria-busy'), false);
  assert.equal(drawer.inert, true);

  button.click();
  const retry = stylesheet();
  assert.ok(retry);
  assert.notEqual(retry, first);
  retry.dispatchEvent(new window.Event('error'));
  await settle();
  assert.equal(drawer.inert, false);
  close.click();
  assert.equal(document.activeElement, button);
  assert.ok(stylesheet());
});

test('changing to desktop while styles load leaves the sidebar usable', async t => {
  const { window, media, button, drawer, stylesheet } = setup(t);
  button.click();
  const link = stylesheet();
  media.matches = false;
  media.change();
  link.dispatchEvent(new window.Event('load'));
  await settle();
  assert.equal(button.hasAttribute('aria-busy'), false);
  assert.equal(drawer.inert, false);
  assert.equal(drawer.hasAttribute('role'), false);
});

test('menu styles load once on intent and a failed request leaves the quick menu usable', async t => {
  const { window, document } = setup(t);
  const trigger = document.querySelector('[data-quick-filter-toggle]');
  const menu = document.querySelector('[data-quick-menu]');
  const stylesheet = () => document.querySelector('link[href="/menus.css"]');

  assert.equal(stylesheet(), null);
  trigger.focus();
  const first = stylesheet();
  assert.ok(first);
  trigger.click();
  assert.equal(stylesheet(), first);
  assert.equal(menu.hidden, false);
  first.dispatchEvent(new window.Event('error'));
  await settle();
  assert.equal(menu.hidden, false);
  assert.equal(stylesheet(), null);

  menu.querySelector('button').click();
  assert.equal(menu.hidden, true);
  assert.equal(document.activeElement, trigger);
  trigger.click();
  const retry = stylesheet();
  assert.ok(retry);
  assert.notEqual(retry, first);
  retry.dispatchEvent(new window.Event('load'));
  await settle();
  assert.equal(trigger.getAttribute('aria-expanded'), 'true');
  assert.equal(document.querySelectorAll('link[href="/menus.css"]').length, 1);
});

const districtField = '<select class="filter-select" name="district">'
  + '<option value="baku">Baku</option><option value="absheron">Absheron</option></select>';

test('selecting a district preserves the native options and their translated labels', t => {
  const { window, drawer } = setup(t, `
    <select name="district">
      <option value="">All</option>
      <option value="baku" data-label-current="Bakı" data-label-en="Baku">Bakı (3)</option>
    </select>
    <button type="button" data-select-target="district" data-select-value="baku">Bakı</button>`);
  const select = drawer.elements.district;
  const original = select.options[1];
  const changes = [];
  select.addEventListener('change', () => changes.push(new window.FormData(drawer).get('district')));
  drawer.querySelector('[data-select-target="district"]').click();
  assert.deepEqual(changes, ['baku']);
  assert.equal(select.options[1].dataset.labelCurrent, 'Bakı');
  assert.equal(select.options[1].dataset.labelEn, 'Baku');
  assert.equal(select.options[1], original);
});

for (const [state, initial] of [['initial', true], ['inserted', false]]) {
  test(`a change to the ${state} desktop select submits once`, async t => {
    const { window, media, drawer } = setup(t, initial ? districtField : '');
    media.matches = false;
    if (!initial) drawer.insertAdjacentHTML('beforeend', districtField);
    const requests = [];
    drawer.requestSubmit = () => requests.push(new window.FormData(drawer).get('district'));

    const select = drawer.elements.district;
    select.value = 'absheron';
    select.dispatchEvent(new window.Event('change', { bubbles: true }));
    const immediateRequests = [...requests];
    await new Promise(resolve => setTimeout(resolve, 260));
    assert.deepEqual(requests, ['absheron']);
    assert.deepEqual(immediateRequests, ['absheron']);
  });
}
