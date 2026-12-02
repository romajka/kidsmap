const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const {JSDOM} = require(process.env.KIDSMAP_JSDOM || '../../.tmp/phone-dom/node_modules/jsdom');

const settle = () => new Promise(resolve => setImmediate(resolve));

async function setup() {
  const dom = new JSDOM(`<head><link rel="stylesheet" href="/header.css">
    <template data-header-popover-styles><link rel="stylesheet" href="/popovers.css"><script src="/language-motion.js"></script></template>
    <link rel="stylesheet" href="/foundation.css"></head>
    <header id="km-site-header">
      <div data-dropdown data-mlang>
        <button id="language" data-dropdown-trigger aria-expanded="false">Language</button>
        <div data-dropdown-menu><a href="/ru/" class="km-mlang__option">RU</a>
          <a href="/en/" class="km-mlang__option is-active">EN</a></div>
      </div>
      <div data-dropdown>
        <button id="about" data-dropdown-trigger aria-expanded="false">About</button>
        <div data-dropdown-menu><a href="/contacts/">Contacts</a></div>
      </div>
    </header><button id="outside">Outside</button>`,
    {runScripts: 'outside-only', pretendToBeVisual: true});
  const {window} = dom;
  window.eval(fs.readFileSync('static/js/header.js', 'utf8'));
  window.eval(fs.readFileSync('static/js/lazy_sections.js', 'utf8'));
  await settle();
  const {document} = window;
  return {
    window, document,
    language: document.getElementById('language'),
    about: document.getElementById('about'),
    outside: document.getElementById('outside'),
    style: () => document.head.querySelector('link[href="/popovers.css"]'),
  };
}

test('header popover styles load once on intent and preserve keyboard entry', async () => {
  const {window, document, language, style} = await setup();
  try {
    assert.equal(style(), null);
    assert.equal(document.querySelector('script[src="/language-motion.js"]'), null);
    language.focus();
    const pending = style();
    assert(pending);
    assert.equal(pending.previousElementSibling.matches('template[data-header-popover-styles]'), true);
    language.click();
    assert(document.querySelector('script[src="/language-motion.js"]'));
    assert.equal(style(), pending);
    assert.equal(language.getAttribute('aria-expanded'), 'false');
    assert.equal(language.getAttribute('aria-busy'), 'true');
    pending.dispatchEvent(new window.Event('load'));
    await settle();
    assert.equal(language.getAttribute('aria-expanded'), 'true');
    assert.equal(language.hasAttribute('aria-busy'), false);
    await new Promise(resolve => window.setTimeout(resolve, 80));
    assert.equal(document.activeElement.textContent, 'EN');
    document.activeElement.dispatchEvent(new window.KeyboardEvent('keydown', {key:'Escape', bubbles:true}));
    assert.equal(language.getAttribute('aria-expanded'), 'false');
    assert.equal(document.activeElement, language);
  } finally { window.close(); }
});

test('Escape, outside dismissal and a newer trigger invalidate pending popovers', async () => {
  const {window, language, about, outside, style} = await setup();
  try {
    language.click();
    language.dispatchEvent(new window.KeyboardEvent('keydown', {key:'Escape', bubbles:true}));
    assert.equal(language.hasAttribute('aria-busy'), false);
    about.click();
    outside.click();
    assert.equal(about.hasAttribute('aria-busy'), false);
    about.click();
    language.click();
    style().dispatchEvent(new window.Event('load'));
    await settle();
    assert.equal(language.getAttribute('aria-expanded'), 'true');
    assert.equal(about.getAttribute('aria-expanded'), 'false');
  } finally { window.close(); }
});

test('failed styles leave links usable and retry on the next open', async () => {
  const {window, about, style} = await setup();
  try {
    about.click();
    style().dispatchEvent(new window.Event('error'));
    await settle();
    const menu = about.nextElementSibling;
    assert.equal(about.getAttribute('aria-expanded'), 'true');
    assert.equal(about.hasAttribute('aria-busy'), false);
    assert(menu.hasAttribute('data-dropdown-fallback'));
    assert(menu.querySelector('a[href="/contacts/"]'));
    assert.equal(style(), null);
    about.click();
    about.click();
    style().dispatchEvent(new window.Event('load'));
    await settle();
    assert.equal(menu.hasAttribute('data-dropdown-fallback'), false);
  } finally { window.close(); }
});
