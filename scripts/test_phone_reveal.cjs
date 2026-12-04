// Setup: npm install --prefix .tmp/phone-dom --no-save --package-lock=false jsdom
// Run: node --test scripts/test_phone_reveal.cjs
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const phoneRevealCopy = require('./tests/helpers/phone_reveal_copy.cjs');
const {JSDOM} = require('../.tmp/phone-dom/node_modules/jsdom');
const script = fs.readFileSync(path.join(__dirname, '../static/js/place_phone_reveal.js'), 'utf8');
const contacts = {phones: [{number: '+994501234567', href: 'tel:+994501234567', display: '+994 50 123 45 67'}], whatsapp: 'https://wa.me/994501234567'};
function setup(fetch) {
  const dom = new JSDOM(`<html lang="ru"><body>
    <div data-phone-config data-phone-endpoint="/api/places/0/phones/"><input name="csrfmiddlewaretoken" value="csrf-test"></div>
    <div data-phone-status role="status"></div>
    <button data-phone-reveal="7">Показать номер</button>
    <button data-phone-reveal="7" data-phone-whatsapp="1">WhatsApp</button>
    ${phoneRevealCopy}
    </body></html>`, {url: 'https://kidsmap.example/', runScripts: 'outside-only'});
  dom.window.fetch = fetch;
  dom.window.eval(script);
  return dom;
}
const settle = () => new Promise(resolve => setImmediate(resolve));
test('map contact styles load alongside the request and the split call control waits for them', async () => {
  let calls = 0;
  const dom = setup(async () => {
    calls++;
    return {ok: true, json: async () => contacts};
  });
  const document = dom.window.document;
  document.head.insertAdjacentHTML('beforeend', '<template data-catalog-map-phone-styles></template>');
  const button = document.querySelector('button');
  button.classList.add('catalog-map-card-action');
  let finishStyles;
  let styleCalls = 0;
  const pendingStyles = new Promise(resolve => { finishStyles = resolve; });
  dom.window.KidsMapLoadDeferredStyle = anchor => {
    assert.equal(anchor, document.querySelector('[data-catalog-map-phone-styles]'));
    styleCalls++;
    return pendingStyles;
  };
  assert.equal(styleCalls, 0);
  button.focus();
  button.click();
  await settle();
  assert.equal(styleCalls, 1);
  assert.equal(calls, 1);
  assert.equal(button.getAttribute('aria-busy'), 'true');
  assert.equal(document.querySelector('.km-phone-group'), null);
  finishStyles(true);
  await settle();
  const call = document.querySelector('.catalog-map-card-action .km-phone-call-btn');
  assert.equal(call.getAttribute('href'), 'tel:+994501234567');
  assert.equal(document.activeElement, call);
  assert.ok(document.querySelector('.catalog-map-card-action .km-phone-copy-btn'));
  dom.window.close();
});

test('a cached number can still load the map contact styles and survive a stylesheet error', async () => {
  let calls = 0;
  const dom = setup(async () => {
    calls++;
    return {ok: true, json: async () => contacts};
  });
  const document = dom.window.document;
  document.querySelector('button').click();
  await settle();
  document.head.insertAdjacentHTML('beforeend', '<template data-catalog-map-phone-styles></template>');
  document.body.insertAdjacentHTML('beforeend', '<button class="catalog-map-card-action" data-phone-reveal="7"></button>');
  let finishStyles;
  const pendingStyles = new Promise(resolve => { finishStyles = resolve; });
  dom.window.KidsMapLoadDeferredStyle = () => pendingStyles;
  const button = document.querySelector('button.catalog-map-card-action');
  button.focus();
  button.click();
  assert.equal(button.disabled, true);
  assert.equal(document.querySelector('.catalog-map-card-action .km-phone-call-btn'), null);
  finishStyles(false);
  await settle();
  const call = document.querySelector('.catalog-map-card-action .km-phone-call-btn');
  assert.equal(call.getAttribute('href'), 'tel:+994501234567');
  assert.equal(document.activeElement, call);
  assert.equal(calls, 1);
  dom.window.close();
});

test('a map card added during the request waits for its contact styles', async () => {
  let finishContacts;
  const response = new Promise(resolve => { finishContacts = resolve; });
  const dom = setup(() => response);
  const document = dom.window.document;
  document.head.insertAdjacentHTML('beforeend', '<template data-catalog-map-phone-styles></template>');
  let loadedStyles = false;
  dom.window.KidsMapLoadDeferredStyle = () => {
    loadedStyles = true;
    return Promise.resolve(true);
  };
  document.querySelector('button').click();
  assert.equal(loadedStyles, false);
  document.body.insertAdjacentHTML('beforeend', '<button class="catalog-map-card-action" data-phone-reveal="7"></button>');
  finishContacts({ok: true, json: async () => contacts});
  await settle();
  assert.equal(loadedStyles, true);
  assert.ok(document.querySelector('.catalog-map-card-action .km-phone-call-btn'));
  dom.window.close();
});

