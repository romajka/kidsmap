const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const {JSDOM}=require(process.env.KIDSMAP_JSDOM || '../../.tmp/phone-dom/node_modules/jsdom');
const source=fs.readFileSync('static/js/home_map.js','utf8');
const camera=fs.readFileSync('static/js/public_map_camera.js','utf8');
const phoneStyles=source.slice(source.indexOf('  function loadHomeMapPhoneStyles('), source.indexOf('  function renderPopupContent('));
const motion=fs.readFileSync('static/js/home_map_fx.js','utf8');
const paging=fs.readFileSync('static/js/map_paging.js','utf8');
const tick=()=>new Promise(resolve=>setImmediate(resolve));

test('initial map markers and venue members recover their SVGs', () => {
  const dom = new JSDOM('', { runScripts: 'outside-only' });
  const { window } = dom;
  const art = '<svg data-icon="art"></svg>';
  const music = '<svg data-icon="music"></svg>';
  const points = window.document.createElement('script');
  points.id = 'home-map-data';
  points.type = 'application/json';
  points.textContent = JSON.stringify([
    { id: 1, category_code: 'ART', category_icon_svg: 0, members: [
      { id: 1, category_code: 'ART' },
      { id: 2, category_code: 'MUSIC', category_icon_svg: 1 },
    ] },
    { id: 3, category_icon_svg: 0 },
    { id: 4, category_icon_svg: '' },
    { id: 5, category_icon_svg: 9 },
  ]);
  const icons = window.document.createElement('script');
  icons.id = 'home-map-data-icons';
  icons.type = 'application/json';
  icons.textContent = JSON.stringify([art, music]);
  window.document.body.append(points, icons);
  try {
    window.eval(source.slice(source.indexOf('  function parsePlaces('), source.indexOf('  function businessCount(')));
    const [venue, second, withoutIcon, missingIcon] = window.parsePlaces();
    assert.equal(venue.category_icon_svg, art);
    assert.equal(window.pointMembers(venue)[0].category_icon_svg, art);
    assert.equal(window.pointMembers(venue)[1].category_icon_svg, music);
    assert.equal(second.category_icon_svg, art);
    assert.equal(withoutIcon.category_icon_svg, '');
    assert.equal(missingIcon.category_icon_svg, '');
    icons.remove();
    points.textContent = JSON.stringify([{ id: 1, category_icon_svg: music }]);
    assert.equal(window.parsePlaces()[0].category_icon_svg, music);
  } finally {
    window.close();
  }
});

function member(id,name='Place '+id){return{id,name,url:'/ru/places/'+id+'/',image_url:'',price:'от 80 ₼ / месяц',age:'6–12 лет',category:'Sport',location:'Baku / Metro',content_language:'ru'};}
function point(id,members=[member(id)]){return{...members[0],key:'place:'+id,lat:40.4+id/10000,lng:49.8,members};}
function setup(points=[point(1)],{mobile=false,more=false,toolbar=false,googleSrc="",overlayCss="",loaderCss="",loaderSrc="",deferredCount=0,withPreview=false}={}){
 const dom=new JSDOM(`<html lang="ru"><body>
 <section id="home-map-section" data-home-map-explorer data-select-label="Показать на карте: {name}" data-details-label="Подробнее" data-list-label="Места" data-loading-label="Загрузка мест…" data-error-label="Не удалось обновить места" data-empty-label="Мест пока нет" data-guide-label="Выберите место в списке или на карте" data-selected-label="Выбрано: {name}">
 ${toolbar ? `<fieldset><input type="radio" name="mode" data-km-mode value="all" checked><input type="radio" name="mode" data-km-mode value="places"><input type="radio" name="mode" data-km-mode value="events"></fieldset>` : ''}
 <form data-home-map-filter-form data-home-map-controls>
 <input data-home-map-query type="search" name="q"><select name="category"><option value="">All</option><option value="ART">Art</option><option value="SPORT">Sport</option></select>
 ${toolbar ? `<div data-home-map-category-widget hidden><details data-home-map-categories>
 <summary><span data-home-map-category-icon></span><span data-home-map-category-label>Category</span></summary>
 <button type="button" data-home-map-category="" aria-pressed="true"><span data-category-icon></span><span data-category-label="All categories">All categories</span></button>
 <button type="button" data-home-map-category="ART" aria-pressed="false"><span data-category-icon>icon</span><span data-category-label="Art">Art — 2</span></button>
 <button type="button" data-home-map-category="SPORT" aria-pressed="false"><span data-category-icon></span><span data-category-label="Sport">Sport — 3</span></button>
 </details><button data-home-map-category-clear type="button" hidden>Clear category</button></div>
 <button type="button" data-home-filter-toggle aria-expanded="false"><span data-home-filter-badge hidden></span></button>
 <div id="home-map-extra-filters" hidden><select name="district"><option value="">All</option><option value="baku_yasamal">Yasamal</option></select>
 <input name="age_from" type="number" min="0" max="18"><input name="age_to" type="number" min="0" max="18">
 <button type="button" data-home-search-reset>Reset</button></div>` : ''}</form>
 <div class="home-explorer-tabs" role="tablist"><button data-home-explorer-tab="map" id="map-tab" role="tab" aria-selected="true">Карта</button><button data-home-explorer-tab="list" id="list-tab" role="tab" aria-selected="false">Список</button></div>
 <p data-home-explorer-status role="status"></p><div data-home-explorer-list><ol data-home-map-list></ol><div data-home-explorer-empty hidden><img src="/static/img/mappy/mappy-empty.webp" alt=""><p>Мест пока нет</p></div></div>
 <div data-home-explorer-map>${withPreview?'<div data-home-map-preview><p data-home-map-loading="Загружаем карту…"></p><p class="home-map-preview-status" hidden>Карта временно недоступна.</p>':''}<div id="home-map" data-map-endpoint="/api/map/points/" ${deferredCount?'data-home-map-deferred':''} data-details-label="Подробнее" data-empty-label="Мест пока нет"></div>${withPreview?'</div>':''}<p id="home-map-note" hidden></p></div>
 <div data-home-map-guide><p data-home-map-guide-text></p></div>
 <div data-map-pagination="home" data-map-endpoint="/api/map/points/" data-shown-label="{shown} / {total}" data-loading-label="Загрузка" data-error-label="Не удалось загрузить места" data-more-label="Ещё" data-retry-label="Повторить"><p data-map-status></p><button data-map-more></button></div></section>
 ${deferredCount?'':`<script type="application/json" id="home-map-data">${JSON.stringify(points)}</script>`}<script type="application/json" id="home-map-page">${JSON.stringify({count:deferredCount || points.reduce((n,p)=>n+p.members.length,0),has_more:more,next_cursor:more?1:null})}</script></body></html>`,{url:'https://kidsmap.example/ru/',runScripts:'outside-only',pretendToBeVisual:true});
 const w=dom.window, requests=[], observers=[];w.HTMLElement.prototype.scrollIntoView=function(){this.dataset.scrolled='1';};
 w.matchMedia=query=>({matches:query.includes('max-width')?mobile:false,addEventListener(){},removeEventListener(){}});
 w.IntersectionObserver=class{
   constructor(callback){this.callback=callback;}
   observe(target){this.target=target;observers.push(this);}
   disconnect(){this.disconnected=true;}
 };
 if(googleSrc || overlayCss || loaderCss || loaderSrc){
   const config=w.document.createElement('script');
   config.dataset.homeMapGoogleSrc=googleSrc;
   config.dataset.homeMapOverlayCss=overlayCss;
   config.dataset.homeMapLoaderCss=loaderCss;
   config.dataset.homeMapLoaderSrc=loaderSrc;
   Object.defineProperty(w.document,'currentScript',{get:()=>config});
 }
 if(googleSrc){
   const legacy=w.document.createElement('link');legacy.id='home-map-sdk';legacy.href=googleSrc;
   w.document.head.append(legacy);
 }
 if(overlayCss){
   w.document.head.insertAdjacentHTML('afterbegin', '<link id="home-map-base-styles" rel="stylesheet" href="/base.css"><link rel="stylesheet" href="/overrides.css">');
 }
 w.setTimeout=()=>1;w.clearTimeout=()=>{};
 w.fetch=(url,options)=>new Promise((resolve,reject)=>requests.push({url,options,resolve,reject}));
 w.eval(paging);w.eval(source);
 return{dom,w,d:w.document,requests,observers,close(){w.close();}};
}

