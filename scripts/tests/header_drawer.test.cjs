const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const {JSDOM} = require(process.env.KIDSMAP_JSDOM || '../../.tmp/phone-dom/node_modules/jsdom');

async function setup() {
  const dom = new JSDOM('<head><link rel="stylesheet" href="/header.css">' +
    '<template data-mobile-drawer-styles><link rel="stylesheet" href="/drawer.css"></template>' +
    '<link rel="stylesheet" href="/foundation.css"></head>' +
    '<header id="km-site-header"><button id="km-burger-open" aria-expanded="false">Menu</button></header>' +
    '<div id="km-mobile-drawer" aria-hidden="true"><div id="km-drawer-backdrop"></div>' +
    '<aside role="dialog"><button id="km-burger-close">Close</button><a href="/catalog/">Catalog</a>' +
    '<template data-drawer-image><img alt="" src="/flags/az.webp"></template></aside></div>' +
    '<a id="outside" href="#">Outside</a>', {runScripts: 'outside-only', pretendToBeVisual: true});
  const {window} = dom;
  window.eval(fs.readFileSync('static/js/header.js', 'utf8'));
  window.eval(fs.readFileSync('static/js/lazy_sections.js', 'utf8'));
  await settle();
  const {document} = window;
  return {
    window, document, trigger: document.getElementById('km-burger-open'),
    drawer: document.getElementById('km-mobile-drawer'),
    style: () => document.head.querySelector('link[href="/drawer.css"]'),
  };
}

const settle = () => new Promise(resolve => setImmediate(resolve));

test('the drawer requests its flag images when the menu is opened', async () => {
  const {window, trigger, drawer, style} = await setup();
  try {
    assert.equal(drawer.querySelector('img'), null);
    trigger.focus();
    assert.equal(drawer.querySelector('img'), null);
    trigger.click();
    assert.equal(drawer.querySelector('img')?.getAttribute('src'), '/flags/az.webp');
    assert.equal(drawer.querySelector('template[data-drawer-image]'), null);
    assert.equal(drawer.getAttribute('aria-hidden'), 'true');
    style().dispatchEvent(new window.Event('load'));
    await settle();
    assert.equal(drawer.getAttribute('aria-hidden'), 'false');
  } finally { window.close(); }
});

test('menu styles load on intent once and keep the drawer closed until ready', async () => {
  const {window, document, trigger, drawer, style} = await setup();
  try {
    assert.equal(style(), null);
    trigger.focus();
    const pending = style();
    assert(pending);
    assert.equal(pending.previousElementSibling.matches('template[data-mobile-drawer-styles]'), true);
    trigger.click();
    assert.equal(style(), pending);
    assert.equal(trigger.getAttribute('aria-expanded'), 'false');
    assert.equal(trigger.getAttribute('aria-busy'), 'true');
    assert.equal(document.body.classList.contains('km-drawer-locked'), false);
    pending.dispatchEvent(new window.Event('load'));
    await settle();
    assert.equal(drawer.getAttribute('aria-hidden'), 'false');
    assert.equal(trigger.hasAttribute('aria-busy'), false);
    document.dispatchEvent(new window.KeyboardEvent('keydown', {key: 'Escape'}));
    assert.equal(drawer.getAttribute('aria-hidden'), 'true');
    assert.equal(document.activeElement, trigger);
  } finally { window.close(); }
});

test('dismissing a pending menu prevents a late stylesheet from opening it', async () => {
  const {window, document, trigger, drawer, style} = await setup();
  try {
    trigger.click();
    document.getElementById('outside').dispatchEvent(new window.Event('pointerdown', {bubbles: true}));
    style().dispatchEvent(new window.Event('load'));
    await settle();
    assert.equal(drawer.getAttribute('aria-hidden'), 'true');
    assert.equal(trigger.hasAttribute('aria-busy'), false);
    trigger.click();
    await settle();
    assert.equal(drawer.getAttribute('aria-hidden'), 'false');
  } finally { window.close(); }
});

test('a failed optional stylesheet still allows the menu to open and retry', async () => {
  const {window, document, trigger, drawer, style} = await setup();
  try {
    trigger.click();
    style().dispatchEvent(new window.Event('error'));
    await settle();
    assert.equal(style(), null);
    assert.equal(drawer.getAttribute('aria-hidden'), 'false');
    assert.equal(trigger.hasAttribute('aria-busy'), false);
    assert(drawer.querySelector('a[href="/catalog/"]'));
    document.getElementById('km-burger-close').click();
    trigger.click();
    assert(style());
  } finally { window.close(); }
});
