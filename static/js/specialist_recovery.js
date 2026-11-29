/* Explicit, account/entity/revision-scoped recovery. No files or authority tokens. */
(function(){'use strict';
var schema='specialist-entry-v1:',identity=document.getElementById('specialist-recovery-identity'),clear=document.getElementById('specialist-clear-recovery');
function removeEntity(actor,entity){var prefix=schema+actor+':'+entity+':';Object.keys(sessionStorage).forEach(function(k){if(k.startsWith(prefix))sessionStorage.removeItem(k);});}
try{if(identity&&clear)JSON.parse(clear.textContent||'[]').forEach(function(entity){removeEntity(identity.dataset.actor,entity);});}catch(e){}
var form=document.querySelector('.km-specialist-owner-form');if(!form||!form.dataset.recoveryActor||!form.dataset.recoveryEntity)return;
var prefix=schema+form.dataset.recoveryActor+':'+form.dataset.recoveryEntity+':',version=form.dataset.recoveryVersion,key=prefix+version,status=form.querySelector('[data-specialist-save-status]'),box=form.querySelector('[data-specialist-recovery]');
var publicFields=new Set(['name','name_alt','bio_az','bio_ru','bio_en','education_az','education_ru','education_en','experience_info_az','experience_info_ru','experience_info_en','specializations','session_formats','visit_region','visit_citywide','visit_districts','experience_years','age_from','age_to','language_az','language_ru','language_en','lesson_type','lesson_price','package_period','package_amount','package_sessions','duration_minutes','phone','whatsapp','instagram','website']);
var locationPattern=/^locations-(?:TOTAL_FORMS|INITIAL_FORMS|MIN_NUM_FORMS|MAX_NUM_FORMS|\d{1,2}-(?:id|place|address|region|district|metro|lat|lng|schedule|price_per_session|phone|is_primary|is_active|DELETE))$/;
function allowed(field){return publicFields.has(field.name)||locationPattern.test(field.name);}
function collect() {
  var data = {};
  Array.from(form.elements).filter(allowed).forEach(function(field) {
    var values = data[field.name] || (data[field.name] = []);
    if (field.type === 'checkbox' || field.type === 'radio') {
      if (field.checked) values.push(field.value);
    } else {
      values.push(field.value);
    }
  });
  return data;
}

function restoreFields(values) {
  var editor = form.querySelector('[data-practice-editor]');
  var wanted = Number((values['locations-TOTAL_FORMS'] || ['0'])[0]);
  if (editor && editor.appendRecoveryRow) {
    var total = form.querySelector('[name="locations-TOTAL_FORMS"]');
    while (Number(total.value) < Math.min(wanted, 30)) editor.appendRecoveryRow();
  }
  var packages = form.querySelector('[data-pricing-packages]');
  if (packages && packages.setRecoveryRowCount && Array.isArray(values.package_period)) {
    packages.setRecoveryRowCount(values.package_period.length);
  }
  var offsets = {};
  Array.from(form.elements).filter(allowed).forEach(function(field) {
    var entries = values[field.name];
    if (!Array.isArray(entries) || field.name === 'locations-INITIAL_FORMS') return;
    if (field.type === 'checkbox' || field.type === 'radio') {
      field.checked = entries.includes(field.value);
    } else {
      var index = offsets[field.name] || 0;
      field.value = entries[index] || '';
      offsets[field.name] = index + 1;
    }
  });
}
var saved=collect(),storageWorks=true;
function changed(){if(status)status.textContent=status.dataset.dirty;try{sessionStorage.setItem(key,JSON.stringify({version:version,values:collect()}));if(status)status.textContent=status.dataset.local;}catch(e){storageWorks=false;}}
var copy=null;
try{var keys=Object.keys(sessionStorage).filter(function(k){return k.startsWith(prefix);});var old=keys.includes(key)?key:keys[0];if(old)copy=JSON.parse(sessionStorage.getItem(old));}catch(e){storageWorks=false;}
// Restore a copy made before the separate format checkboxes were introduced.
if (copy && copy.values && !copy.values.session_formats && Array.isArray(copy.values.consultation_format)) {
  var rulesNode = document.getElementById('specialist-readiness-rules');
  var oldFormat = copy.values.consultation_format[0];
  if (rulesNode) {
    var formatMap = JSON.parse(rulesNode.textContent).legacy_session_formats || {};
    if (Array.isArray(formatMap[oldFormat])) copy.values.session_formats = formatMap[oldFormat];
  }
}
function visibleValues(values, name) {
  return Array.isArray(values[name]) ? values[name].filter(function(value){return String(value).trim() !== '';}) : [];
}

function locationHasContent(values, prefix) {
  return ['id','place','address','region','district','metro','schedule','price_per_session','phone']
    .some(function(field){return visibleValues(values, prefix+field).length;});
}

function recoveryDifferences(before, after) {
  var fields = Array.from(form.elements);
  var fallback = {
    ru: ['Поле анкеты', 'Место приёма'],
    az: ['Anket sahəsi', 'Qəbul yeri'],
    en: ['Profile field', 'Practice location']
  }[document.documentElement.lang.slice(0,2)] || ['Поле анкеты', 'Место приёма'];
  return Object.keys(after).flatMap(function(name) {
    var location = /^(locations-\d{1,2}-)(.+)$/.exec(name);
    if (!publicFields.has(name)) {
      if (!location || !locationPattern.test(name) || /^(id|lat|lng)$/.test(location[2])) return [];
      if (!locationHasContent(before, location[1]) && !locationHasContent(after, location[1])) return [];
    }
    var current = visibleValues(before, name);
    var local = visibleValues(after, name);
    if (JSON.stringify(current) === JSON.stringify(local)) return [];
    var field = fields.find(function(input){return input.name === name;});
    var label = field?.labels?.[0]?.textContent.trim() || field?.getAttribute('aria-label');
    if (!label) label = fallback[location ? 1 : 0];
    return [{label:label, current:current, local:local}];
  });
}

if (copy && box && copy.values) {
  var differences = recoveryDifferences(saved, copy.values);
  if (differences.length) {
    var stale = copy.version !== (form.dataset.recoveryServerVersion || version);
    var description = box.querySelector('[data-recovery-description]');
    description.textContent = stale ? description.dataset.conflict : description.dataset.same;
    var list = box.querySelector('[data-recovery-diff]');
    differences.forEach(function(diff){
      var li = document.createElement('li');
      li.textContent = diff.label + ': ' + diff.current.join(', ') + ' → ' + diff.local.join(', ');
      list.appendChild(li);
    });
    box.hidden = false;
    var restore = box.querySelector('[data-recovery-restore]');
    restore.disabled = stale;
    restore.addEventListener('click',function(){
      restoreFields(copy.values);
      form.dispatchEvent(new Event('change',{bubbles:true}));
      box.hidden = true;
      changed();
    });
    box.querySelector('[data-recovery-discard]').addEventListener('click',function(){
      try{removeEntity(form.dataset.recoveryActor,form.dataset.recoveryEntity);}catch(e){}
      box.hidden = true;
    });
  }
}
if(form.dataset.hasErrors==='true'&&status)status.textContent=status.dataset.error;
['input','change'].forEach(function(type){form.addEventListener(type,changed);});
form.addEventListener('submit',function(){if(status)status.textContent=status.dataset.saving;});
})();