test('a deferred homepage requests the newest map data and can retry before the provider loads', async () => {
 const t = setup([], {mobile:true, deferredCount:105});
 try {
  const explorer = t.d.querySelector('[data-home-map-explorer]');
  const retry = t.d.querySelector('[data-map-more]');
  assert.equal(explorer.dataset.explorerStatus, 'loading');
  assert.equal(t.requests.length, 1);
  const params = new URL(t.requests[0].url, t.w.location.href).searchParams;
  assert.equal(params.get('map_order'), 'newest');
  assert.equal(params.get('compact'), 'icons');
  t.requests[0].resolve({ok:false});
  await tick();
  assert.equal(explorer.dataset.explorerStatus, 'error');
  assert.equal(retry.hidden, false);
  retry.click();
  assert.equal(t.requests.length, 2);
  t.requests[1].resolve({ok:true,json:async()=>({points:[point(3),point(2)], count:2, has_more:false, next_cursor:null})});
  await tick();
  assert.equal(explorer.dataset.explorerStatus, 'ready');
  assert.deepEqual([...t.d.querySelectorAll('[data-home-map-member-id]')].map(node=>node.dataset.homeMapMemberId), ['3','2']);
  assert.equal(retry.hidden, true);
 } finally { t.close(); }
});
test('advanced filters wait for their stylesheet and can cancel a pending open', async () => {
 const t = setup(undefined, {toolbar:true});
 try {
  const toggle = t.d.querySelector('[data-home-filter-toggle]');
  const panel = t.d.getElementById('home-map-extra-filters');
  t.d.head.insertAdjacentHTML('beforeend', '<template data-home-filter-styles><link rel="stylesheet" href="/filters.css"></template><link id="native-fields" rel="stylesheet" href="/fields.css">');
  t.w.eval(fs.readFileSync('static/js/lazy_sections.js', 'utf8'));
  const stylesheet = () => t.d.querySelector('link[href="/filters.css"]');
  assert.equal(stylesheet(), null);
  toggle.click();
  assert.equal(panel.hidden, true);
  assert.equal(toggle.getAttribute('aria-expanded'), 'false');
  assert.equal(toggle.getAttribute('aria-busy'), 'true');
  assert.equal(stylesheet()?.nextElementSibling.id, 'native-fields');

  toggle.dispatchEvent(new t.w.KeyboardEvent('keydown', {key:'Escape', bubbles:true, cancelable:true}));
  assert.equal(toggle.hasAttribute('aria-busy'), false);
  assert.equal(t.d.activeElement, toggle);
  stylesheet().dispatchEvent(new t.w.Event('error'));
  await tick();
  assert.equal(panel.hidden, true);
  assert.equal(stylesheet(), null);

  toggle.click();
  assert.equal(panel.hidden, true);
  stylesheet().dispatchEvent(new t.w.Event('error'));
  await tick();
  assert.equal(panel.hidden, false);
  assert.equal(toggle.getAttribute('aria-expanded'), 'true');
  assert.equal(toggle.hasAttribute('aria-busy'), false);
  toggle.click();

  toggle.click();
  const pending = stylesheet();
  toggle.click();
  toggle.click();
  assert.equal(stylesheet(), pending);
  pending.dispatchEvent(new t.w.Event('load'));
  await tick();
  assert.equal(panel.hidden, false);
 } finally {
  t.close();
 }
});
test('interactive map styles start with the provider and precede later CSS overrides', async () => {
 const googleSrc = 'https://maps.example/sdk.js';
 const overlayCss = '/static/home-map-overlays.css';
 const t = setup(undefined, {googleSrc, overlayCss});
 try {
  const provider = t.observers.find(observer => observer.target.id === 'home-map');
  const overlay = () => t.d.querySelector('link[href="' + overlayCss + '"]');
  const sdk = () => t.d.querySelector('script[src="' + googleSrc + '"]');
  provider.callback([{intersectionRatio:0.1}]);
  assert.equal(overlay(), null);
  assert.equal(sdk(), null);
  provider.callback([{intersectionRatio:0.25}]);
  assert.equal(overlay()?.previousElementSibling.id, 'home-map-base-styles');
  assert.equal(overlay()?.nextElementSibling.getAttribute('href'), '/overrides.css');
  assert.ok(sdk());
  overlay().dispatchEvent(new t.w.Event('error'));
  await tick();
  provider.callback([{intersectionRatio:0.9}]);
  assert.equal(t.d.querySelectorAll('link[href="' + overlayCss + '"]').length, 1);
 } finally { t.close(); }
});
test('map animation is optional and waits for its own stylesheet', async () => {
 const googleSrc = 'https://maps.example/sdk.js';
 const loaderCss = '/static/home-map-loader.css';
 const loaderSrc = '/static/home-map-loader.js';
 for (const outcome of ['load', 'error', 'live']) {
  const t = setup(undefined, {googleSrc, loaderCss, loaderSrc, withPreview:true});
  try {
   const preview = t.d.querySelector('[data-home-map-preview]');
   const observer = t.observers.find(observer => observer.target === preview);
   const stylesheet = () => t.d.querySelector('link[href="' + loaderCss + '"]');
   const loader = () => t.d.querySelector('script[src="' + loaderSrc + '"]');
   observer.callback([{intersectionRatio:0.1}]);
   assert.equal(stylesheet(), null);
   assert.equal(loader(), null);
   observer.callback([{intersectionRatio:0.25}]);
   assert.ok(t.d.querySelector('script[src="' + googleSrc + '"]'), 'the provider starts without waiting for animation');
   assert.ok(stylesheet());
   assert.equal(loader(), null);
   if (outcome === 'live') preview.classList.add('is-live');
   stylesheet().dispatchEvent(new t.w.Event(outcome === 'error' ? 'error' : 'load'));
   await tick();
   assert.equal(Boolean(loader()), outcome === 'load', outcome);
   observer.callback([{intersectionRatio:0.9}]);
   assert.equal(t.d.querySelectorAll('link[href="' + loaderCss + '"]').length, 1);
  } finally { t.close(); }
 }
});

