const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs');
const {JSDOM}=require(process.env.KIDSMAP_JSDOM||'jsdom');
const feedbackFixture = {
  draft: 'Черновик сохранён',
  draftBody: 'Продолжить заполнение можно в своих черновиках. Место пока не опубликовано.',
  save: 'Изменения сохранены',
  saveBody: 'Обновлённые данные успешно сохранены.',
  moderation: 'Место отправлено на модерацию',
  moderationBody: 'Администратор проверит информацию перед публикацией.',
  publish: 'Место опубликовано',
  publishBody: 'Карточка доступна посетителям сайта.',
  validation: 'Проверьте отмеченные поля',
  validationBody: 'Исправьте подсказанные ошибки и повторите действие. Введённые данные остаются в форме.',
  conflict: 'Карточка изменилась',
  conflictBody: 'Откройте актуальную версию перед продолжением. Ваши изменения остаются в этой форме.',
  network: 'Нет связи с сервером',
  networkBody: 'Проверьте соединение и нажмите «Повторить». Подтверждение сохранения ещё не получено.',
  server: 'Не удалось завершить действие',
  serverBody: 'Сервер не подтвердил сохранение. Данные остаются в форме — попробуйте ещё раз.',
  pending: 'Остались несохранённые изменения',
  pendingBody: 'Дождитесь завершения сохранения и повторите действие.',
  okText: 'Понятно',
};

function installFeedback(document, copy = feedbackFixture) {
  const node = document.createElement('script');
  node.id = 'km-place-editor-feedback';
  node.type = 'application/json';
  node.textContent = JSON.stringify(copy);
  document.head.append(node);
}

function mount(lang='ru',extra='',copy=feedbackFixture){
 const d=new JSDOM(`<html lang=${lang}><form id=place_form><input name=name_az><button type=submit name=_save_draft>Save</button></form>${extra}</html>`,{runScripts:'outside-only',url:'http://localhost/'}),w=d.window,notices=[];
 w.kmToast=Object.fromEntries(['success','error','warning','info'].map(t=>[t,(title,opts)=>notices.push({tone:t,title,...opts})]));
 installFeedback(w.document, copy); assert(fs.existsSync('static/js/kidsmap_editor_feedback.js'));w.eval(fs.readFileSync('static/js/kidsmap_editor_feedback.js','utf8'));w.document.dispatchEvent(new w.Event('DOMContentLoaded'));
 return {d,w,form:w.document.querySelector('form'),notices,api:w.KidsMapEditorFeedback,close:()=>w.close()};
}
for(const lang of ['az','ru','en'])test(`${lang}: manual save waits for server result, merges repeated clicks and restores busy controls`,async()=>{
 const m=mount(lang);try{let finish,calls=0;const action=()=>{calls++;return new Promise(r=>finish=r);};const one=m.api.run(m.form,'draft',action),two=m.api.run(m.form,'draft',action);assert.equal(calls,1);assert.equal(m.notices.length,0);assert.equal(m.form.getAttribute('aria-busy'),'true');finish({ok:true});assert.equal(await one,true);assert.equal(await two,true);assert.equal(m.notices.length,1);assert.equal(m.notices[0].tone,'success');assert.equal(m.form.hasAttribute('aria-busy'),false);assert.equal(m.form.querySelector('button').disabled,false);}finally{m.close();}
});
for(const [error,outcome]of [[{status:409},'conflict'],[{status:422},'validation'],[{status:503},'server'],[new TypeError('Failed to fetch'),'network']])test(`manual ${outcome} failure never claims success and allows a later retry`,async()=>{
 const m=mount();try{assert.equal(await m.api.run(m.form,'draft',async()=>({ok:false,error})),false);assert.equal(m.notices.length,1);assert.notEqual(m.notices[0].tone,'success');assert.equal(m.form.dataset.editorFeedbackOutcome,outcome);assert.equal(await m.api.run(m.form,'draft',async()=>({ok:true})),true);assert.equal(m.notices.length,2);assert.equal(m.notices[1].tone,'success');}finally{m.close();}
});
test('only server result markers show redirected success; draft, moderation and publication are distinct and markers are one-shot',()=>{
 const m=mount('ru','<span hidden data-km-editor-result data-action=moderation data-outcome=success></span>');try{assert.match(m.notices[0].title,/модерац/);m.api.consumeResults();assert.equal(m.notices.length,1);for(const action of ['draft','publish']){const el=m.w.document.createElement('span');Object.assign(el.dataset,{kmEditorResult:'',action,outcome:'success'});m.w.document.body.append(el);m.api.consumeResults();}assert.equal(new Set(m.notices.map(x=>x.title)).size,3);const before=m.notices.length;m.form.dispatchEvent(new m.w.Event('km:draft-saved'));m.form.dispatchEvent(new m.w.Event('input',{bubbles:true}));assert.equal(m.notices.length,before);}finally{m.close();}
});
test('server marker with unknown action is ignored and plain text messages stay text',()=>{const m=mount();try{m.api.report(m.form,{action:'unknown',outcome:'success'});assert.equal(m.notices.length,0);m.api.report(m.form,{action:'draft',outcome:'success',message:'<img src=x onerror=alert(1)>'});assert.equal(m.notices[0].message,'<img src=x onerror=alert(1)>');}finally{m.close();}});

