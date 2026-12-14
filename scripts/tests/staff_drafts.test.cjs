const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs');
const {JSDOM}=require(process.env.KIDSMAP_JSDOM||'jsdom');
const messages = require('./helpers/staff_draft_messages.cjs');
function setup(url='http://localhost/admin/catalog/place/add/',language='ru',copy=messages){const config={targetType:'place',targetId:null,schemaVersion:1,sourceVersion:0,baseSignature:'a'.repeat(64),fields:['name_az','description_az','district','subcategory'],collectionUrl:'/api/drafts/',listUrl:'/admin/catalog/place/',surface:'admin',messages:copy};const d=new JSDOM(`<html lang="${language}"><script id="km-staff-draft-config" type="application/json">${JSON.stringify(config)}</script><form id="place_form"><input name="csrfmiddlewaretoken" value="csrf"><input name="name_az"><textarea name="description_az"></textarea><select name="district"><option value=""></option></select><select name="subcategory"><option value=""></option></select><button name="_save_draft">Save</button></form></html>`,{url,runScripts:'outside-only'}),w=d.window,calls=[];w.KidsMapNativeDraftMedia={mount:()=>({captureState:()=>({}),restoreState:()=>{}})};const media={hasPending:()=>false,save:async(x)=>x,restore:async()=>{}};w.KidsMapDraftMedia={mount:()=>media};w.fetch=async(url,opts={})=>{calls.push({url,opts});const data=opts.body?JSON.parse(opts.body):{};return{ok:true,status:200,json:async()=>({draft_id:data.draft_id||'12345678-1234-4234-8234-123456789abc',target_type:'place',target_id:null,schema_version:1,source_version:0,version:(data.expected_version||0)+1,fields:data.fields||{name_az:'Restored',_editor_base_signature:config.baseSignature},media_manifest:[]})}};assert(fs.existsSync('static/js/kidsmap_staff_drafts.js'));w.eval(fs.readFileSync('static/js/kidsmap_staff_drafts.js','utf8'));w.document.dispatchEvent(new w.Event('DOMContentLoaded'));return{d,w,calls,media,form:w.document.querySelector('form')};}
test('staff manual draft save is private, serialized and carries optimistic version',async()=>{const t=setup();try{t.form.elements.name_az.value='Test';const results=await Promise.all([t.form.kmDraftSave(),t.form.kmDraftSave()]);assert(results.every(Boolean));assert.equal(t.calls.length,1);const one=JSON.parse(t.calls[0].opts.body);assert.equal(one.expected_version,0);assert.equal(one.fields.name_az,'Test');assert.equal(one.fields._editor_base_signature,'a'.repeat(64));assert.equal(one._continue,undefined);t.form.elements.name_az.value='Changed';await t.form.kmDraftSave();assert.equal(JSON.parse(t.calls[1].opts.body).expected_version,1);assert.equal(t.form.kmDraftHasPending(),false);}finally{t.d.window.close();}});
test('failed staff save retains dirty work and reports failure',async()=>{const t=setup();try{t.w.fetch=async()=>({ok:false,status:503,json:async()=>({status:'unavailable'})});t.form.elements.name_az.value='Keep me';assert.equal(await t.form.kmDraftSave(),false);assert.equal(t.form.kmDraftHasPending(),true);assert.match(t.form.querySelector('[data-km-staff-save-status]').textContent,/не сохран|не удалось/i);assert.equal(t.form.elements.name_az.value,'Keep me');}finally{t.d.window.close();}});
test('autosave explains field validation and safely preserves the rejected entries',async()=>{const t=setup();try{t.w.fetch=async()=>({ok:false,status:400,json:async()=>({status:'invalid_request',errors:{description_az:['Слишком длинное описание <script>bad()</script>']}})});t.form.elements.name_az.value='Keep me';assert.equal(await t.form.kmDraftSave(),false);const status=t.form.querySelector('[data-km-staff-save-status]');assert.match(status.textContent,/Слишком длинное описание/);assert.equal(status.querySelector('script'),null);assert.equal(t.form.elements.name_az.value,'Keep me');assert(t.form.kmDraftHasPending());}finally{t.d.window.close();}});
test('autosave explains expired access instead of a generic save failure',async()=>{const t=setup();try{t.w.fetch=async()=>({ok:false,status:403,json:async()=>({status:'forbidden'})});t.form.elements.name_az.value='Keep';assert.equal(await t.form.kmDraftSave(),false);assert.match(t.form.querySelector('[data-km-staff-save-status]').textContent,/доступ|войдите/i);}finally{t.d.window.close();}});
test('malformed server JSON is explained as a server problem even without an HTTP status',async()=>{const t=setup();try{t.w.fetch=async()=>({ok:true,json:async()=>{throw new Error('invalid JSON');}});t.form.elements.name_az.value='Keep';assert.equal(await t.form.kmDraftSave(),false);const text=t.form.querySelector('[data-km-staff-save-status]').textContent;assert.match(text,/Сервер временно недоступен/);assert.doesNotMatch(text,/Нет связи/);}finally{t.d.window.close();}});
test('field error labels omit required markers and collapse layout whitespace',async()=>{const t=setup();try{t.form.elements.description_az.id='description';const label=t.w.document.createElement('label');label.htmlFor='description';label.textContent='Описание \n  * ';t.form.prepend(label);t.w.fetch=async()=>({ok:false,status:400,json:async()=>({errors:{description_az:['Слишком длинное описание']}})});t.form.elements.name_az.value='Keep';assert.equal(await t.form.kmDraftSave(),false);const text=t.form.querySelector('[data-km-staff-save-status]').textContent;assert.match(text,/Описание: Слишком длинное описание/);assert.doesNotMatch(text,/[\n*]/);}finally{t.d.window.close();}});
for(const previouslySaved of [false,true])test('reverting rejected fields clears failure without another POST '+previouslySaved,async()=>{const t=setup();try{let calls=0;if(previouslySaved){t.form.elements.name_az.value='Baseline';assert.equal(await t.form.kmDraftSave(),true);}const baseline=t.form.elements.name_az.value;t.w.fetch=async()=>{calls++;return{ok:false,status:400,json:async()=>({errors:{name_az:['Invalid entry']}})}};t.form.elements.name_az.value='Invalid';assert.equal(await t.form.kmDraftSave(),false);assert.equal(t.form.querySelector('.km-staff-save-panel').dataset.state,'failed');t.form.elements.name_az.value=baseline;t.form.elements.name_az.dispatchEvent(new t.w.Event('input',{bubbles:true}));assert.equal(t.form.querySelector('.km-staff-save-panel').dataset.state,previouslySaved?'saved':'initial');assert.equal(t.form.kmDraftHasPending(),false);assert.equal(calls,1);}finally{t.d.window.close();}});
test('reverting fields cannot dismiss a conflict',async()=>{const t=setup();try{t.w.fetch=async()=>({ok:false,status:409,json:async()=>({status:'conflict'})});t.form.elements.name_az.value='Changed';assert.equal(await t.form.kmDraftSave(),false);t.form.elements.name_az.value='';t.form.elements.name_az.dispatchEvent(new t.w.Event('input',{bubbles:true}));assert.equal(t.form.querySelector('.km-staff-save-panel').dataset.state,'conflict');assert.equal(await t.form.kmDraftSave(),false);}finally{t.d.window.close();}});
test('explicit draft UUID restores directly without capped list lookup',async()=>{const t=setup('http://localhost/admin/catalog/place/add/?draft_id=12345678-1234-4234-8234-123456789abc');try{await t.form.kmDraftReady;assert.equal(t.calls[0].url,'/api/drafts/12345678-1234-4234-8234-123456789abc/');assert.equal(t.form.elements.name_az.value,'Restored');assert.equal(t.form.kmDraftHasPending(),false);}finally{t.d.window.close();}});
test('incomplete volunteer draft action uses private storage and never native moderation POST',async()=>{const t=setup();try{const b=t.form.querySelector('button');b.name='action';b.value='draft';const e=new t.w.SubmitEvent('submit',{bubbles:true,cancelable:true,submitter:b});t.form.dispatchEvent(e);assert(e.defaultPrevented);await t.form.kmDraftSave();assert.equal(t.calls.length,1);assert.equal(t.calls[0].url,'/api/drafts/');assert.equal(t.form.elements.server_draft_version.value,'1');}finally{t.d.window.close();}});
test('readiness from an incomplete 422 response updates the visible progress contract',async()=>{const t=setup();try{const b=t.form.querySelector('button');b.setAttribute('data-km-preview','');b.formAction='http://localhost/preview/';let readiness;t.form.addEventListener('km:readiness',e=>{if(e.detail.items)readiness=e.detail;});t.w.fetch=async()=>({ok:false,status:422,json:async()=>({ok:false,readiness:{items:[],required_count:10,completed_count:1,is_ready:false}})});t.form.elements.name_az.dispatchEvent(new t.w.Event('input',{bubbles:true}));await new Promise(r=>setTimeout(r,600));assert.equal(readiness.completed_count,1);assert.equal(readiness.is_ready,false);}finally{t.d.window.close();}});
test('lost text reply retries the identical UUID and packet before newer edits',async()=>{const t=setup();try{const original=t.w.fetch;let fail=true;t.w.fetch=async(...args)=>{const response=await original(...args);if(fail){fail=false;throw new Error('lost response');}return response;};t.form.elements.name_az.value='First';assert.equal(await t.form.kmDraftSave(),false);t.form.elements.name_az.value='Second';await t.form.kmDraftSave();assert.deepEqual(JSON.parse(t.calls[0].opts.body),JSON.parse(t.calls[1].opts.body));await t.form.kmDraftSave();assert.equal(JSON.parse(t.calls[2].opts.body).fields.name_az,'Second');}finally{t.d.window.close();}});
test('failed media is resumed before issuing the next text version',async()=>{const t=setup();try{const order=[],original=t.w.fetch;t.w.fetch=async(...args)=>{order.push('text');return original(...args);};let fail=true;t.media.save=async result=>{order.push('media');if(fail){fail=false;throw new Error('lost media reply');}return result;};t.form.elements.name_az.value='Keep';assert.equal(await t.form.kmDraftSave(),false);assert.equal(await t.form.kmDraftSave(),true);assert.deepEqual(order,['text','media','media','text','media']);}finally{t.d.window.close();}});