test('the motion controls wait for the overlay stylesheet and stay hidden when it fails', async () => {
 const overlayCss = '/static/home-map-overlays.css';
 for (const loaded of [true, false]) {
  const t = setup(undefined, {overlayCss});
  try {
   t.d.querySelector('[data-home-explorer-map]').className = 'home-map-container';
   t.d.querySelector('[data-home-explorer-list]').className = 'home-explorer-workspace';
   t.w.HTMLDialogElement.prototype.showModal = function () { this.open = true; };
   t.w.eval(motion);
   const expand = () => t.d.querySelector('.kmfx-expand');
   assert.equal(expand(), null);
   if (loaded) t.d.getElementById('list-tab').focus();
   else t.observers.find(observer => observer.target.id === 'home-map').callback([{intersectionRatio:0.25}]);
   const css = t.d.querySelector('link[href="' + overlayCss + '"]');
   css.dispatchEvent(new t.w.Event(loaded ? 'load' : 'error'));
   await tick();
   assert.equal(Boolean(expand()), loaded);
   if (loaded) {
    const close = t.d.querySelector('.kmfx-close');
    assert.equal(close.autofocus, false);
    expand().click();
    assert.equal(close.autofocus, true);
   }
  } finally { t.close(); }
 }
});
test('advanced filters stay open while editing and dismiss without clearing selections', () => {
 const t=setup(undefined,{toolbar:true});
 try {
  const toggle=t.d.querySelector('[data-home-filter-toggle]');
  const panel=t.d.querySelector('#home-map-extra-filters');
  const age=panel.querySelector('[name="age_from"]');
  const map=t.d.querySelector('#home-map');
  toggle.click();
  assert.equal(toggle.getAttribute('aria-expanded'),'true');
  age.dispatchEvent(new t.w.MouseEvent('pointerdown',{bubbles:true}));
  age.value='6';
  age.dispatchEvent(new t.w.Event('change'));
  assert.equal(panel.hidden,false);

  map.dispatchEvent(new t.w.MouseEvent('pointerdown',{bubbles:true}));
  assert.equal(panel.hidden,true);
  assert.equal(toggle.getAttribute('aria-expanded'),'false');
  assert.equal(age.value,'6');
  assert.equal(t.requests.length,1);

  toggle.focus();
  toggle.click();
  toggle.dispatchEvent(new t.w.KeyboardEvent('keydown',{key:'Escape',bubbles:true,cancelable:true}));
  assert.equal(panel.hidden,true);
  assert.equal(t.d.activeElement,toggle);

  toggle.click();
  age.focus();
  t.d.querySelector('[data-home-map-query]').focus();
  assert.equal(panel.hidden,true);
 } finally { t.close(); }
});
test('the single map form submits a combined query, category, district and age in place', () => {
 const t=setup(undefined,{toolbar:true});
 try {
  const form=t.d.querySelector('[data-home-map-filter-form]');
  assert.equal(t.d.querySelectorAll('#home-map-section input[type="search"]').length,1);
  form.elements.q.value='Drawing';
  form.elements.category.value='ART';
  form.elements.district.value='baku_yasamal';
  form.elements.age_from.value='0';
  form.elements.age_to.value='12';
  form.dispatchEvent(new t.w.Event('submit',{cancelable:true}));
  assert.equal(t.requests.length,1);
  const params=new URL(t.requests[0].url,'https://kidsmap.example').searchParams;
  assert.equal(params.get('q'),'Drawing');
  assert.equal(params.get('category'),'ART');
  assert.equal(params.get('district'),'baku_yasamal');
  assert.equal(params.get('age_from'),'0');
  assert.equal(params.get('age_to'),'12');
  assert.equal(t.d.querySelector('[data-home-map-category-label]').textContent,'Art');
  assert.equal(t.d.querySelector('[data-home-filter-badge]').textContent,'2');
  assert.equal(t.d.querySelector('#home-map-section').dataset.scrolled,undefined);
  assert.equal(t.d.querySelector('[data-km-mode]:checked').value,'places');
  t.d.querySelector('[data-home-search-reset]').click();
  const cleared=new URL(t.requests[1].url,'https://kidsmap.example').searchParams;
  for (const name of ['q','category','district','age_from','age_to']) assert.equal(cleared.get(name),'');
  assert.equal(t.d.querySelector('[data-home-filter-badge]').hidden,true);
 } finally { t.close(); }
});
test('map category uses the current query and survives the events mode', () => {
 const t=setup(undefined,{toolbar:true});
 try {
  const form=t.d.querySelector('[data-home-map-filter-form]');
  form.elements.q.value='Drawing';
  t.d.querySelector('[data-home-map-category="ART"]').click();
  assert.equal(t.requests.length,1);
  const params=new URL(t.requests[0].url,'https://kidsmap.example').searchParams;
  assert.equal(params.get('category'),'ART');
  assert.equal(params.get('q'),'Drawing');
  assert.equal(form.elements.category.value,'ART');
  assert.equal(t.d.querySelector('[data-home-map-category-label]').textContent,'Art');
  assert.equal(t.d.querySelector('#home-map-section').dataset.scrolled,undefined);
  t.d.querySelector('[data-km-mode][value="events"]').click();
  assert.equal(t.d.querySelector('[data-home-map-controls]').hidden,true);
  t.d.querySelector('[data-km-mode][value="places"]').click();
  assert.equal(t.d.querySelector('[data-home-map-controls]').hidden,false);
  assert.equal(t.d.querySelector('[data-home-map-category-label]').textContent,'Art');
  t.d.querySelector('[data-home-map-category-clear]').click();
  assert.equal(form.elements.category.value,'');
  assert.equal(t.requests.length,2);
  assert.equal(t.requests[0].options.signal.aborted,true);
 } finally { t.close(); }
});
test('the map SDK waits until the map frame is visible and starts only once',()=>{
 const googleSrc='https://maps.example.test/sdk.js';
 const t=setup(undefined,{googleSrc});
 try{
  const sdk=()=>t.d.querySelectorAll(`script[src="${googleSrc}"]`);
  assert.equal(sdk().length,0);
  const viewport=t.observers.find(item=>item.target.id==='home-map');
  assert.ok(viewport);
  viewport.callback([{intersectionRatio:0.2}]);
  assert.equal(sdk().length,0);
  viewport.callback([{intersectionRatio:0.3}]);
  assert.equal(sdk().length,1);
  assert.ok(viewport.disconnected);
  t.d.querySelector('[data-home-explorer-tab="map"]').click();
  assert.equal(sdk().length,1);
 }finally{t.close();}
});

test('a pending map provider keeps the homepage loading past seven seconds', () => {
 const googleSrc = 'https://maps.example.test/sdk.js';
 const t = setup(undefined, {googleSrc, withPreview: true});
 try {
  const timers = [];
  t.w.setTimeout = (callback, delay) => timers.push({callback, delay});
  const preview = t.d.querySelector('[data-home-map-preview]');
  t.observers.find(observer => observer.target === preview).callback([{intersectionRatio: 1}]);
  for (const timer of timers.filter(timer => timer.delay <= 11000).sort((a, b) => a.delay - b.delay)) {
   timer.callback();
  }
  assert.equal(preview.dataset.kmLoadStage, 'sdk');
  assert.equal(preview.dataset.mapUnavailable, undefined);
  assert.equal(preview.querySelector('.home-map-preview-status').hidden, true);
  assert.equal(preview.querySelector('[data-home-map-loading]').textContent, 'Загружаем карту…');
 } finally {t.close();}
});

