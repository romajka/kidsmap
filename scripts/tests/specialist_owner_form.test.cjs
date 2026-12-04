const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {JSDOM} = require(process.env.KIDSMAP_JSDOM || 'jsdom');
const source = fs.readFileSync(path.join(__dirname, '../../static/js/specialists.js'), 'utf8');
const accessibility = fs.readFileSync(path.join(__dirname, '../../static/js/specialist_workspace.js'), 'utf8');
async function setup({locale = 'ru', formats = ['online'], phone = '+994501234567', row = '', errorLocale = '', desktop = false} = {}) {
  const rules = {location_required_formats: ['office'], visit_required_format: 'visit', location_required_fields: ['region'], location_identity_fields: ['place', 'address'], phone_pattern: '^\\+?[0-9()\\-\\s]{7,25}$', phone_min_digits: 7, phone_max_digits: 15};
  const dom = new JSDOM(`<html lang="${locale}"><body><script id="specialist-readiness-rules" type="application/json">${JSON.stringify(rules)}</script>
    <form class="km-specialist-owner-form km-unified-form">
      <details class="km-section-navigation" open><summary>Sections</summary><a href="#km-sec-basic" data-toc-target="km-sec-basic">Personal</a></details><section id="km-sec-basic" class="km-unified-section"></section>
      <input id="id_name" value="Test specialist"><label class="owner-specialist-chip"><input name="specializations" type="checkbox" checked><span class="chip-title">Speech therapist</span></label>
      <div data-portrait data-saved-photo="true"><input id="id_photo" name="photo" type="file"><input type="checkbox" name="photo-clear"></div>
      <label class="owner-specialist-chip"><input id="id_language_ru" name="language_ru" type="checkbox" checked><span class="chip-title">Russian</span></label>
      <div data-owner-selected-specs data-own-label="Custom specialty"><span data-selected-count></span><div data-selected-chips></div><button type="button" data-clear-specs>Clear specializations</button></div>
      ${['online','office','visit'].map(code => `<input type="checkbox" name="session_formats" value="${code}" ${formats.includes(code) ? 'checked' : ''}>`).join('')}
      <fieldset data-owner-location-block>
        <input type="hidden" name="locations-TOTAL_FORMS" value="1"><input type="hidden" name="locations-INITIAL_FORMS" value="0">
        <input type="number" name="locations-0-price_per_session" min="0">
      </fieldset>
      <fieldset data-specialist-visit-area>
        <select name="visit_region"><option value="">Choose</option><option value="baku">Baku</option><option value="ganja">Ganja</option></select>
        <input type="checkbox" name="visit_citywide"><div data-visit-districts>
        <label><input type="checkbox" name="visit_districts" value="yasamal" data-region="baku">Yasamal</label></div>
      </fieldset>
      <input id="id_phone" value="${phone}" pattern="[+0-9 ()-]{7,25}"><input id="id_whatsapp">
      <select name="lesson_type"><option value=""></option><option value="individual" selected>Individual</option></select>
      <input name="lesson_price" type="number" min="0" step="0.01" value="25"><span data-sec-status="km-sec-pricing-contacts"></span>
      <div data-req-progress-fill></div><span data-req-badge></span><span data-req-invalid hidden>Correct the values</span>
      <div data-owner-spec-dropdown><button type="button" data-owner-spec-dropdown-trigger aria-expanded="false"><span data-owner-spec-placeholder data-empty-label="Choose an approved category">Choose an approved category</span><span data-selected-count-badge></span></button>
        <div data-owner-spec-dropdown-panel hidden><input data-spec-search></div></div>
      <div role="tablist">${['az','ru','en'].map(l=>`<button type="button" data-owner-lang-tab="${l}">${l}</button>`).join('')}</div>
      ${['az','ru','en'].map(l=>`<div data-owner-lang-panel="${l}"><textarea id="id_bio_${l}">${l==='ru'?'Biography':''}</textarea>${l===errorLocale?'<small class="auth-field-error">Invalid</small>':''}</div>`).join('')}
      ${row}
    </form></body></html>`, {runScripts:'outside-only', url:'http://localhost/ru/'});
  const w = dom.window;
  w.matchMedia = () => ({matches: desktop, addEventListener() {}});
  w.HTMLElement.prototype.scrollIntoView = function () {};
  Object.defineProperty(w.document, 'readyState', {value:'complete'});
  w.eval(fs.readFileSync(path.join(__dirname, '../../static/js/specialist_pricing.js'), 'utf8'));
  w.eval(fs.readFileSync(path.join(__dirname, '../../static/js/specialist_visit_area.js'), 'utf8'));
  w.eval(source); w.eval(accessibility);
  w.document.dispatchEvent(new w.Event('DOMContentLoaded'));
  await new Promise(resolve=>setTimeout(resolve, 65));
  return {dom, w, doc:w.document, form:w.document.querySelector('form')};
}
test('specialty picker restores the rendered hint and labels a custom selection', async () => {
  const { doc, form, w } = await setup({ row: '<div data-spec-suggest><input name="requested_specialization"></div>' });
  try {
    const placeholder = doc.querySelector('[data-owner-spec-placeholder]');
    assert.equal(placeholder.textContent, 'Speech therapist');
    form.querySelector('[data-clear-specs]').click();
    assert.equal(placeholder.textContent, 'Choose an approved category');
    const custom = form.elements.requested_specialization;
    custom.value = 'Robotics';
    custom.dispatchEvent(new w.Event('input', { bubbles: true }));
    assert.equal(placeholder.textContent, 'Robotics');
    assert.equal(form.querySelector('.selected-chip-pill--own .pill-name').textContent, 'Custom specialty: Robotics');
  } finally {
    w.close();
  }
});
const locationRow = (fields='') => `<article data-practice-row><input name="locations-0-is_active" type="checkbox" checked><input name="locations-0-DELETE" type="checkbox">${fields}</article>`;
test('a saved portrait counts toward readiness, clearing it requires a replacement', async () => {
  const t = await setup();
  const complete = () => t.doc.querySelector('[data-req-progress-fill]').classList.contains('is-complete');
  assert.equal(complete(), true);
  const clear = t.form.elements['photo-clear'];
  clear.checked = true;
  clear.dispatchEvent(new t.w.Event('change', {bubbles: true}));
  assert.equal(complete(), false);
  t.w.close();
});
test('opening a saved portrait and undoing removal both show the original image URL', () => {
  const dom = new JSDOM(`<div data-portrait><input type="file"><input type="checkbox" name="photo-clear">
    <img data-portrait-preview src="/private/portrait/"><span data-portrait-filename></span>
    <span class="sp-portrait__action"><span data-portrait-choose></span><span data-portrait-replace></span></span>
    </div>`, {runScripts: 'outside-only'});
  const {window} = dom;
  window.eval(fs.readFileSync(path.join(__dirname, '../../static/js/specialist_portrait.js'), 'utf8'));
  const preview = window.document.querySelector('img');
  const clear = window.document.querySelector('[name="photo-clear"]');
  assert.equal(preview.getAttribute('src'), '/private/portrait/');
  clear.click();
  assert.equal(preview.hidden, true);
  clear.click();
  assert.equal(preview.getAttribute('src'), '/private/portrait/');
  dom.window.close();
});
const tariffRow = `<div data-package-row><select name="package_period"><option value=""></option><option value="month">Month</option><option value="package">Package</option></select>
  <input name="package_amount" type="number" min="0" step="0.01"><input name="package_sessions" type="number" min="1" step="1">
  <output data-package-unit></output><button type="button" data-package-remove>Remove</button></div>`;
