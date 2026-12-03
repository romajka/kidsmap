(function(){
  'use strict';
  const form=document.querySelector('[data-event-form]'),entry=window.kidsMapOwnerEventEntry;if(!form||!entry)return;
  const config = JSON.parse(document.getElementById('event-ui-config').textContent);
  const copy = config.copy;
  const key=form.dataset.recoveryKey,actor=form.dataset.recoveryActor,base=form.dataset.baseVersion;
  const names=['name_az','name_ru','name_en','description_ru','description_en','category','organizer_organization','organizer_specialist','organizer_role_switch','event_format','venue_choice_switch','related_place','event_date','start_time_input','end_date','end_time_input','age_from','age_to','price_mode','price_amount','price_amount_max','price_currency','price_text','registration_method','phone','whatsapp','registration_url','description_az','address','region','district','metro','lat','lng','moderation_note'];
  const panel=form.querySelector('[data-event-recovery]'),list=panel.querySelector('[data-recovery-diff]');let available=true,offered=null,ready=false;
  function snapshot(){return {schema:2,actor,base,step:entry.getStep(),multiDay:form.querySelector('[data-toggle-multi-day]').checked,values:Object.fromEntries(names.map(name=>[name,form.elements.namedItem(name)?.value||'']))};}
  function store(){if(!available)return;try{sessionStorage.setItem(key,JSON.stringify(snapshot()));}catch(e){available=false;panel.querySelector('[data-recovery-message]').textContent=copy.recovery.storageUnavailable;panel.hidden=false;panel.querySelector('[data-recovery-restore]').disabled=true;}}
  try{if(form.dataset.recoveryClearKey)sessionStorage.removeItem(form.dataset.recoveryClearKey);const raw=sessionStorage.getItem(key);if(raw){const candidate=JSON.parse(raw);if(candidate.schema===2&&candidate.actor===actor&&candidate.values)offered=candidate;}}catch(e){available=false;}
  if(offered){const current=snapshot(),different=names.filter(name=>Object.hasOwn(offered.values,name)&&offered.values[name]!==current.values[name]);if(different.length||offered.step!==current.step||offered.base!==base||base!==form.dataset.serverVersion){panel.hidden=false;const conflict=offered.base!==base||base!==form.dataset.serverVersion;panel.querySelector('[data-recovery-message]').textContent=conflict?copy.recovery.conflict:copy.recovery.offer;
    panel.querySelector('[data-recovery-restore]').disabled=conflict;
    different.forEach(name=>{const dt=document.createElement('dt'),dd=document.createElement('dd'),input=form.elements.namedItem(name);dt.textContent=input?.labels?.[0]?.textContent.trim()||name;dd.textContent=(form.dataset.errorCode==='stale_version'?copy.recovery.form:copy.recovery.server)+(current.values[name]||'—')+' → '+copy.recovery.copy+(offered.values[name]||'—');list.append(dt,dd);});
  }}
  panel.querySelector('[data-recovery-restore]').addEventListener('click',()=>{if(!offered||panel.querySelector('[data-recovery-restore]').disabled)return;
    names.forEach(name=>{const input=form.elements.namedItem(name);if(!input||!Object.hasOwn(offered.values,name))return;const val=offered.values[name]||'';if(input instanceof RadioNodeList){Array.from(input).forEach(radio=>radio.checked=radio.value===val);}else entry.setValue(name,val);});
    // Pre-typed-price copies have text only. Preserve new fields and select the server's text-price mode.
    if(!Object.hasOwn(offered.values,'price_mode')&&offered.values.price_text){const legacy=Object.entries(config.priceFields||{}).find(([,fields])=>fields.includes('price_text'))?.[0];if(legacy)entry.setValue('price_mode',legacy);}
    form.querySelector('[data-toggle-multi-day]').checked=offered.multiDay;entry.refresh();entry.showStep(offered.step,true);panel.hidden=true;offered=null;ready=true;entry.setStatus('dirty');store();});
  panel.querySelector('[data-recovery-discard]').addEventListener('click',()=>{try{sessionStorage.removeItem(key);}catch(e){}panel.hidden=true;offered=null;ready=true;});
  // Preserve a offered stale copy until the user edits or explicitly discards/restores it.
  form.addEventListener('input',()=>{ready=true;store();});form.addEventListener('change',()=>{ready=true;store();});form.addEventListener('km:map-change',()=>{ready=true;store();});form.addEventListener('km:event-step',()=>{if(ready)store();});form.addEventListener('submit',()=>{ready=true;store();});
})();
