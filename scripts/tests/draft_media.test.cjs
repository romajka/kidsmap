const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs');
const {JSDOM}=require(process.env.KIDSMAP_JSDOM||'jsdom');
const {messages, installMessages} = require('./helpers/place_editor_interaction.cjs');
function setup(fail=false){
 const d=new JSDOM('<form><input name=csrfmiddlewaretoken value=csrf></form>',{url:'http://127.0.0.1:8898/',runScripts:'outside-only'}),w=d.window;
 const selected=[{id:'11111111-1111-4111-8111-111111111111',role:'main',order:0,file:new w.File(['a'],'a.webp',{type:'image/webp'})},{id:'22222222-2222-4222-8222-222222222222',role:'gallery',order:0,file:new w.File(['b'],'b.webp',{type:'image/webp'})}];
 const calls=[],versions=[];let current={draft_id:'d',version:1,media_manifest:[]};
 w.fetch=async(url,opt)=>{calls.push({url,method:opt.method,version:opt.body instanceof w.FormData?Number(opt.body.get('expected_version')):JSON.parse(opt.body).expected_version});
  if(fail&&calls.length===2)return{ok:false,status:503,json:async()=>({status:'unavailable'})};
  current={...current,version:current.version+1};if(opt.method==='POST')current.media_manifest=[...current.media_manifest,{id:opt.body.get('media_id'),role:'pending',order:0}];else current.media_manifest=JSON.parse(opt.body).items;
  return{ok:true,status:200,json:async()=>current};};
 const source='static/js/kidsmap_draft_media.js';assert(fs.existsSync(source),'private gallery persistence module exists');w.eval(fs.readFileSync(source,'utf8'));
 const editor={ready:async()=>{},blocking:()=>false,snapshotMedia:()=>selected,markDraftMedia(){}};
 const controller=w.KidsMapDraftMedia.mount(w.document.querySelector('form'),editor);
 return{d,controller,selected,calls,versions,current,getCurrent:()=>current};
}
test('gallery uses one increasing version chain and commits roles only after successful uploads',async()=>{const t=setup();try{const result=await t.controller.save(t.current,x=>t.versions.push(x.version));assert.deepEqual(t.calls.map(x=>x.method),['POST','POST','PUT']);assert.deepEqual(t.calls.map(x=>x.version),[1,2,3]);assert.deepEqual(t.versions,[2,3,4]);assert.equal(result.version,4);assert.equal(t.controller.hasPending(),false);await t.controller.save(result);assert.equal(t.calls.length,3,'unchanged uploads not duplicated');}finally{t.d.window.close();}});
test('failed upload preserves pending state and reports the last successful version for safe retry',async()=>{const t=setup(true);try{await assert.rejects(t.controller.save(t.current,x=>t.versions.push(x.version)));assert.deepEqual(t.versions,[2]);assert.equal(t.controller.hasPending(),true);assert.equal(t.selected.length,2);assert.equal(t.calls.some(x=>x.method==='PUT'),false);}finally{t.d.window.close();}});
test('retry resumes the failed media operation before committing the final selection',async()=>{const t=setup(true);try{await assert.rejects(t.controller.save(t.current));await t.controller.save(t.getCurrent());assert.deepEqual(t.calls.map(x=>x.method),['POST','POST','POST','PUT']);assert.deepEqual(t.calls.map(x=>x.version),[1,2,2,3]);assert.equal(t.controller.hasPending(),false);}finally{t.d.window.close();}});
function restoreSetup(copy=messages){const d=new JSDOM('<html lang=ru><form><input name=csrfmiddlewaretoken value=csrf></form></html>',{url:'http://127.0.0.1:8898/',runScripts:'outside-only'}),w=d.window;let rows=[];installMessages(w.document, copy);w.fetch=async()=>({ok:true,blob:async()=>new w.Blob(['image'],{type:'image/webp'})});w.eval(fs.readFileSync('static/js/kidsmap_draft_media.js','utf8'));const editor={snapshotMedia:()=>rows,restoreMedia:async(manifest,download)=>{rows=await Promise.all(manifest.map(async row=>({...row,file:await download(row)})));}},controller=w.KidsMapDraftMedia.mount(w.document.querySelector('form'),editor);return{d,w,controller,rows:()=>rows};}
test('interrupted replacement restores intended new main instead of previous committed main',async()=>{const t=restoreSetup();try{await t.controller.restore({draft_id:'d',fields:{_draft_media_selection:[{id:'new',role:'main',order:0}]},media_manifest:[{id:'old',role:'main',order:0,url:'/old'},{id:'new',role:'pending',desired_role:'main',desired_order:0,url:'/new'}]});assert.equal(t.rows().length,1);assert.equal(t.rows()[0].id,'new');assert.equal(t.controller.hasPending(),true);}finally{t.d.window.close();}});
test('unuploaded selection restores available photos and requires explicit acknowledgement',async()=>{const t=restoreSetup();try{await t.controller.restore({draft_id:'d',fields:{_draft_media_selection:[{id:'saved',role:'main',order:0},{id:'missing',role:'gallery',order:0}]},media_manifest:[{id:'saved',role:'main',order:0,url:'/saved'}]});assert.equal(t.rows().length,1);assert.equal(t.controller.hasPending(),true);await assert.rejects(t.controller.save({draft_id:'d'}),/confirmation/);assert.match(t.w.document.querySelector('[role=alert]').textContent,/не успела/);const event=new t.w.SubmitEvent('submit',{bubbles:true,cancelable:true});t.w.document.querySelector('form').dispatchEvent(event);assert(event.defaultPrevented);t.w.document.querySelector('[role=alert] button').click();assert.equal(t.w.document.querySelector('[role=alert]'),null);}finally{t.d.window.close();}});
test('legacy private single-photo draft is restored and queued for the new manifest',async()=>{const t=restoreSetup();try{await t.controller.restore({draft_id:'legacy',photo_saved:true,media_manifest:[]});assert.equal(t.rows().length,1);assert.equal(t.rows()[0].role,'main');assert.equal(t.rows()[0].url,'/api/drafts/legacy/photo/');assert.equal(t.controller.hasPending(),true);}finally{t.d.window.close();}});


test('media recovery shows the notice and action supplied by the server', async () => {
  const t = restoreSetup({...messages, recovery: {notice: 'One image needs uploading', keep: 'Keep saved photo'}});
  try {
    await t.controller.restore({
      draft_id: 'd',
      fields: {_draft_media_selection: [{id: 'missing', role: 'main', order: 0}]},
      media_manifest: [],
    });
    const alert = t.w.document.querySelector('[role=alert]');
    assert.equal(alert.querySelector('p').textContent, 'One image needs uploading');
    assert.equal(alert.querySelector('button').textContent, 'Keep saved photo');
  } finally {
    t.d.window.close();
  }
});