const tariffEditor = `<div data-pricing-packages data-unit-label="AZN per lesson"><div data-package-rows>${tariffRow}</div><template>${tariffRow}</template><button type="button" data-package-add>Add</button></div>`;
test('pricing and contacts become complete only with a lesson type, valid individual price and contact', async () => {
  const t = await setup();
  const complete = () => t.form.querySelector('[data-sec-status="km-sec-pricing-contacts"]').classList.contains('is-done');
  const change = (field, value) => { field.value = value; field.dispatchEvent(new t.w.Event('input', {bubbles:true})); };
  assert.equal(complete(), true);
  change(t.form.elements.lesson_type, ''); assert.equal(complete(), false);
  change(t.form.elements.lesson_type, 'individual');
  for (const value of ['', '-1', '3.141']) { change(t.form.elements.lesson_price, value); assert.equal(complete(), false); }
  change(t.form.elements.lesson_price, '0'); assert.equal(complete(), true);
  change(t.doc.getElementById('id_phone'), ''); assert.equal(complete(), false);
  t.w.close();
});
test('optional package rows calculate independent unit amounts, require complete rows and support removal', async () => {
  const t = await setup({locale:'en', row:tariffEditor});
  const rows = () => [...t.form.querySelectorAll('[data-package-row]')];
  const complete = () => t.form.querySelector('[data-req-progress-fill]').classList.contains('is-complete');
  const change = (name,value) => { const f=rows()[0].querySelector('[name='+name+']'); f.value=value; f.dispatchEvent(new t.w.Event('input',{bubbles:true})); };
  t.form.querySelector('[data-package-add]').click();
  assert.equal(rows().length,1);
  assert.equal(t.doc.activeElement,rows()[0].querySelector('select'));
  change('package_period','month'); assert.equal(complete(),false);
  assert.equal(rows()[0].hasAttribute('data-package-started'),true);
  change('package_amount','100'); change('package_sessions','6');
  assert.equal(complete(),true); assert.match(rows()[0].querySelector('output').textContent,/16\.67/);
  t.form.querySelector('[data-package-add]').click(); assert.equal(rows().length,2);
  assert.equal(rows()[1].querySelector('[name=package_amount]').value,'');
  rows()[0].querySelector('[data-package-remove]').click(); assert.equal(rows().length,1);
  assert.equal(rows()[0].querySelector('output').textContent,'');
  t.w.close();
});
test('package rows compare their lesson price with the single lesson and label the count by plan type', async () => {
  const row = `<div data-package-row><strong data-package-title></strong><span data-package-hint hidden></span>
    <select name="package_period"><option value=""></option><option value="month">Month</option><option value="package">Package</option></select>
    <input name="package_amount" type="number" min="0.01" step="0.01">
    <span data-sessions-label data-label-month="Per month" data-label-package="In package">Lessons</span><input name="package_sessions" type="number" min="1" step="1">
    <output data-package-unit></output><button type="button" data-package-remove>Remove</button></div>`;
  const editor = `<div data-pricing-packages data-unit-label="AZN per lesson" data-row-title="Plan {n}" data-saving="{value}% cheaper" data-same="same price" data-pricier="pricier" data-limit="2"><div data-package-rows>${row}</div><template>${row}</template><button type="button" data-package-add hidden>Add</button></div>`;
  const t = await setup({locale:'en', row:editor});
  const rows = () => [...t.form.querySelectorAll('[data-package-row]')];
  const add = t.form.querySelector('[data-package-add]');
  const set = (index, name, value) => { const f=rows()[index].querySelector('[name='+name+']'); f.value=value; f.dispatchEvent(new t.w.Event('input',{bubbles:true})); };
  assert.equal(rows()[0].querySelector('[data-package-title]').textContent, 'Plan 1');
  assert.equal(add.hidden, true, 'an empty row is already available');
  set(0,'package_period','month');
  assert.equal(rows()[0].querySelector('[data-sessions-label]').textContent, 'Per month');
  assert.equal(rows()[0].querySelector('[data-package-hint]').hidden, false);
  set(0,'package_amount','200'); set(0,'package_sessions','10');
  const out = () => rows()[0].querySelector('output');
  assert.match(out().textContent, /20 AZN per lesson/);
  assert.match(out().textContent, /20% cheaper/);
  assert.equal(rows()[0].querySelector('[data-package-hint]').hidden, true);
  set(0,'package_amount','250'); assert.match(out().textContent, /same price/);
  set(0,'package_amount','300'); assert.match(out().textContent, /pricier/);
  assert.ok(out().classList.contains('is-pricier'));
  assert.equal(add.hidden, false);
  add.click(); assert.equal(rows().length, 2);
  assert.equal(rows()[1].querySelector('[data-package-title]').textContent, 'Plan 2');
  set(1,'package_period','package');
  assert.equal(rows()[1].querySelector('[data-sessions-label]').textContent, 'In package');
  assert.equal(add.hidden, true, 'the limit of two plans is reached');
  t.w.close();
});
test('browser recovery preserves distinct repeated tariff rows and removes obsolete server rows', async () => {
  const t = await setup({row:tariffEditor+'<section data-specialist-recovery hidden><p data-recovery-description data-same="Saved"></p><ul data-recovery-diff></ul><button type="button" data-recovery-restore>Restore</button><button type="button" data-recovery-discard>Discard</button></section>'});
  t.form.insertAdjacentHTML('beforebegin', '<template data-specialist-editor-copy data-recovery-field="Profile field"></template>');
  Object.assign(t.form.dataset,{recoveryActor:'10',recoveryEntity:'new',recoveryVersion:'0',recoveryServerVersion:'0'});
  const key='specialist-entry-v1:10:new:0';
  const saved={lesson_type:['individual'],lesson_price:['19.50'],package_period:['month','package'],package_amount:['90','45'],package_sessions:['6','2']};
  t.w.sessionStorage.setItem(key,JSON.stringify({version:'0',values:saved}));
  t.w.eval(fs.readFileSync(path.join(__dirname,'../../static/js/specialist_recovery.js'),'utf8'));
  assert.ok([...t.form.querySelectorAll('[data-recovery-diff] li')].some(row => row.textContent.startsWith('Profile field:')));
  t.form.querySelector('[data-recovery-restore]').click();
  const values=new t.w.FormData(t.form);
  for (const [name, expected] of Object.entries(saved)) assert.deepEqual(values.getAll(name),expected);
  t.form.querySelector('[data-package-remove]').click();
  const copy=JSON.parse(t.w.sessionStorage.getItem(key)).values;
  assert.deepEqual(copy.package_amount,['45']); assert.deepEqual(copy.package_sessions,['2']);
  t.w.close();
});
test('tutor subject selection controls readiness and reveals only the relevant subject picker', async () => {
  const t = await setup({row: `<script id="specialist-subject-rules" type="application/json">{"requires":["on"],"subjects":["subject-id"]}</script><p data-bio-general-hint>Practice</p><p data-bio-teacher-hint hidden>Grades</p>
    <fieldset data-subject-picker><label class="owner-specialist-chip"><input type="checkbox" name="specializations" value="subject-id"><strong class="chip-title">Mathematics</strong></label><p data-subject-required hidden>Choose a subject</p></fieldset>`});
  const category = t.form.querySelector('input[name="specializations"]');
  const subject = t.form.querySelector('input[value="subject-id"]');
  const picker = t.form.querySelector('[data-subject-picker]');
  const complete = () => t.doc.querySelector('[data-req-progress-fill]').classList.contains('is-complete');
  const change = (input, checked) => {input.checked = checked; input.dispatchEvent(new t.w.Event('change', {bubbles:true}));};
  assert.equal(complete(), false);
  assert.equal(t.doc.querySelector('[data-req-badge]').textContent, '9 / 10');
  assert.equal(picker.hidden, false);
  assert.equal(t.doc.querySelector('[data-bio-teacher-hint]').hidden, false);
  assert.equal(t.form.querySelector('[data-subject-required]').hidden, false);
  change(subject, true);
  assert.equal(complete(), true);
  assert.equal(t.doc.querySelector('[data-req-badge]').textContent, '✓ 10 / 10');
  assert.equal(t.doc.querySelector('[data-selected-count]').textContent, '2');
  assert.equal(t.doc.querySelector('[data-selected-count-badge]').textContent, '1');
  change(category, false);
  assert.equal(picker.hidden, false, 'legacy subject alone remains editable');
  change(subject, false);
  assert.equal(picker.hidden, true, 'other specialists do not get irrelevant subject fields');
  assert.equal(t.doc.querySelector('[data-bio-general-hint]').hidden, false);
  assert.equal(t.doc.querySelector('[data-bio-teacher-hint]').hidden, true);
  assert.equal(complete(), false);
  t.dom.window.close();
});
test('offline and mixed profiles without a practice location never show complete', async () => {
  for (const formats of [['office'], ['online', 'office']]) {
    const t = await setup({formats});
    assert.equal(t.doc.querySelector('[data-req-progress-fill]').classList.contains('is-complete'), false);
    t.dom.window.close();
  }
});
test('location completeness follows active, deletion, address and region changes', async () => {
  const t = await setup({formats:['office'], row:locationRow('<input name="locations-0-address" value="42 Street"><select name="locations-0-region"><option value="">Choose</option><option value="1">Baku</option></select>')});
  const complete=()=>t.doc.querySelector('[data-req-progress-fill]').classList.contains('is-complete');
  const change=(name, value)=>{const field=t.form.elements[name];if(field.type==='checkbox')field.checked=value;else field.value=value;field.dispatchEvent(new t.w.Event('change',{bubbles:true}));};
  assert.equal(complete(), false);
  change('locations-0-region','1'); assert.equal(complete(), true);
  change('locations-0-is_active',false); assert.equal(complete(), false);
  change('locations-0-is_active',true); change('locations-0-DELETE',true); assert.equal(complete(), false);
  t.dom.window.close();
});
test('invalid phone does not count as a completed contact', async () => {
  const t=await setup({phone:'abc'});
  assert.equal(t.doc.querySelector('[data-req-progress-fill]').classList.contains('is-complete'),false);
  t.dom.window.close();
});
test('Escape closes specializations from inside the popup and returns focus', async () => {
  const t=await setup(); const trigger=t.doc.querySelector('[data-owner-spec-dropdown-trigger]'); trigger.click();
  const search=t.doc.querySelector('[data-spec-search]');search.focus();search.dispatchEvent(new t.w.KeyboardEvent('keydown',{key:'Escape',bubbles:true}));
  assert.equal(t.doc.querySelector('[data-owner-spec-dropdown-panel]').hidden,true);
  assert.equal(trigger.getAttribute('aria-expanded'),'false');assert.equal(t.doc.activeElement,trigger);
  t.dom.window.close();
});
test('biography opens in the current locale with synchronized tab state', async () => {
  for (const locale of ['az','ru','en']) {
    const t=await setup({locale});
    assert.equal(t.doc.querySelector('[data-owner-lang-panel="'+locale+'"]').hidden,false);
    assert.equal(t.doc.querySelector('[data-owner-lang-tab="'+locale+'"]').getAttribute('aria-selected'),'true');
    t.dom.window.close();
  }
});
test('a biography error opens its language and error links focus the visible field', async () => {
  const t=await setup({locale:'ru',errorLocale:'en'});
  assert.equal(t.doc.querySelector('[data-owner-lang-panel="en"]').hidden,false);
  const link=t.doc.createElement('a');link.href='#id_bio_az';t.form.append(link);link.click();
  assert.equal(t.doc.querySelector('[data-owner-lang-panel="az"]').hidden,false);
  assert.equal(t.doc.activeElement.id,'id_bio_az');t.dom.window.close();
});