test('a failed provider request shows the unavailable state and clears the loading message', async () => {
 const googleSrc = 'https://maps.example.test/sdk.js';
 const t = setup(undefined, {googleSrc, withPreview: true});
 try {
  t.w.setTimeout = (callback, delay) => {if (delay === 200) callback();};
  const preview = t.d.querySelector('[data-home-map-preview]');
  t.observers.find(observer => observer.target === preview).callback([{intersectionRatio: 1}]);
  t.d.querySelector(`script[src="${googleSrc}"]`).dispatchEvent(new t.w.Event('error'));
  await tick();
  assert.equal(preview.dataset.mapUnavailable, '1');
  assert.equal(preview.querySelector('.home-map-preview-status').hidden, false);
  assert.equal(preview.querySelector('[data-home-map-loading]').textContent, '');
 } finally {t.close();}
});

test('a provider callback without a usable map API shows the unavailable state', async () => {
 const t = setup(undefined, {googleSrc: 'https://maps.example.test/sdk.js', withPreview: true});
 try {
  const preview = t.d.querySelector('[data-home-map-preview]');
  t.observers.find(observer => observer.target === preview).callback([{intersectionRatio: 1}]);
  t.w.markerClusterer = {};
  await t.w.kidsMapHomeMapGoogleLoaded();
  assert.equal(preview.dataset.mapUnavailable, '1');
  assert.equal(preview.querySelector('.home-map-preview-status').hidden, false);
 } finally {t.close();}
});

test('keyboard selection starts the map SDK without waiting for the observer',()=>{
 const googleSrc='https://maps.example.test/sdk.js';
 const t=setup(undefined,{mobile:true,googleSrc});
 try{
  assert.equal(t.d.querySelectorAll(`script[src="${googleSrc}"]`).length,0);
  const list=t.d.querySelector('[data-home-explorer-tab="list"]');
  list.click();
  list.dispatchEvent(new t.w.KeyboardEvent('keydown',{key:'Home',bubbles:true}));
  assert.equal(t.d.querySelectorAll(`script[src="${googleSrc}"]`).length,1);
 }finally{t.close();}
});

test('list uses every actual member once, including shared-venue members and backend labels',()=>{
 const t=setup([point(1,[member(1),member(2)]),point(3)]);
 assert.equal(t.d.querySelectorAll('[data-home-map-list] li').length,3);
 assert.match(t.d.querySelector('[data-home-map-list]').textContent,/от 80 ₼ \/ месяц/);
 assert.match(t.d.querySelector('[data-home-map-list]').textContent,/6–12 лет/);
 assert.equal(t.d.querySelectorAll('[data-home-map-list] img').length,0,'no invented thumbnail');t.close();
});
test('list orders by publication date even when a recently published draft has an older id',()=>{
 const old=member(50), recent=member(3); old.publication_date='2026-10-01T00:00:00Z'; recent.publication_date='2026-10-30T00:00:00Z';
 const t=setup([point(50,[old]),point(3,[recent])]);
 assert.deepEqual([...t.d.querySelectorAll('[data-home-map-member-id]')].map(x=>x.dataset.homeMapMemberId),['3','50']); t.close();
});
test('all loaded places stay available on the map while the list reveals ten at a time',()=>{
 const t=setup(Array.from({length:25},(_,i)=>point(i+1)));
 const list=t.d.querySelector('[data-home-map-list]');
 assert.equal(list.querySelectorAll('li').length,10);
 Object.defineProperties(list,{scrollHeight:{value:1000},clientHeight:{value:400},scrollTop:{value:550,writable:true}});
 list.dispatchEvent(new t.w.Event('scroll'));
 assert.equal(list.querySelectorAll('li').length,20);
 t.close();
});
test('scrolling reveals only list cards without requesting or redrawing map data',()=>{
 const t=setup(Array.from({length:25},(_,i)=>point(i+1)));
 assert.equal(t.requests.length,0);
 const list=t.d.querySelector('[data-home-map-list]');
 Object.defineProperties(list,{scrollHeight:{value:1000},clientHeight:{value:400},scrollTop:{value:550,writable:true}});
 list.dispatchEvent(new t.w.Event('scroll'));
 assert.equal(t.requests.length,0);
 assert.equal(t.d.querySelectorAll('[data-home-map-list] li').length,20);
 list.dispatchEvent(new t.w.Event('scroll')); assert.equal(t.requests.length,0); t.close();
});
test('payload names are text and unsafe image/detail URLs are rejected',()=>{
 const bad=member(7,'<img src=x onerror=alert(1)>');bad.url='javascript:alert(1)';bad.image_url='data:image/svg+xml,<svg onload=alert(1)>';
 const t=setup([point(7,[bad])]);const list=t.d.querySelector('[data-home-map-list]');
 assert.ok(list.textContent.includes(bad.name));assert.equal(list.querySelectorAll('img,a').length,0);assert.equal(list.querySelectorAll('[onerror],[onload]').length,0);t.close();
});
test('selecting a member in the mobile list reveals its map panel before the provider is ready',()=>{
 const t=setup([point(1,[member(1),member(2)])],{mobile:true});
 t.d.querySelector('[data-home-explorer-tab="list"]').click();
 const panel=t.d.querySelector('[data-home-explorer-map]');
 assert.equal(panel.hidden,true);
 const selected=t.d.querySelector('[data-home-map-member-id="2"]');selected.click();
 assert.equal(selected.getAttribute('aria-pressed'),'true');
 assert.equal(t.d.querySelector('[data-home-map-member-id="1"]').getAttribute('aria-pressed'),'false');
 assert.equal(panel.hidden,false);t.close();
});
test('mobile map/list tabs use roving focus and remain operable without a provider',()=>{
 const t=setup(undefined,{mobile:true});const map=t.d.querySelector('[data-home-explorer-tab="map"]'),list=t.d.querySelector('[data-home-explorer-tab="list"]');map.focus();map.dispatchEvent(new t.w.KeyboardEvent('keydown',{key:'ArrowRight',bubbles:true}));
 assert.equal(t.d.activeElement,list);assert.equal(list.getAttribute('aria-selected'),'true');assert.equal(list.tabIndex,0);assert.equal(map.tabIndex,-1);assert.equal(t.d.querySelector('[data-home-explorer-list]').hidden,false);
 list.dispatchEvent(new t.w.KeyboardEvent('keydown',{key:'Home',bubbles:true}));assert.equal(t.d.activeElement,map);assert.equal(map.getAttribute('aria-selected'),'true');t.close();
});
test('pagination appends and merges real venue members without duplicate cards',async()=>{
 const t=setup([point(1)],{more:true});t.d.querySelector('[data-map-more]').click();assert.equal(t.requests.length,1);
 t.requests[0].resolve({ok:true,json:async()=>({points:[point(1,[member(1),member(2)])],count:2,has_more:false,next_cursor:null})});await tick();
 assert.equal(t.d.querySelectorAll('[data-home-map-list] li').length,2);t.close();
});
test('new filter response wins over a late response and updates map/list together',async()=>{
 const t=setup();const select=t.d.querySelector('select');select.value='ART';select.dispatchEvent(new t.w.Event('change'));select.value='SPORT';select.dispatchEvent(new t.w.Event('change'));assert.equal(t.requests.length,2);assert.equal(t.requests[0].options.signal.aborted,true);
 t.requests[1].resolve({ok:true,json:async()=>({points:[point(9)],count:1,has_more:false})});await tick();t.requests[0].resolve({ok:true,json:async()=>({points:[point(8)],count:1,has_more:false})});await tick();
 assert.ok(t.d.querySelector('[data-home-map-member-id="9"]'));assert.equal(t.d.querySelector('[data-home-map-member-id="8"]'),null);t.close();
});
test('empty server results show explicit empty state and failed refresh reports error',async()=>{
 const t=setup();const select=t.d.querySelector('select');select.dispatchEvent(new t.w.Event('change'));t.requests[0].resolve({ok:true,json:async()=>({points:[],count:0,has_more:false})});await tick();
 assert.equal(t.d.querySelector('[data-home-explorer-empty]').hidden,false);assert.equal(t.d.querySelectorAll('[data-home-map-list] li').length,0);
 select.dispatchEvent(new t.w.Event('change'));t.requests[1].reject(new Error('offline'));await tick();assert.match(t.d.querySelector('[data-home-explorer-status]').textContent,/Не удалось/);t.close();
});