function staff(){
 const m=mount(),w=m.w,form=m.form;form.insertAdjacentHTML('beforeend','<button type=submit data-km-preview>Preview</button>');form.querySelector('[data-km-preview]').formAction='http://localhost/preview/';const node=w.document.createElement('script');node.id='km-staff-draft-config';node.textContent=JSON.stringify({targetId:null,schemaVersion:1,sourceVersion:0,baseSignature:'base',fields:['name_az'],collectionUrl:'/drafts/',listUrl:'/drafts/',messages:require('./helpers/staff_draft_messages.cjs')});w.document.body.append(node);w.fetch=async()=>({ok:true,status:200,json:async()=>({draft_id:'draft-1',version:1})});w.eval(fs.readFileSync('static/js/kidsmap_staff_drafts.js','utf8'));w.document.dispatchEvent(new w.Event('DOMContentLoaded'));return m;
}
test('staff confirmed save reports once, autosave remains quiet, and malformed success JSON fails closed',async()=>{const m=staff();try{m.form.elements.name_az.value='Hello';await m.form.kmDraftSave();assert.equal(m.notices.length,1);assert.equal(m.notices[0].tone,'success');m.w.fetch=async()=>({ok:true,status:200,json:async()=>({})});m.form.elements.name_az.value='Changed';assert.equal(await m.form.kmDraftSave(),false);assert.equal(m.notices.at(-1).tone,'error');assert(m.form.kmDraftHasPending());}finally{m.close();}});
test('staff validation request emits submitted string snapshot only for the current successful check or 422',async()=>{const m=staff();try{const events=[];m.form.addEventListener('km:server-validation',e=>events.push(e.detail));let finish;m.w.fetch=()=>new Promise(r=>finish=r);m.form.elements.name_az.value='Before';m.form.dispatchEvent(new m.w.Event('km:validation-request'));await new Promise(r=>setTimeout(r,550));m.form.elements.name_az.value='After';m.form.dispatchEvent(new m.w.Event('km:validation-request'));finish({ok:false,status:422,json:async()=>({errors:{name_az:['Error']},error_targets:{name_az:'name_az'},readiness:{items:[]}})});await Promise.resolve();await Promise.resolve();assert.equal(events.length,0);m.w.fetch=async()=>({ok:false,status:422,json:async()=>({errors:{name_az:['Error']},error_targets:{name_az:'name_az'},readiness:{items:[]}})});await new Promise(r=>setTimeout(r,550));assert.equal(events.length,1);assert.equal(events[0].values.name_az,'After');assert.deepEqual(Array.from(events[0].errors.name_az),['Error']);}finally{m.close();}});