test('switching to a custom office clears the previously selected catalog place', () => {
  const dom=new JSDOM(`<form class="km-specialist-owner-form"><div data-practice-editor>
    <input name="locations-TOTAL_FORMS" value="1"><button data-practice-add></button><template></template><div data-practice-rows>
    <article data-practice-row><span data-practice-number></span><div data-location-type-selector><button type="button" data-type-target="place"></button><button type="button" data-type-target="custom"></button></div>
    <div data-location-panel="place"><select name="locations-0-place"><option value=""></option><option value="23" selected>Center</option></select></div>
    <div data-location-panel="custom"><input name="locations-0-address" value="Private office"></div></article></div></div></form>`,{runScripts:'outside-only'});
  dom.window.eval(fs.readFileSync(path.join(__dirname,'../../static/js/specialist_locations.js'),'utf8'));
  dom.window.document.querySelector('[data-type-target="custom"]').click();
  assert.equal(dom.window.document.querySelector('[name="locations-0-place"]').value,'');
  assert.equal(dom.window.document.querySelector('[name="locations-0-address"]').value,'Private office');
  dom.window.close();
});

test('legacy recovery restores text but never changes the server-owned profile subject', () => {
  for (const subject of ['self','other']) {
    const dom=new JSDOM(`<form class="km-specialist-owner-form" data-recovery-actor="42" data-recovery-entity="proposal-new" data-recovery-version="0" data-recovery-server-version="0">
      <input type="hidden" name="profile_subject" value="${subject}"><input name="name" value="">
      <div data-specialist-recovery hidden><p data-recovery-description data-same="Saved"></p><ul data-recovery-diff></ul><button type="button" data-recovery-restore>Restore</button><button type="button" data-recovery-discard>Discard</button></div></form>`,{runScripts:'outside-only',url:'http://localhost/'});
    dom.window.sessionStorage.setItem('specialist-entry-v1:42:proposal-new:0',JSON.stringify({version:'0',values:{profile_subject:[subject==='self'?'other':'self'],name:['Recovered name']}}));
    dom.window.eval(fs.readFileSync(path.join(__dirname,'../../static/js/specialist_recovery.js'),'utf8'));
    dom.window.document.querySelector('[data-recovery-restore]').click();
    assert.equal(dom.window.document.querySelector('[name=name]').value,'Recovered name');
    assert.equal(dom.window.document.querySelector('[name=profile_subject]').value,subject);
    dom.window.close();
  }
});

