const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const test = require('node:test');
const { JSDOM } = require(process.env.KIDSMAP_JSDOM || 'jsdom');

function setup(t, extraFields = "") {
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
  window.eval(readFileSync('static/js/catalog_filters.js', 'utf8'));
  t.after(() => window.close());
  return {
    window, document, media, button: document.querySelector('[data-filters-open]'),
    close: document.querySelector('[data-filters-close]'), drawer: document.querySelector('form'),
    stylesheet: () => document.querySelector('link[href="/sheet.css"]'),
  };
}

const settle = () => new Promise(resolve => setImmediate(resolve));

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