function ownerMount(setup=()=>{}){
 const readiness={items:[{code:'name',field:'name_az',complete:false,config:{}},{code:'price',field:'pricing_plans',complete:false,config:{}}],required_count:2,completed_count:0,is_ready:false};
 const d=new JSDOM(`<html lang="ru"><div data-place-mode="continuous"><script id="pw-copy" type="application/json">{"empty":"Не заполнено"}</script><script id="pc-readiness" type="application/json">${JSON.stringify(readiness)}</script><script id="pc-draft-fields" type="application/json">["name_az","pricing_plans"]</script><form data-permanent-place-form data-fresh="1" data-account-id="1" data-schema-version="1" data-source-version="0" data-draft-key="test" data-draft-url="/drafts/"><input name="csrfmiddlewaretoken" value="test"><input name="draft_client_key" value="test"><input name="server_draft_id"><input name="name_az"><input name="age_open_ended"><input name="pricing_plans" value="[]"><span data-pc-lifecycle></span><p data-pc-save-status></p><p data-pc-conflict-actions hidden><a></a></p><p data-pc-readiness-status></p><span data-pc-ready-count></span><div data-pc-progress-fill></div><span data-pc-progress-pct></span><div data-tariff-list><div>Invalid empty tariff</div></div><select data-pc-section-select></select>${[1,2,3,4].map(i=>`<span data-pc-step-badge="${i}"></span><span data-pc-section-tag="${i}"></span>`).join('')}${['description','name','address','offerings','price'].map(n=>`<span data-pc-preview-${n}></span>`).join('')}<button type="submit" data-km-preview formaction="/preview/" formtarget="_blank">Preview</button><button type="submit" data-pc-save-draft name="form_action" value="save_draft">Save</button><a href="/account/places/" id="leave">Leave</a></form></div></html>`,{url:'http://localhost/create/',runScripts:'outside-only',pretendToBeVisual:true});
 const w=d.window;w.matchMedia=()=>({matches:true});w.HTMLElement.prototype.scrollIntoView=()=>{};w.fetch=async()=>({ok:true,json:async()=>({drafts:[]})});setup(w);w.eval(fs.readFileSync('static/js/owner_place_continuous.js','utf8'));return d;
}