test('recovery shows user-facing changes without blank location rows or formset keys', () => {
  const dom=new JSDOM(`<form class="km-specialist-owner-form" data-recovery-actor="42" data-recovery-entity="profile-1" data-recovery-version="1" data-recovery-server-version="2">
    <label>Имя<input name="name" value="Опубликованное имя"></label>
    <input type="hidden" name="locations-TOTAL_FORMS" value="1">
    <input type="hidden" name="locations-0-id" value="">
    <label>Адрес<input name="locations-0-address" value=""></label>
    <input type="checkbox" name="locations-0-is_active" checked>
    <div data-specialist-recovery hidden><p data-recovery-description data-conflict="Конфликт"></p><ul data-recovery-diff></ul><button type="button" data-recovery-restore>Restore</button><button type="button" data-recovery-discard>Discard</button></div>
  </form>`, {runScripts:'outside-only',url:'http://localhost/'});
  const w=dom.window;
  w.sessionStorage.setItem('specialist-entry-v1:42:profile-1:1',JSON.stringify({version:'1',values:{
    name:['Новое имя'], 'locations-TOTAL_FORMS':['0'], 'locations-MIN_NUM_FORMS':['0'],
    'locations-0-id':[''], 'locations-0-address':[''], 'locations-0-is_active':[]
  }}));
  w.eval(fs.readFileSync(path.join(__dirname,'../../static/js/specialist_recovery.js'),'utf8'));
  assert.deepEqual(Array.from(w.document.querySelectorAll('[data-recovery-diff] li'),x=>x.textContent),['Имя: Опубликованное имя → Новое имя']);
  assert.equal(w.document.querySelector('[data-recovery-restore]').disabled,true);
  w.close();
});