test('loading disables stale list selections and restores them after a failed request',async()=>{
 const t=setup();t.d.querySelector('select').dispatchEvent(new t.w.Event('change'));await tick();
 assert.equal(t.d.querySelector('[data-home-map-member-id="1"]').disabled,true);
 t.requests[0].reject(new Error('offline'));await tick();assert.equal(t.d.querySelector('[data-home-map-member-id="1"]').disabled,false);t.close();
});
function providerHelpers(reduced=false){
 const vm=require('node:vm');const ctx={window:{matchMedia:()=>({matches:reduced})}};vm.createContext(ctx);
 const start=source.indexOf('  function revealHomeLeafletMarker('),end=source.indexOf('  function safeHomeMapUrl(');
 if(start>=0)vm.runInContext(source.slice(start,end),ctx);return ctx;
}
test('cluster reveal waits for visibility and ignores an obsolete selection callback',()=>{
 const ctx=providerHelpers(),callbacks=[],opened=[];let current=1;
 const group={zoomToShowLayer:(_marker,done)=>callbacks.push(done)},map={},first={marker:{id:1},place:{lat:40,lng:49}},second={marker:{id:2},place:{lat:40,lng:49}};
 ctx.revealHomeLeafletMarker(group,map,first,()=>current===1,()=>opened.push(1));assert.deepEqual(opened,[]);
 current=2;ctx.revealHomeLeafletMarker(group,map,second,()=>current===2,()=>opened.push(2));callbacks[1]();callbacks[0]();assert.deepEqual(opened,[2]);
});
test('reduced-motion direct marker reveal does not animate the camera',()=>{
 const ctx=providerHelpers(true),moves=[];let opened=0;
 ctx.revealHomeLeafletMarker({}, {setView:(_center,_zoom,options)=>moves.push(options.animate)}, {marker:{},place:{lat:40,lng:49}},()=>true,()=>opened++);
 assert.deepEqual(moves,[false]);assert.equal(opened,1);
});

test('Leaflet selected marker highlight is cleared without changing keyboard semantics',()=>{
 const ctx=providerHelpers(),dom=new JSDOM('<div role="button" tabindex="0" aria-label="A place"></div>');
 const element=dom.window.document.querySelector('div'),marker={getElement:()=>element};
 ctx.setHomeLeafletMarkerSelected(marker,true);assert.equal(element.classList.contains('is-home-map-selected'),true);assert.equal(element.getAttribute('aria-expanded'),'true');
 ctx.setHomeLeafletMarkerSelected(marker,false);assert.equal(element.classList.contains('is-home-map-selected'),false);assert.equal(element.getAttribute('aria-expanded'),'false');
 assert.equal(element.tabIndex,0);assert.equal(element.getAttribute('aria-label'),'A place');assert.doesNotThrow(()=>ctx.setHomeLeafletMarkerSelected({getElement:()=>null},false));dom.window.close();
});
test('exact matched group ages are displayed verbatim without substituting broad place age',()=>{
 const exact=member(12);exact.age='';exact.matched_offers=[{name:'Математика',groups:[{name:'Младшая группа',age:'4–6'}]}];const t=setup([point(12,[exact])]);
 const label=t.d.querySelector('.home-explorer-matched-group');assert.ok(label);assert.equal(label.textContent,'Математика · Младшая группа · 4–6');assert.equal(t.d.querySelector('.home-explorer-age'),null);t.close();
});