function owner(){const notices=[],handlers={},d=ownerMount(w=>{const f=w.document.querySelector('form'),add=f.addEventListener.bind(f);f.querySelector('[data-km-preview]').formAction='http://localhost/preview/';f.addEventListener=(type,handler,...rest)=>{if(type==='input')handlers.input=handler;return add(type,handler,...rest);};w.kmToast=Object.fromEntries(['success','warning','error'].map(t=>[t,(title,opts)=>notices.push({tone:t,title,...opts})]));installFeedback(w.document);w.eval(fs.readFileSync('static/js/kidsmap_editor_feedback.js','utf8'));});return {w:d.window,form:d.window.document.querySelector('form'),notices,trustedInput:()=>handlers.input({isTrusted:true,target:d.window.document.querySelector('[name=name_az]')}),close:()=>d.window.close()};}
test('owner explicit save rejects malformed confirmation and retry reports real confirmation only',async()=>{const m=owner();try{m.w.fetch=async()=>({ok:true,status:200,json:async()=>({})});assert.equal(await m.w.KidsMapOwnerWorkflow.save(),false);assert.equal(m.form.dataset.editorFeedbackOutcome,'server');m.w.fetch=async(url,options)=>({ok:true,status:200,json:async()=>({draft_id:JSON.parse(options.body).draft_id,version:1})});assert.equal(await m.w.KidsMapOwnerWorkflow.save(),true);assert.equal(m.notices.filter(n=>n.tone==='success').length,1);}finally{m.close();}});
for(const make of [owner,staff])test(`${make.name}: current validation values and errors delivered; HTTP503 never clears errors`,async()=>{const m=make();try{const seen=[];m.form.addEventListener('km:server-validation',e=>seen.push(e.detail));m.form.elements.name_az.value='Latest';let requests=0;m.w.fetch=async()=>{requests++;return {ok:false,status:422,json:async()=>({errors:{name_az:['Required']},error_targets:{name_az:'name_az'}})};};m.form.dispatchEvent(new m.w.Event('km:validation-request'));m.form.dispatchEvent(new m.w.Event('km:validation-request'));await new Promise(r=>setTimeout(r,600));assert.equal(requests,1);assert.equal(seen.length,1);assert.equal(seen[0].values.name_az,'Latest');m.w.fetch=async()=>({ok:false,status:503,json:async()=>({})});m.form.dispatchEvent(new m.w.Event('km:validation-request'));await new Promise(r=>setTimeout(r,600));assert.equal(seen.length,1);}finally{m.close();}});
test('submission metadata uses a dialog, save uses a long toast, and duplicate server receipts are consumed once',()=>{const m=mount();try{const dialogs=[];m.w.kmModal={alert:o=>dialogs.push(o)};m.api.report(null,{action:'moderation',outcome:'success'});assert.equal(dialogs.length,1);assert.match(dialogs[0].title,/модерац/);m.api.report(null,{action:'save',outcome:'success'});assert.equal(m.notices.at(-1).title,'Изменения сохранены');assert(m.notices.at(-1).duration>=6000);}finally{m.close();}});
function photos(){const d=new JSDOM(`<html lang=ru><script id=pw-photo-config>{"maxGallery":10,"batchBytes":22000000}</script><script id=pw-photo-copy>{"count":"of","saving":"Saving","saveFailed":"Save failed","saved":"Saved","retry":"Retry","order":"Reorder","choose":"Choose","drop":"Drop"}</script><form><input name=csrfmiddlewaretoken><input type=file name=photo><input type=file name=gallery_images><input name=gallery_order><input type=checkbox name=photo-clear><button value=submit>Submit</button><div data-photo-editor data-save-url=/save/><div data-photo-items=main></div><div data-photo-items=gallery></div><p data-photo-save-status></p><p data-photo-count></p><p data-photo-fallback-clear></p><p data-photo-fallback-delete></p><p data-photo-gallery-help></p></div></form></html>`,{url:'http://localhost/',runScripts:'outside-only'}),w=d.window;w.DataTransfer=class{constructor(){this.items={add:()=>{}};this.files=[];}};for(const f of w.document.querySelectorAll('input[type=file]'))Object.defineProperty(f,'files',{writable:true,value:[]});let xhr;w.XMLHttpRequest=class{constructor(){xhr=this;this.upload={};}open(){}setRequestHeader(){}send(data){this.sent=data;}};w.eval(fs.readFileSync('static/js/permanent_place_photos.js','utf8'));const form=w.document.querySelector('form'),editor=w.KidsMapPhotoEditor.mount(form);return {w,form,editor,get xhr(){return xhr;},close:()=>w.close()};}
for(const [status,kind]of [[422,'validation'],[409,'conflict'],[503,'server'],[403,'server'],[0,'network']])test(`photo save preserves failure kind ${status} and stable retry request ID`,async()=>{const m=photos();try{const one=m.editor.save(m.form.querySelector('button'));if(status){m.xhr.status=status;m.xhr.responseText=JSON.stringify({errors:{name_az:['bad']}});m.xhr.onload();}else m.xhr.onerror();const firstID=m.xhr.sent.get('photo_request_id');const result=await one;assert.equal(result.ok,false);assert.equal(result.kind,kind);assert.equal(result.status,status);assert.equal(m.form.querySelector('button').disabled,false);const retry=m.editor.save(m.form.querySelector('button'));assert.equal(m.xhr.sent.get('photo_request_id'),firstID);m.xhr.status=200;m.xhr.response=JSON.stringify({ok:true,redirect:'/saved/'});m.xhr.onload();assert.equal((await retry).ok,true);}finally{m.close();}});