test('working languages are never displayed or counted as selected specializations', async () => {
  const t=await setup();
  assert.equal(t.doc.querySelector('[data-selected-count]').textContent,'1');
  assert.deepEqual(Array.from(t.doc.querySelectorAll('[data-selected-chips] .pill-name'),e=>e.textContent),['Speech therapist']);
  const language=t.doc.querySelector('#id_language_ru');
  language.checked=false;language.dispatchEvent(new t.w.Event('change',{bubbles:true}));
  assert.equal(language.closest('label').classList.contains('is-checked'),false);
  language.checked=true;language.dispatchEvent(new t.w.Event('change',{bubbles:true}));
  assert.equal(language.closest('label').classList.contains('is-checked'),true);
  assert.equal(t.doc.querySelector('[data-selected-count]').textContent,'1');
  t.dom.window.close();
});

test('clearing specializations preserves working languages and clears chip styling', async () => {
  const t=await setup();t.doc.querySelector('[data-clear-specs]').click();
  assert.equal(t.doc.querySelector('[name=specializations]').checked,false);
  assert.equal(t.doc.querySelector('[name=specializations]').closest('label').classList.contains('is-checked'),false);
  assert.equal(t.doc.querySelector('#id_language_ru').checked,true);
  assert.equal(t.doc.querySelector('[data-selected-count]').textContent,'0');
  t.dom.window.close();
});