// Exercise the actual Leaflet mounting branch; the provider model deliberately
// implements only its public marker/popup/cluster lifecycle (no external SDK).
function leafletLifecycle(initial=[point(1)],size={width:340,height:430}){
 const vm=require('node:vm'),dom=new JSDOM('<div data-home-map-preview><div id="map" inert></div><p class="home-map-preview-status" hidden></p></div><p id="note"></p>');
 const d=dom.window.document,maps=[],markers=[],frames=[],viewports=[],countryFits=[];let selected=1;
 function events(target={}){const handlers={};return Object.assign(target,{on(names,fn){names.split(' ').forEach(name=>(handlers[name]||=[]).push(fn));return this;},off(name,fn){handlers[name]=(handlers[name]||[]).filter(item=>item!==fn);return this;},fire(name,event={}){(handlers[name]||[]).forEach(fn=>fn(event));}});}
 const map=events({popup:null,addLayer(){},removeLayer(){},invalidateSize(){this.invalidations=(this.invalidations||0)+1;},setView(){},fitBounds(bounds){countryFits.push(JSON.parse(JSON.stringify(bounds)));},getBounds:()=>({getSouthWest:()=>({lat:40,lng:49}),getNorthEast:()=>({lat:41,lng:50})}),closePopup(){const previous=this.popup;this.popup=null;if(previous)previous.fire('popupclose');}});maps.push(map);
 const group=events({layers:[],clearLayers(){map.closePopup();this.layers=[];},addLayers(items){this.layers.push(...items);items.forEach(marker=>marker.fire('add'));},addLayer(marker){this.addLayers([marker]);},hasLayer(marker){return this.layers.includes(marker);},refreshClusters(){},zoomToShowLayer(_marker,done){done();}});
 const L={map:()=>map,markerClusterGroup:()=>group,divIcon:value=>value,marker(_position,options){const element=d.createElement('div');element.tabIndex=0;const marker=events({options,getElement:()=>element,bindPopup(content,options){this.content=content;this.popup={options:{autoPan:true,...options}};return this;},getPopup(){return this.popup;},isPopupOpen(){return map.popup===this;},openPopup(){this.autoPanDuringOpen=this.popup.options.autoPan;map.closePopup();map.popup=this;this.fire('popupopen');return this;}});markers.push(marker);return marker;},latLngBounds:()=>({extend(){},isValid:()=>true})};
 const ctx={window:{L,matchMedia:()=>({matches:false}),requestAnimationFrame:fn=>frames.push(fn),setTimeout:()=>1,clearTimeout(){}},L,document:d,SCRIPT_CONFIG:{},createHomeBasemapLayer:()=>events({addTo(){}}),hasValidCoordinates:p=>Number.isFinite(p.lat)&&Number.isFinite(p.lng),buildDynamicMarkerSvg:()=>'',renderPopupContent:p=>p.name,pointMembers:p=>p.members||[p],getFilterState:()=>({}),hasActiveFilters:()=>false,businessCount:points=>points.reduce((sum,p)=>sum+p.members.length,0),updateLiveCount(){},setMapNote(){},bindFilterListeners(){},serverFilterUpdater:()=>()=>{},scrollToMap(){},homePaging:{viewport:bounds=>viewports.push(bounds)},homeExplorer:{selectPoint(p){if(!(p.members||[p]).some(m=>m.id===selected))selected=(p.members||[p])[0].id;},getSelectedMemberId:()=>selected,selectMember(id){selected=id;},clearSelection(){selected=null;}},homeSelectionGeneration:0,pendingFocusPlaceId:null,activeMapFocusHandler:null};
 ctx.CustomEvent = dom.window.CustomEvent;
 vm.createContext(ctx);
 vm.runInContext(camera, ctx);
 vm.runInContext(phoneStyles, ctx);
 vm.runInContext(source.slice(source.indexOf('  function announceHomeMap('), source.indexOf('  function mountGoogleMap(')), ctx);
 vm.runInContext(source.slice(source.indexOf('  function mountLeafletMap('), source.indexOf('  function safeHomeMapUrl(')), ctx);
 const state={mapEl:d.getElementById('map'),mapNoteEl:d.getElementById('note'),places:initial};Object.defineProperties(state.mapEl,{clientWidth:{value:size.width},clientHeight:{value:size.height}});assert.equal(ctx.mountLeafletMap(state),true);
 return{ctx,state,map,group,markers,viewports,countryFits,get selected(){return selected;},select(id){selected=id;ctx.activeMapFocusHandler(id);},close(){dom.window.close();}};
}
test('late event pins join Leaflet without closing the current place popup or reframing the map', () => {
  const t = leafletLifecycle();
  try {
    t.state.applyPage([point(1)], {append: true});
    t.select(1);
    const popup = t.map.popup;
    assert.ok(popup);
    const frameCount = t.countryFits.length;
    const eventMarker = {fire() {}};
    const mapEl = t.state.mapEl;
    mapEl.__kmEventLayer = {visibleMarkers: places => {
      assert.equal(places[0], popup);
      return [eventMarker];
    }};
    mapEl.dispatchEvent(new mapEl.ownerDocument.defaultView.Event('kidsmap:events-ready'));
    assert.ok(t.group.hasLayer(eventMarker));
    assert.equal(t.map.popup, popup);
    assert.equal(t.countryFits.length, frameCount);
  } finally {
    t.close();
  }
});
test('late viewport results retain an open Leaflet popup for the same selected member',async()=>{
 const t=leafletLifecycle();t.select(1);assert.ok(t.map.popup);await tick();
 t.state.applyPage([point(1)],{bounds:{south:40,west:49,north:41,east:50}});
 assert.ok(t.map.popup,'viewport refresh must not discard the open popup');assert.equal(t.map.popup.options.title,'Place 1');assert.equal(t.map.popup.getElement().getAttribute('aria-expanded'),'true');assert.equal(t.map.popup.autoPanDuringOpen,true,'native bounded auto-pan keeps restored edge popups reachable');assert.equal(t.map.popup.getPopup().options.autoPan,true,'future user opens retain native auto-pan');
 t.state.applyPage([point(1),point(2)],{append:true,bounds:null});assert.ok(t.map.popup,'pagination retains the selected popup');t.close();
});
test('filter reset, result removal and explicit close do not resurrect Leaflet popups',()=>{
 const t=leafletLifecycle();t.select(1);t.state.applyPage([point(1)],{bounds:null,append:false});assert.equal(t.map.popup,null,'filter refresh closes popup');assert.equal(t.selected,null,'filter refresh clears stale card selection');
 t.select(1);t.state.applyPage([point(2)],{bounds:{south:40}});assert.equal(t.map.popup,null,'removed member is not restored');
 t.select(2);t.map.closePopup();t.state.applyPage([point(2)],{bounds:{south:40}});assert.equal(t.map.popup,null,'explicit close persists across viewport refresh');t.close();
});

test('viewport popup restoration follows selected shared-venue member when point identity changes',()=>{
 const t=leafletLifecycle([point(1,[member(1),member(2)])]);t.select(2);
 const replacement=point(5,[member(2,'Updated member two'),member(5)]);t.state.applyPage([replacement],{bounds:{south:40}});
 assert.ok(t.map.popup);assert.equal(t.selected,2);assert.equal(t.map.popup.options.title,'Updated member two');t.close();
});

test('Leaflet popup geometry leaves room for marker and controls on compact maps',()=>{
 for(const size of [{width:244,height:430},{width:314,height:430},{width:680,height:560},{width:240,height:240}]){
  const t=leafletLifecycle([point(1)],size),options=t.markers[0].getPopup().options;
  assert.ok(Number.isFinite(options.maxHeight),'content height is bounded before the native auto-pan calculation');
  assert.ok(options.maxHeight>0 && options.maxHeight<=size.height-110,'popup content leaves vertical room for its marker and chrome');
  assert.ok(options.maxWidth>0 && options.maxWidth<=size.width-32,'popup fits map width with safe edge spacing');
  assert.ok(options.minWidth<=options.maxWidth);assert.deepEqual(Array.from(options.autoPanPadding),[16,16]);t.close();
 }
});

test('showing the map panel invalidates Leaflet size synchronously before a card reveal',()=>{
 const t=leafletLifecycle();const before=t.map.invalidations||0;
 t.state.mapEl.dispatchEvent(new t.state.mapEl.ownerDocument.defaultView.Event('kidsmap:home-map-visible'));
 assert.equal(t.map.invalidations,before+1,'must not defer hidden-panel geometry repair to a later frame');t.close();
});
test('Leaflet first shows the country and does not fit it again after a zoom or refresh', () => {
 const t = leafletLifecycle();
 try {
  assert.deepEqual(t.countryFits, [[[38.39, 44.75], [41.92, 50.85]]]);
  t.map.fire('zoomstart', {originalEvent: {type: 'wheel'}});
  t.state.applyPage([point(2)], {append: true});
  t.state.mapEl.dispatchEvent(new t.state.mapEl.ownerDocument.defaultView.Event('kidsmap:home-map-visible'));
  assert.equal(t.countryFits.length, 1);
 } finally {t.close();}
});
test('Leaflet card reveal, popup auto-pan and manual camera movement never filter homepage results',()=>{
 const t=leafletLifecycle([point(1),point(2)]);
 try {
  t.select(1);t.map.fire('moveend');t.map.fire('zoomend');
  t.map.fire('autopanstart');t.map.fire('moveend');
  t.map.fire('movestart',{originalEvent:{type:'pointermove'}});t.map.fire('moveend');
  t.map.fire('zoomstart',{originalEvent:{type:'wheel'}});t.map.fire('zoomend');
  assert.equal(t.viewports.length,0,'camera navigation must not replace the search result set with viewport results');
  assert.equal(t.selected,1);assert.ok(t.map.popup);
 } finally {t.close();}
});

function guideMotion(reduced=false) {
 const dom=new JSDOM('<aside data-home-map-guide><img></aside>',{runScripts:'outside-only',pretendToBeVisual:true});
 const w=dom.window,el=w.document.querySelector('aside');let reveal,disconnects=0;
 w.matchMedia=()=>({matches:reduced,addEventListener(){}});
 w.IntersectionObserver=class{constructor(cb){reveal=cb;}observe(){}disconnect(){disconnects++;}};
 w.eval(source.slice(source.indexOf('  function initHomeMapGuideMotion('),source.indexOf('  function createHomeMapExplorer(')));
 w.initHomeMapGuideMotion(el);
 return{w,el,reveal:()=>reveal([{isIntersecting:true}]),disconnects:()=>disconnects,close:()=>w.close()};
}
test('guide reveals once, cleans up finite motion and greets on pointer entry',()=>{
 const t=guideMotion();t.reveal();assert.ok(t.el.classList.contains('is-guide-entering'));assert.equal(t.disconnects(),1);
 t.el.dispatchEvent(new t.w.Event('animationend',{bubbles:true}));assert.equal(t.el.classList.contains('is-guide-entering'),false);
 t.el.dispatchEvent(new t.w.Event('pointerenter'));assert.ok(t.el.classList.contains('is-guide-greeting'));
 t.el.dispatchEvent(new t.w.Event('animationend',{bubbles:true}));assert.equal(t.el.classList.contains('is-guide-greeting'),false);t.close();
});
test('guide reduced motion suppresses reveal and hover motion',()=>{
 const t=guideMotion(true);t.el.dispatchEvent(new t.w.Event('pointerenter'));assert.equal(t.el.className,'');t.close();
});