test('dependent select initialization does not dirty an untouched form',async()=>{const t=setup();try{await new Promise(r=>setTimeout(r,10));assert.equal(t.form.kmDraftHasPending(),false);t.form.elements.district.disabled=true;t.form.elements.subcategory.disabled=true;assert.equal(t.form.kmDraftHasPending(),false,'disabled empty dependency is the same field value');t.form.elements.name_az.value='Actual edit';assert.equal(t.form.kmDraftHasPending(),true);}finally{t.d.window.close();}});

for(const [language,label] of Object.entries({ru:'Автосохранение включено',az:'Avtomatik saxlama aktivdir',en:'Autosave is on'}))test('untouched staff form uses neutral autosave status '+language,async()=>{const t=setup('http://localhost/admin/catalog/place/42/change/',language,{...messages,status:{...messages.status,initial:label}});try{await new Promise(r=>setTimeout(r,10));assert.equal(t.form.querySelector('[data-km-staff-save-status]').textContent,label);assert.equal(t.form.kmDraftHasPending(),false);assert.equal(t.calls.length,0,'Initial label does not create a backup');t.form.elements.name_az.value='Actual edit';t.form.elements.name_az.dispatchEvent(new t.w.Event('input',{bubbles:true}));assert.equal(t.form.querySelector('.km-staff-save-panel').dataset.state,'dirty');assert.equal(await t.form.kmDraftSave(),true);assert.equal(t.form.querySelector('.km-staff-save-panel').dataset.state,'saved');}finally{t.d.window.close();}});