test('mobile section navigation starts collapsed and closes after choosing a section', async () => {
  const t = await setup();
  const nav = t.doc.querySelector('.km-section-navigation');
  assert.equal(nav.open, false);
  nav.open = true;
  nav.querySelector('a').click();
  assert.equal(nav.open, false);
  assert.equal(t.doc.activeElement, t.doc.getElementById('km-sec-basic'));
  t.dom.window.close();
});
test('desktop section navigation stays expanded when its heading is clicked', async () => {
  const t = await setup({desktop: true});
  const nav = t.doc.querySelector('.km-section-navigation');
  assert.equal(nav.open, true);
  nav.querySelector('summary').click();
  assert.equal(nav.open, true);
  t.dom.window.close();
});

test('reversed optional age and price ranges prevent a ready-to-submit claim', async () => {
  for (const prefix of ['age', 'price']) {
    const t=await setup({row:`<input id="id_${prefix}_from" value="18"><input id="id_${prefix}_to" value="7">`});
    const complete=()=>t.doc.querySelector('[data-req-progress-fill]').classList.contains('is-complete');
    assert.equal(complete(),false);
    assert.equal(t.doc.querySelector('[data-req-invalid]').hidden, false);
    const end=t.doc.querySelector('#id_'+prefix+'_to'); end.value='20';end.dispatchEvent(new t.w.Event('input',{bubbles:true}));
    assert.equal(complete(),true);
    assert.equal(t.doc.querySelector('[data-req-invalid]').hidden, true);
    t.w.close();
  }
});