// Native SDK transport is substituted; the production homepage mounting and
// camera/selection event handlers run unchanged.
function googleLifecycle(initial=[point(1),point(2)],size={width:340,height:430}){
 const vm=require('node:vm'),dom=new JSDOM('<div data-home-map-preview><div id="map" inert></div><p class="home-map-preview-status" hidden></p></div><p id="note"></p>');
 const d=dom.window.document,viewports=[],timers=[],markers=[],reveals=[],countryFits=[];
 function events(target={}){const handlers={};return Object.assign(target,{addListener(name,fn){(handlers[name]||=[]).push(fn);return{remove(){handlers[name]=handlers[name].filter(item=>item!==fn);}};},fire(name){(handlers[name]||[]).slice().forEach(fn=>fn());}});}
 const map=events({fitBounds(bounds){countryFits.push({...bounds});},zoom:12,center:{lat:40.4,lng:49.8},getCenter(){return{lat:()=>this.center.lat,lng:()=>this.center.lng};},getZoom(){return this.zoom;},setCenter(center){this.center=center;},setZoom(zoom){this.zoom=zoom;this.fire('zoom_changed');},getBounds:()=>({getSouthWest:()=>({lat:()=>40,lng:()=>49}),getNorthEast:()=>({lat:()=>41,lng:()=>50})})});
 const popup=events({close(){this.opened=false;},setOptions(){},setContent(content){this.content=content;},open(){this.opened=true;}});
 const google={maps:{Map:function(){return map;},InfoWindow:function(){return popup;},ControlPosition:{RIGHT_TOP:1},event:{trigger(){},addListenerOnce(_map,_event,fn){reveals.push(fn);}}}};
 const ctx={window:{google,setTimeout:fn=>timers.push(fn),KidsMapGoogleMotion:{create:()=>({cancel(){},select(){}}),chooser:()=>({close(){},show(){}}),reduced:()=>false}},google,document:d,SCRIPT_CONFIG:{},hasValidCoordinates:p=>Number.isFinite(p.lat)&&Number.isFinite(p.lng),buildGoogleMarkerIcon:()=>({}),renderPopupContent:p=>p.name,pointMembers:p=>p.members||[p],getFilterState:()=>({}),businessCount:points=>points.reduce((n,p)=>n+p.members.length,0),updateLiveCount(){},setMapNote(){},bindFilterListeners(){},serverFilterUpdater:()=>()=>{},scrollToMap(){},homePaging:{viewport:bounds=>viewports.push(bounds)},homeExplorer:{selectPoint(p){ctx.selected=p.members[0].id;}},homeSelectionGeneration:0,pendingFocusPlaceId:null,activeMapFocusHandler:null};
 ctx.window.kidsMapCreateGoogleMarker=()=>{const marker=events({setMap(){}});markers.push(marker);return marker;};
 ctx.CustomEvent = dom.window.CustomEvent;
 vm.createContext(ctx);
 vm.runInContext(camera, ctx);
 vm.runInContext(phoneStyles, ctx);
 vm.runInContext(source.slice(source.indexOf('  function showLiveMap('), source.indexOf('  // ── Coordinate helpers')), ctx);
 const state={mapEl:d.getElementById('map'),mapNoteEl:d.getElementById('note'),places:initial};Object.defineProperties(state.mapEl,{clientWidth:{get:()=>size.width},clientHeight:{get:()=>size.height}});ctx.mountGoogleMap(state);timers.splice(0).forEach(fn=>fn());
 return{ctx,state,map,popup,viewports,countryFits,select(id){ctx.activeMapFocusHandler(id);map.fire('idle');reveals.splice(0).forEach(fn=>fn());},close(){dom.window.close();}};
}
test('the home Google map waits for its visible frame and fits Azerbaijan once', () => {
 const size = {width: 0, height: 0};
 const t = googleLifecycle(undefined, size);
 try {
  assert.deepEqual(t.countryFits, []);
  Object.assign(size, {width: 320, height: 420});
  const show = () => t.state.mapEl.dispatchEvent(new t.state.mapEl.ownerDocument.defaultView.Event('kidsmap:home-map-visible'));
  show();
  assert.deepEqual(t.countryFits, [{south: 38.39, west: 44.75, north: 41.92, east: 50.85}]);
  t.map.setZoom(13);
  show();
  assert.equal(t.countryFits.length, 1);
  assert.equal(t.map.getZoom(), 13);
 } finally {t.close();}
});

test('Google map keeps its preview until visible tiles finish loading',()=>{
 const t=googleLifecycle();
 try{
  const preview=t.state.mapEl.parentElement;
  assert.equal(preview.classList.contains('is-live'),false);
  t.map.fire('idle');
  assert.equal(preview.classList.contains('is-live'),false);
  t.map.fire('tilesloaded');
  assert.equal(preview.classList.contains('is-live'),true);
  assert.equal(t.state.mapEl.inert,false);
 } finally {t.close();}
});

test('Google authentication failure cannot replace the preview with an error overlay',()=>{
 const t=googleLifecycle();
 try{
  t.state.mapEl.dataset.googleAuthFailed='1';
  t.map.fire('tilesloaded');
  assert.equal(t.state.mapEl.parentElement.classList.contains('is-live'),false);
 } finally {t.close();}
});

test('Google wheel or keyboard gestures cannot turn a later card selection into a viewport filter',()=>{
 for(const gesture of ['wheel','keydown','dragstart']){
  const t=googleLifecycle();
  try {
   if(gesture==='dragstart')t.map.fire(gesture);
   else t.state.mapEl.dispatchEvent(new t.state.mapEl.ownerDocument.defaultView.Event(gesture));
   t.select(2);t.map.fire('idle');
   assert.equal(t.viewports.length,0,gesture+' must not shrink or reorder the homepage search results');
   assert.equal(t.ctx.selected,2);assert.equal(t.popup.opened,true);
  } finally {t.close();}
 }
});
test('repeated card selections preserve every result node and its order',()=>{
 const t=setup([point(1,[member(1),member(2)]),point(3)]);
 try {
  const before=[...t.d.querySelectorAll('[data-home-map-list] li')];
  const list=t.d.querySelector('[data-home-map-list]');list.scrollTop=120;
  for(const id of ['2','3','1','2']){
   t.d.querySelector('[data-home-map-member-id="'+id+'"]').click();
   assert.deepEqual([...list.children],before);
   assert.equal(t.d.querySelectorAll('[data-home-map-member-id][aria-pressed="true"]').length,1);
   assert.equal(list.scrollTop,120);
  }
  assert.equal(t.requests.length,0,'selection alone must not fetch new results');
 } finally {t.close();}
});