test('organization phone reveal restores keyboard focus after the disabled button loses it', async () => {
  const endpoint = '/api/organizations/888f2224-ef0b-4245-9845-00bfacb1990b/phones/';
  const dom = setup(async url => {
    assert.equal(url, endpoint);
    return {ok: true, json: async () => contacts};
  });
  const document = dom.window.document;
  const button = document.querySelector('button');
  button.dataset.phoneReveal = '888f2224-ef0b-4245-9845-00bfacb1990b';
  button.dataset.phoneRevealUrl = endpoint;
  button.focus();
  button.click();
  button.blur(); // Chromium drops focus when a native button becomes disabled.
  await settle();
  const link = document.querySelector('a[href="tel:+994501234567"]');
  assert.ok(link);
  assert.equal(document.activeElement, link);
  assert.equal(link.hasAttribute('data-track-place-id'), false);
  dom.window.close();
});

test('no prefetch; click loads contacts, preserves focus and creates mobile call/WhatsApp links', async () => {
  let calls = 0;
  const dom = setup(async (url, options) => {
    calls++; assert.equal(url, '/api/places/7/phones/');
    assert.equal(options.method, 'POST'); assert.equal(options.headers['X-CSRFToken'], 'csrf-test');
    return {ok: true, json: async () => contacts};
  });
  const document = dom.window.document;
  assert.equal(calls, 0); assert.equal(document.querySelector('a'), null);
  const button = document.querySelector('button'); button.focus(); button.click();
  assert.equal(button.disabled, true);
  assert.equal(button.getAttribute('aria-busy'), 'true');
  await settle();
  assert.equal(calls, 1);
  assert.equal(document.querySelector('a').getAttribute('href'), 'tel:+994501234567');
  assert.equal(document.activeElement, document.querySelector('a'));
  const group = document.querySelector('.km-phone-group--revealed');
  assert.equal(group.querySelector('a'), document.querySelector('a'));
  assert.equal(group.querySelector('.km-phone-number').textContent, '+994 50 123 45 67');
  assert.equal(group.querySelector('[data-copy]').dataset.copy, '+994501234567');
  assert.equal(document.querySelector('[data-phone-status]').textContent, '');
  assert.equal(document.querySelectorAll('a')[1].href, 'https://wa.me/994501234567');
  const popup = document.createElement('div'); popup.innerHTML = dom.window.kidsMapPhoneButton(7);
  document.body.append(popup); popup.querySelector('button').click(); await settle();
  assert.equal(calls, 1); assert.equal(popup.querySelector('.km-phone-number').textContent, '+994 50 123 45 67');
  dom.window.close();
});
test('compact catalog control uses a direct call link without generic number/copy layout', async () => {
  let calls = 0;
  const dom = setup(async () => { calls++; return {ok: true, json: async () => contacts}; });
  const document = dom.window.document;
  const popup = document.createElement('div');
  popup.innerHTML = dom.window.kidsMapPhoneButton(7, 'card-contact-toggle');
  document.body.append(popup);
  const button = popup.querySelector('button'); button.focus(); button.click(); await settle();
  const link = popup.querySelector('a');
  assert.equal(calls, 1);
  assert.equal(link.getAttribute('href'), 'tel:+994501234567');
  assert.equal(document.activeElement, link);
  assert.equal(link.classList.contains('km-phone-control--revealed'), true);
  assert.equal(link.querySelector('.km-phone-label').textContent, 'Позвонить');
  assert.match(link.getAttribute('aria-label'), /\+994 50 123 45 67/);
  assert.equal(popup.querySelector('.km-phone-group, [data-copy], .km-phone-number'), null);
  dom.window.close();
});
test('failed request keeps a retry button and announces error; retry works', async () => {
  let calls = 0;
  const dom = setup(async () => ++calls === 1 ? {ok: false, status: 429} : {ok: true, json: async () => contacts});
  const document = dom.window.document, button = document.querySelector('button');
  button.click(); await settle();
  assert.equal(button.disabled, false);
  assert.equal(document.querySelector('a'), null);
  const error = document.getElementById(button.getAttribute('aria-describedby'));
  assert.match(error.textContent, /минуту/);
  assert.equal(error.getAttribute('role'), 'status');
  assert.equal(document.querySelector('[data-phone-status]').textContent, '');
  button.click(); await settle();
  assert.equal(document.querySelector('a').getAttribute('href'), 'tel:+994501234567');
  assert.equal(document.querySelector('.km-phone-error'), null);
  dom.window.close();
});
test('simultaneous controls share one request', async () => {
  let resolve, calls = 0;
  const dom = setup(() => {calls++; return new Promise(done => {resolve = done;});});
  dom.window.document.querySelectorAll('button').forEach(button => button.click());
  assert.equal(calls, 1);
  resolve({ok: true, json: async () => contacts}); await settle();
  assert.equal(dom.window.document.querySelectorAll('a').length, 2);
  dom.window.close();
});