test('a missing tutor subject error link focuses the visible subject choice',async()=>{
 const t=await setup({row:`<script id="specialist-subject-rules" type="application/json">{"requires":["on"],"subjects":["math"]}</script><fieldset data-subject-picker><label class="owner-specialist-chip"><input value="math" type="checkbox" name="specializations"><strong class="chip-title">Math</strong></label><p data-subject-required>Choose subject</p></fieldset><a href="#id_specializations">Subject error</a>`});
 t.doc.querySelector('[data-owner-spec-dropdown-trigger]').id='id_specializations';
 t.doc.querySelector('a[href="#id_specializations"]').click();
 assert.equal(t.doc.activeElement,t.doc.querySelector('[value=math]'));t.w.close();
});

test('the public contact field only copies the account phone on an explicit choice', async () => {
  const t = await setup({phone: '', row: '<button type="button" data-account-phone="+12025550101" hidden>Use account phone</button>'});
  const input = t.doc.querySelector('#id_phone');
  const button = t.doc.querySelector('[data-account-phone]');
  assert.equal(input.value, '');
  assert.equal(button.hidden, false);
  input.value = '+12025550102';
  input.dispatchEvent(new t.w.Event('input', {bubbles:true}));
  assert.equal(button.hidden, true);
  button.click();
  assert.equal(input.value, '+12025550102');
  input.value = '';
  input.dispatchEvent(new t.w.Event('input', {bubbles:true}));
  let notified = false;
  input.addEventListener('change', () => { notified = true; });
  button.click();
  assert.equal(input.value, '+12025550101');
  assert.equal(notified, true);
  assert.equal(t.doc.activeElement, input);
  assert.equal(input.readOnly, false);
  t.w.close();
});