test('selecting from the list does not flash the whole explorer, while external map navigation still highlights it',()=>{
 const t=setup([point(1),point(2)]);
 try {
  const section=t.d.getElementById('home-map-section');
  t.d.querySelector('[data-home-map-member-id="2"]').click();
  assert.equal(section.classList.contains('is-highlighted'),false,'local selection must not restart the entire explorer highlight');
  assert.equal(t.d.querySelector('[data-home-map-member-id="2"]').getAttribute('aria-pressed'),'true');
  t.w.kidsMapFocusPlaceOnHomeMap(1);
  assert.equal(section.classList.contains('is-highlighted'),true,'external navigation still brings attention to the map');
 } finally {t.close();}
});


test('newest list order is global across shared venues and appended pages',async()=>{
 const t=setup([point(10,[member(10),member(2)]),point(8)],{more:true});
 const ids=()=>Array.from(t.d.querySelectorAll('[data-home-map-member-id]'),el=>el.dataset.homeMapMemberId);
 assert.deepEqual(ids(),['10','8','2']);
 t.d.querySelector('[data-map-more]').click();
 t.requests[0].resolve({ok:true,json:async()=>({points:[point(7),point(1)],count:5,has_more:false,next_cursor:null})});await tick();
 assert.deepEqual(ids(),['10','8','7','2','1']);
 assert.equal(t.d.querySelectorAll('[data-home-map-member-id="2"]').length,1);
 t.close();
});

const loaderSource=fs.readFileSync('static/js/home_map_loader.js','utf8');
const loaderLabels = {
 baku:'Baku', ganja:'Ganja', quba:'Quba', sheki:'Sheki',
 lankaran:'Lankaran', nakhchivan:'Nakhchivan', sea:'Caspian Sea',
};
const sampleLoaderCopy = {
 phrases:['Preparing the map…','Finding places…','Drawing pins…','Almost there…','Ready'],
 labels:loaderLabels,
};
function setupPreviewLoader({lang='ru',count=601,reduced=true,copy=sampleLoaderCopy}={}){
 const dom=new JSDOM(`<html lang="${lang}"><body class="page-home">
  <section id="home-map-section" class="home-map-explorer" data-home-map-explorer>
   <div class="home-explorer-workspace">
    <div data-home-explorer-map>
     <div class="home-map-container" data-home-map-preview>
      <div class="home-map-preview">
       <img src="/static/img/baku-map-preview.webp" width="720" height="900" alt="Map">
       <span class="km-load-status home-map-loading" role="status" data-home-map-loading="Loading…"></span>
       <div class="home-map-preview-status" hidden><p role="status">Unavailable</p></div>
      </div>
      <div id="home-map" inert></div>
     </div>
    </div>
   </div>
   <script type="application/json" id="home-map-page">${JSON.stringify({count})}</script>
   <script type="application/json" id="home-map-loader-copy">${JSON.stringify(copy).replaceAll('<','\\u003C')}</script>
  </section></body></html>`,{url:'https://kidsmap.example/'+lang+'/',runScripts:'outside-only',pretendToBeVisual:true});
 const w=dom.window;
 w.matchMedia=q=>({matches:q.includes('reduce')?reduced:false,addEventListener(){},removeEventListener(){}});
 w.IntersectionObserver=class{observe(){}disconnect(){}};
 w.eval(loaderSource);
 return {w,d:w.document,preview:w.document.querySelector('[data-home-map-preview]'),mapEl:w.document.getElementById('home-map'),close(){w.close();}};
}

test('map preview loader renders the supplied phrases, live route progress and shuts down cleanly',async()=>{
 for (const [lang,startPhrase,pinPhrase,donePhrase] of [
  ['az','Mappy Azərbaycan xəritəsini açır…','601 məkanı bölgələr üzrə düzürük…','Budur! Ən maraqlı yerlər hazırdır'],
  ['ru','Mappy разворачивает карту Азербайджана…','Расставляем 601 место по стране…','Готово! Выбирайте, куда пойти сегодня'],
  ['en','Mappy is unfolding the Azerbaijan map…','Pinning 601 places across Azerbaijan…','All set! Pick your next family spot'],
 ]) {
  const t=setupPreviewLoader({
   lang,count:601,reduced:true,
   copy:{phrases:[startPhrase,'Finding places…',pinPhrase,'Almost there…',donePhrase],labels:loaderLabels},
  });
  try {
   const loader=t.d.querySelector('.kmfx-loader');
   assert.ok(loader,'loader mounts inside preview surface');
   assert.equal(loader.hidden,true,'the preview remains visible until the map actually loads');
   assert.equal(t.d.querySelectorAll('[data-kmfx-station]').length,4);
   assert.equal(t.d.querySelectorAll('[data-kmfx-pin]').length,8);
   assert.equal(t.d.querySelector('[data-kmfx-phrase]').textContent,startPhrase);

   t.preview.dataset.kmLoadStage='sdk';
   t.preview.dispatchEvent(new t.w.CustomEvent('kidsmap:map-load-stage',{detail:{stage:'sdk'}}));
   assert.equal(loader.hidden,false);
   assert.equal(t.preview.classList.contains('kmfx-loader-ready'),true);
   assert.equal(t.d.querySelector('[data-kmfx-pct]').textContent,'24%');

   t.preview.dataset.kmLoadStage='cluster';
   t.preview.dispatchEvent(new t.w.CustomEvent('kidsmap:map-load-stage',{detail:{stage:'cluster'}}));
   assert.equal(t.d.querySelector('[data-kmfx-pct]').textContent,'56%');

   t.mapEl.dispatchEvent(new t.w.CustomEvent('kidsmap:map-mounted',{detail:{engine:'google'}}));
   assert.equal(t.d.querySelector('[data-kmfx-pct]').textContent,'84%');
   assert.equal(t.d.querySelector('[data-kmfx-phrase]').textContent,pinPhrase);

   t.preview.querySelector('[data-home-map-loading]').textContent='';
   t.preview.classList.add('is-live');
   await tick();
   assert.equal(t.d.querySelector('[data-kmfx-pct]').textContent,'100%');
   assert.equal(t.d.querySelector('[data-kmfx-count]').textContent,'601');
   assert.equal(t.d.querySelector('[data-kmfx-phrase]').textContent,donePhrase);
   assert.equal(t.preview.querySelector('[data-home-map-loading]').textContent,'','cleared sr status stays empty once live');
  } finally { t.close(); }
 }

 const err=setupPreviewLoader({lang:'az',count:601,reduced:true});
 try {
  err.preview.dataset.mapUnavailable='1';
  await tick();
  assert.equal(err.d.querySelector('.kmfx-loader').hidden,true,'unavailable map hides loader immediately');
 } finally { err.close(); }
});

test('map preview loader uses translated SVG labels as text',()=>{
 const label='& <Нахчыван>';
 const customCopy={phrases:sampleLoaderCopy.phrases,labels:{...loaderLabels,nakhchivan:label}};
 const t=setupPreviewLoader({copy:customCopy});
 try {
  assert.equal(t.d.querySelector('[data-kmfx-phrase]').textContent,customCopy.phrases[0]);
  const labels=Array.from(t.d.querySelectorAll('.kmfx-loader-city-label, .kmfx-loader-sea-label'),node=>node.textContent);
  assert.deepEqual(labels,Object.values(customCopy.labels));
 } finally { t.close(); }
});