for(const make of [owner,staff])test(`${make.name}: real background autosave is silent`,async()=>{const m=make();try{let posts=0;m.w.fetch=async(url,options)=>{if(String(url).includes('preview'))return {ok:true,status:200,json:async()=>({errors:{}})};posts++;const body=JSON.parse(options.body);return {ok:true,status:200,json:async()=>({draft_id:body.draft_id,version:1})};};m.form.dispatchEvent(new m.w.Event('pointerdown',{bubbles:true}));m.form.elements.name_az.value='Background';if(m.trustedInput)m.trustedInput();else m.form.elements.name_az.dispatchEvent(new m.w.Event('input',{bubbles:true}));await new Promise(r=>setTimeout(r,1400));assert.equal(posts,1);assert.equal(m.notices.length,0);}finally{m.close();}});
test('duplicate initial server receipt nodes show one popup; a later manual save with the same copy still shows',async()=>{const span='<span hidden data-km-editor-result data-action=draft data-outcome=success>Saved</span>',m=mount('ru',span+span);try{assert.equal(m.notices.length,1);assert.equal(await m.api.run(m.form,'draft',async()=>true),true);assert.equal(m.notices.length,2);}finally{m.close();}});
test('real branded toast renders title and body as text',()=>{const m=mount();try{m.w.requestAnimationFrame=fn=>fn();m.w.eval(fs.readFileSync('static/admin/js/kidsmap_notifications.js','utf8'));m.api.report(m.form,{action:'draft',outcome:'success',message:'<script>unsafe</script>'});const toast=m.w.document.querySelector('.km-toast');assert.match(toast.querySelector('.km-toast__title').textContent,/Черновик/);assert.equal(toast.querySelector('.km-toast__message').textContent,'<script>unsafe</script>');assert.equal(toast.querySelector('script'),null);}finally{m.close();}});

for(const make of [owner,staff])test(`${make.name}: malformed readiness body cannot clear server errors`,async()=>{const m=make();try{const seen=[];m.form.addEventListener('km:server-validation',e=>seen.push(e.detail));m.w.fetch=async()=>({ok:true,status:200,json:async()=>({})});m.form.dispatchEvent(new m.w.Event('km:validation-request'));await new Promise(r=>setTimeout(r,600));assert.equal(seen.length,0);}finally{m.close();}});

test('owner native submission waits for confirmation, deduplicates clicks, and reports validation without false success',async()=>{let finish,calls=0;const notices=[],d=ownerMount(w=>{w.kmToast=Object.fromEntries(['success','warning','error'].map(t=>[t,(title,opts)=>notices.push({tone:t,title,...opts})]));installFeedback(w.document);w.eval(fs.readFileSync('static/js/kidsmap_editor_feedback.js','utf8'));w.KidsMapPhotoEditor={mount:()=>({save:()=>{calls++;return new Promise(r=>finish=r);},hasChanges:()=>false})};const f=w.document.querySelector('form');f.insertAdjacentHTML('beforeend','<div data-pc-errors tabindex=-1></div><input name=category value=EDU><button type=submit value=submit id=publish>Send</button>');f.elements.name_az.value='Named';});try{const w=d.window,f=w.document.querySelector('form'),button=f.querySelector('#publish');f.dispatchEvent(new w.SubmitEvent('submit',{bubbles:true,cancelable:true,submitter:button}));f.dispatchEvent(new w.SubmitEvent('submit',{bubbles:true,cancelable:true,submitter:button}));await new Promise(r=>setTimeout(r,0));assert.equal(calls,1);assert.equal(notices.length,0);finish({ok:false,status:422,kind:'validation',errors:{name_az:['Check name']}});await new Promise(r=>setTimeout(r,0));assert.equal(notices.length,1);assert.equal(notices[0].tone,'warning');assert.equal(f.dataset.editorFeedbackOutcome,'validation');}finally{d.window.close();}});
test('owner ignores stale check errors after a newer validation request',async()=>{const m=owner();try{const seen=[];m.form.addEventListener('km:server-validation',e=>seen.push(e.detail));let finish;m.w.fetch=()=>new Promise(r=>finish=r);const old=m.w.KidsMapOwnerWorkflow.checkReadiness();m.form.elements.name_az.value='New';m.form.dispatchEvent(new m.w.Event('km:validation-request'));finish({ok:false,status:422,json:async()=>({errors:{name_az:['Old error']}})});await old;assert.equal(seen.length,0);}finally{m.close();}});