test('the first-error shortcut follows a visible field link and skips unresolved targets', async () => {
  const t = await setup({row: `<div data-error-summary tabindex="-1"><button type="button" data-first-error hidden>Fix first field</button>
    <a class="km-form-error-summary__link" href="#id_missing">Missing target</a>
    <a class="km-form-error-summary__link" href="#id_phone">Phone</a></div>`});
  const button = t.doc.querySelector('[data-first-error]');
  assert.equal(button.hidden, false);
  button.click();
  assert.equal(t.doc.activeElement, t.doc.querySelector('#id_phone'));
  t.w.close();
});

test('home visits can be combined with online without an office and require matching territory', async () => {
  const t = await setup({formats: ['online', 'visit']});
  const q = selector => t.form.querySelector(selector);
  const complete = () => q('[data-req-progress-fill]').classList.contains('is-complete');
  const region = q('[name="visit_region"]');
  assert.equal(q('[data-owner-location-block]').hidden, true);
  assert.equal(q('[data-specialist-visit-area]').hidden, false);
  assert.equal(complete(), false);
  region.value = 'baku';
  region.dispatchEvent(new t.w.Event('change', {bubbles: true}));
  q('[name="visit_districts"]').click();
  assert.equal(complete(), true);
  region.value = 'ganja';
  region.dispatchEvent(new t.w.Event('change', {bubbles: true}));
  assert.equal(q('[name="visit_districts"]').disabled, true);
  assert.equal(complete(), false);
  q('[name="visit_citywide"]').click();
  assert.equal(complete(), true);
  q('[name="session_formats"][value="office"]').click();
  assert.equal(q('[data-owner-location-block]').hidden, false);
  assert.equal(complete(), false);
  q('[name="session_formats"][value="visit"]').click();
  assert.equal(q('[data-specialist-visit-area]').hidden, true);
  assert.deepEqual(new t.w.FormData(t.form).getAll('session_formats'), ['online', 'office']);
  t.dom.window.close();
});

test('switching away from the office omits its unsaved rows and disables hidden native validation', async () => {
  const t = await setup({formats: ['online', 'office']});
  const fee = t.form.elements['locations-0-price_per_session'];
  fee.value = '-1';
  assert.equal(fee.checkValidity(), false);
  t.form.querySelector('[name=session_formats][value=office]').click();
  assert.equal(fee.willValidate, false);
  const data = new t.w.FormData(t.form);
  const event = new t.w.Event('formdata');
  event.formData = data;
  t.form.dispatchEvent(event);
  assert.equal(data.has(fee.name), false);
  assert.equal(data.get('locations-TOTAL_FORMS'), '0');
  assert.equal(data.get('locations-INITIAL_FORMS'), '0');
  t.form.querySelector('[name=session_formats][value=office]').click();
  assert.equal(fee.value, '-1');
  assert.equal(fee.willValidate, true);
  t.dom.window.close();
});