test('autosave renders the labels supplied with the server configuration', async () => {
  const t = setup(undefined, 'ru', {
    ...messages,
    status: {...messages.status, initial: 'Autosave copy fixture', current: 'Current form fixture'},
    failure: {...messages.failure, server: 'Server failure fixture'},
  });
  try {
    const panel = t.form.querySelector('.km-staff-save-panel');
    const status = panel.querySelector('[data-km-staff-save-status]');
    assert.equal(status.textContent, 'Autosave copy fixture');
    assert.equal(panel.querySelector('a[target="_blank"]').textContent, 'Current form fixture');
    t.form.elements.name_az.value = 'Unsaved work';
    t.w.fetch = async () => ({ok: false, status: 503, json: async () => ({})});
    assert.equal(await t.form.kmDraftSave(), false);
    assert.ok(status.textContent.endsWith('Server failure fixture'));
  } finally {
    t.d.window.close();
  }
});

function delayedAutosave(t) {
  const {form, w} = t;
  form.insertAdjacentHTML('beforeend', '<input name="category" value="FUN">');
  form.elements.name_az.value = 'Play center';
  const commits = [], feedback = [];
  form.addEventListener('submit', event => {
    event.preventDefault();
    commits.push([event.submitter.name, form.elements.server_draft_version.value, form.elements.description_az.value]);
  });
  w.KidsMapEditorFeedback = {
    classify: error => error.kind || (error.status === 409 ? 'conflict' : 'network'),
    report: (_, result) => feedback.push(result.outcome),
  };
  let release;
  const gate = new Promise(resolve => { release = resolve; });
  const fetch = w.fetch;
  w.fetch = async (...args) => {
    const response = await fetch(...args);
    if (t.calls.length === 1) return (await gate) || response;
    return response;
  };
  // Use the real background save path without relying on a debounce timeout.
  w.dispatchEvent(new w.Event('online'));
  assert.equal(t.calls.length, 1);
  const click = () => form.querySelector('[name="_save_draft"]').click();
  return {click, release, commits, feedback};
}