test('WhatsApp-only contact reveals safely without creating a call link', async () => {
  const dom = setup(async () => ({ok: true, json: async () => ({phones: [], whatsapp: 'https://wa.me/13104564918'})}));
  const document=dom.window.document;
  document.querySelector('[data-phone-whatsapp]').click(); await settle();
  assert.equal(document.querySelectorAll('a[href^="tel:"]').length,0);
  assert.equal(document.querySelector('a').getAttribute('href'),'https://wa.me/13104564918');
  assert.equal(document.querySelectorAll('[data-phone-reveal]').length,0);
  dom.window.close();
});
test('disabled WhatsApp never falls back to the first call number', async () => {
  const dom = setup(async () => ({ok: true, json: async () => ({phones: contacts.phones, whatsapp: ''})}));
  const document=dom.window.document;
  document.querySelector('button').click(); await settle();
  assert.equal(document.querySelector('a').getAttribute('href'),'tel:+994501234567');
  assert.equal(document.querySelectorAll('[data-phone-whatsapp],a[href^="https://wa.me/"]').length,0);
  dom.window.close();
});
const administrationPhone = {number: '+13104564918', href: 'tel:+13104564918', display: '+1 310-456-4918'};
function addAdministrationButton(document) {
  const section = document.createElement('section');
  section.innerHTML = '<p id="administration-contact">Контакт администрации</p><button class="detail-contacts__secondary-link" data-phone-reveal="7" data-phone-administration="1" aria-describedby="administration-contact">Показать номер</button>';
  document.body.append(section);
  return section;
}
test('an administration-only response reveals one labelled number and no place contact', async () => {
  const dom = setup(async () => ({ok: true, json: async () => ({phones: [], whatsapp: '', administration_phone: administrationPhone})}));
  const document = dom.window.document;
  const section = addAdministrationButton(document);
  const button = section.querySelector('button');
  button.focus(); button.click(); await settle();
  assert.equal(document.querySelectorAll('a').length, 1);
  const link = section.querySelector('a');
  assert.equal(link.getAttribute('href'), administrationPhone.href);
  assert.equal(link.getAttribute('aria-describedby'), 'administration-contact');
  assert.equal(document.activeElement, link);
  dom.window.close();
});
test('place and administration numbers remain distinct after the same reveal', async () => {
  const dom = setup(async () => ({ok: true, json: async () => ({...contacts, administration_phone: administrationPhone})}));
  const document = dom.window.document;
  const section = addAdministrationButton(document);
  document.querySelector('button').click(); await settle();
  assert.equal(document.querySelector('a').getAttribute('href'), contacts.phones[0].href);
  assert.equal(section.querySelector('a')?.getAttribute('href'), administrationPhone.href);
  dom.window.close();
});
test('a malformed administration phone cannot create callable links', async () => {
  const malformed = {...administrationPhone, href: contacts.phones[0].href};
  const dom = setup(async () => ({ok: true, json: async () => ({...contacts, administration_phone: malformed})}));
  const document = dom.window.document;
  const section = addAdministrationButton(document);
  section.querySelector('button').click(); await settle();
  assert.equal(document.querySelector('a'), null);
  assert.ok(section.querySelector('.km-phone-error'));
  dom.window.close();
});
test('unsafe response URL is rejected without actionable links', async () => {
  const dom = setup(async () => ({ok: true, json: async () => ({phones: contacts.phones, whatsapp: 'https://evil.example/13104564918'})}));
  const document=dom.window.document,button=document.querySelector('button');
  button.click(); await settle();
  assert.equal(document.querySelector('a'),null);
  assert.equal(button.disabled,false);
  assert.ok(document.querySelector('.km-phone-error'));
  dom.window.close();
});
test('international display and canonical copy are supplied by server without local remasking', async () => {
  const dom = setup(async () => ({ok: true, json: async () => ({phones: [{number:'+13104564918',href:'tel:+13104564918',display:'+1 310-456-4918'}],whatsapp:''})}));
  const document=dom.window.document;
  document.querySelector('button').click(); await settle();
  assert.equal(document.querySelector('.km-phone-number').textContent,'+1 310-456-4918');
  assert.equal(document.querySelector('[data-copy]').dataset.copy,'+13104564918');
  assert.equal(document.querySelector('a').getAttribute('href'),'tel:+13104564918');
  dom.window.close();
});