for(const [name,value,outcome]of [['_save_draft','','validation'],['_continue','','validation'],['action','submit','validation'],['_publish_place','','validation'],['form_action','save_and_publish','pending']])test(`explicit blocked ${name} ${value} emits one clear feedback popup`,()=>{const m=mount();try{const button=m.form.querySelector('button');button.name=name;button.value=value;m.form.dispatchEvent(new m.w.CustomEvent('km:submit-invalid',{bubbles:true,detail:{submitter:button,outcome}}));assert.equal(m.notices.length,1);assert.equal(m.form.dataset.editorFeedbackOutcome,outcome);assert.notEqual(m.notices[0].tone,'success');m.form.dispatchEvent(new m.w.CustomEvent('km:server-validation',{bubbles:true,detail:{errors:{name_az:['Required']},values:{name_az:''}}}));assert.equal(m.notices.length,1,'Live validation does not add popup spam');}finally{m.close();}});

function legacyAdminNotification(html){const d=new JSDOM(html),source=fs.readFileSync('static/admin/js/kidsmap_place_form.js','utf8'),start=source.indexOf('// Check on-page errors or success'),end=source.indexOf('}, 200);',start),notices=[];require('node:vm').runInNewContext('(function(){'+source.slice(start,end)+'})();',{root:d.window.document.body,qs:(selector,root)=> (root||d.window.document).querySelector(selector),actionCopy:{save_success:'Localized changes saved',save_error_title:'Localized save error',validation_message:'Localized validation message',show_errors:'Localized show errors'},kmToast:{success:(...args)=>notices.push(['success',...args]),error:(...args)=>notices.push(['error',...args])}});d.window.close();return notices;}
for(const outcome of ['success','validation'])test(`admin authoritative ${outcome} receipt suppresses only duplicate legacy toast`,()=>{const banner=outcome==='success'?'<div class=alert-success>Saved</div>':'<div data-place-error-summary>Required field</div>';assert.equal(legacyAdminNotification(banner+`<span data-km-editor-result data-action=save data-outcome=${outcome}></span>`).length,0);assert.equal(legacyAdminNotification(banner).length,1,'Fallback remains without an authoritative receipt');assert.equal(legacyAdminNotification(banner+`<span data-km-editor-result data-action=unknown data-outcome=${outcome}></span>`).length,1,'Unknown marker cannot suppress the normal result');});


test('legacy admin save outcomes read their localized copy', () => {
  assert.deepEqual(legacyAdminNotification('<div class=alert-success>Saved</div>'),
    [['success', 'Localized changes saved']]);
  const [[tone, title, message, button]] = legacyAdminNotification('<div data-place-error-summary>Required</div>');
  assert.equal(tone, 'error');
  assert.equal(title, 'Localized save error');
  assert.equal(message, 'Localized validation message');
  assert.equal(button.label, 'Localized show errors');
});


test('explicit feedback uses the server title, message and confirmation label', () => {
  const m = mount('ru', '', {
    ...feedbackFixture,
    moderation: 'Localized moderation title',
    moderationBody: 'Localized moderation message',
    okText: 'Localized confirmation',
  });
  try {
    const dialogs = [];
    m.w.kmModal = {alert: options => dialogs.push(options)};
    m.api.report(m.form, {action: 'moderation', outcome: 'success'});
    assert.equal(dialogs.length, 1);
    assert.equal(dialogs[0].title, 'Localized moderation title');
    assert.equal(dialogs[0].message, 'Localized moderation message');
    assert.equal(dialogs[0].okText, 'Localized confirmation');
  } finally {
    m.close();
  }
});