test('save draft waits for edits made during autosave and submits the newest version once', async () => {
  const t = setup();
  try {
    const {click, release, commits, feedback} = delayedAutosave(t);
    t.form.elements.description_az.value = 'Edited while saving';
    t.form.elements.description_az.dispatchEvent(new t.w.Event('input', {bubbles: true}));
    click();
    click();
    assert.deepEqual(commits, []);
    release();
    await new Promise(resolve => setImmediate(resolve));
    assert.deepEqual(commits, [['_save_draft', '2', 'Edited while saving']]);
    assert.deepEqual(feedback, []);
    const [first, last] = t.calls.map(call => JSON.parse(call.opts.body));
    assert.equal(last.draft_id, first.draft_id);
    assert.equal(last.expected_version, 1);
    assert.equal(last.fields.description_az, 'Edited while saving');
    assert.equal(t.form.kmDraftHasPending(), false);
  } finally { t.d.window.close(); }
});

test('repeated draft clicks during a clean autosave cause a single native submission', async () => {
  const t = setup();
  try {
    const {click, release, commits, feedback} = delayedAutosave(t);
    click();
    click();
    release();
    await new Promise(resolve => setImmediate(resolve));
    assert.deepEqual(commits, [['_save_draft', '1', '']]);
    assert.equal(t.calls.length, 1);
    assert.deepEqual(feedback, []);
  } finally { t.d.window.close(); }
});

for (const failure of ['network', 'conflict']) {
  test('a queued draft submit stops on ' + failure + ' without losing later edits', async () => {
    const t = setup();
    try {
      const {click, release, commits, feedback} = delayedAutosave(t);
      t.form.elements.description_az.value = 'Keep me';
      click();
      click();
      release(failure === 'network' ? Promise.reject(new TypeError('offline')) :
        {ok: false, status: 409, json: async () => ({status: 'conflict'})});
      await new Promise(resolve => setImmediate(resolve));
      assert.deepEqual(commits, []);
      assert.deepEqual(feedback, [failure]);
      assert.equal(t.calls.length, 1);
      assert.equal(t.form.elements.description_az.value, 'Keep me');
      assert.equal(t.form.kmDraftHasPending(), true);
    } finally { t.d.window.close(); }
  });
}

test('retry after a lost response replays the packet before saving later edits', async () => {
  const t = setup();
  try {
    const {click, release, commits, feedback} = delayedAutosave(t);
    click();
    t.form.elements.description_az.value = 'Latest text';
    release(Promise.reject(new TypeError('offline')));
    await new Promise(resolve => setImmediate(resolve));
    assert.deepEqual(commits, []);
    click();
    await new Promise(resolve => setImmediate(resolve));
    assert.deepEqual(feedback, ['network']);
    assert.equal(t.calls.length, 3);
    assert.equal(t.calls[1].opts.body, t.calls[0].opts.body);
    assert.deepEqual(commits, [['_save_draft', '2', 'Latest text']]);
  } finally { t.d.window.close(); }
});

test('unfinished media does not cause a text retry loop or a partial submission', async () => {
  const t = setup();
  try {
    const {click, release, commits, feedback} = delayedAutosave(t);
    t.media.hasPending = () => true;
    click();
    release();
    await new Promise(resolve => setImmediate(resolve));
    assert.deepEqual(commits, []);
    assert.deepEqual(feedback, ['pending']);
    assert.equal(t.calls.length, 1);
    assert.equal(t.form.kmDraftHasPending(), true);
  } finally { t.d.window.close(); }
});
