(function () {
  'use strict';
  const actionForm = document.querySelector('[data-occurrence-form]');
  if (actionForm) {
    actionForm.addEventListener('submit', event => {
      if (actionForm.dataset.sending === '1') { event.preventDefault(); return; }
      actionForm.dataset.sending = '1';
      actionForm.setAttribute('aria-busy', 'true');
      actionForm.querySelector('[data-occurrence-status]').textContent = actionForm.dataset.occurrenceApplyingMessage;
      // Do not disable the submitter before the browser reads its formaction.
      actionForm.querySelectorAll('button').forEach(button => button.setAttribute('aria-disabled', 'true'));
    });
    window.addEventListener('pageshow', () => { actionForm.dataset.sending = ''; actionForm.removeAttribute('aria-busy'); actionForm.querySelectorAll('button').forEach(button => button.removeAttribute('aria-disabled')); });
  }
  const form = document.querySelector('[data-event-form]');
  if (!form) return;
  const field = name => form.elements.namedItem(name);
  const value = name => field(name)?.value || '';
  const sections = Array.from(form.querySelectorAll('[data-owner-step]'));
  const stepButtons = Array.from(form.querySelectorAll('[data-owner-step-target]'));
  const formatRadios = Array.from(form.querySelectorAll('input[name="event_format"]'));
  const physical = Array.from(form.querySelectorAll('[data-event-physical]'));
  const organizerRadios = Array.from(form.querySelectorAll('[name="organizer_role_switch"]'));
  const venueRadios = Array.from(form.querySelectorAll('[name="venue_choice_switch"]'));
  const multiDay = form.querySelector('[data-toggle-multi-day]');
  const endContainer = form.querySelector('[data-multi-day-container]');
  const status = form.querySelector('[data-event-save-status]');
  const missingList = form.querySelector('[data-event-missing]');
  const requirements = JSON.parse(document.getElementById('event-requirements').textContent);
  const uiConfig = JSON.parse(document.getElementById('event-ui-config')?.textContent || '{}') || {};
  const copy = uiConfig.copy;
  let step = 0, sending = false, previewUrl = null;
  const online = () => value('event_format') === form.dataset.onlineFormat;
  const visibleControl = input => input?._flatpickr?.altInput || input;
  const photoInput = field('photo');

  function showStep(index, focus = false) {
    index = Math.max(0, Math.min(sections.length - 1, Number(index) || 0)); step = index;
    sections.forEach((section, i) => { section.hidden = i !== step; section.style.display = i === step ? '' : 'none'; });
    stepButtons.forEach((button, i) => {
      button.classList.toggle('is-active', i === step);
      button.classList.remove('is-completed'); // Visiting a step does not mean its data is ready.
      if (i === step) button.setAttribute('aria-current', 'step'); else button.removeAttribute('aria-current');
    });
    const progress = form.querySelector('[data-owner-progress-text]');
    if (progress) progress.textContent = progress.dataset.label.replace('{current}', step + 1).replace('{total}', sections.length).replace('{name}', sections[step].dataset.stepName);
    const bar = form.querySelector('[data-owner-progress-bar]'); if (bar) bar.style.width = ((step + 1) / sections.length * 100) + '%';
    form.querySelectorAll('[data-owner-prev]').forEach(button => button.disabled = step === 0);
    form.querySelectorAll('[data-owner-next]').forEach(button => button.disabled = step === sections.length - 1);
    if (focus) { const heading = sections[step].querySelector('h2'); heading.tabIndex = -1; heading.focus(); heading.scrollIntoView({block:'start'}); }
    updatePreview();
    form.dispatchEvent(new CustomEvent('km:event-step'));
    if (step === 1 && window.kidsMapRefreshOwnerMapPickers) window.kidsMapRefreshOwnerMapPickers();
  }
  function reveal(input) {
    if (!input) return;
    if (input.disabled && input.name.startsWith('organizer_')) input = Array.from(form.querySelectorAll('[name=organizer_organization],[name=organizer_specialist]')).find(node => !node.disabled) || input;
    const index = sections.findIndex(section => section.contains(input)); if (index >= 0) showStep(index);
    if (input.name === 'end_date' && multiDay) { multiDay.checked = true; syncEndDate(); }
    if (['address','region','district','metro','related_place'].includes(input.name) && !online()) {
      const choice = input.name === 'related_place' ? 'related' : 'custom';
      venueRadios.forEach(radio => radio.checked = radio.value === choice); syncVenue(false);
    }
    if (input.name === 'photo') input = form.querySelector('[data-choose-photo]');
    for (let parent = input.parentElement; parent && parent !== form; parent = parent.parentElement) { if (parent.tagName === 'DETAILS') parent.open = true; }
    input = visibleControl(input); input.focus(); input.scrollIntoView({block:'center'});
  }
  stepButtons.forEach(button => button.addEventListener('click', () => showStep(button.dataset.ownerStepTarget, true)));
  form.querySelectorAll('[data-owner-next]').forEach(button => button.addEventListener('click', () => showStep(step + 1, true)));
  form.querySelectorAll('[data-owner-prev]').forEach(button => button.addEventListener('click', () => showStep(step - 1, true)));

  function syncOrganizer() {
    const selected = organizerRadios.find(radio => radio.checked)?.value || (value('organizer_specialist') ? 'specialist' : 'org');
    form.querySelectorAll('[data-organizer-block]').forEach(block => {
      const active = block.dataset.organizerBlock === selected; block.hidden = !active; block.style.display = active ? '' : 'none';
      block.querySelectorAll('select').forEach(select => select.disabled = !active);
    });
    organizerRadios.forEach(radio => radio.closest('label').classList.toggle('is-selected', radio.checked));
  }
  function syncChoices() {
    [['price_mode', uiConfig.priceFields], ['registration_method', uiConfig.registrationFields]].forEach(([name, mapping]) => {
      if (!mapping) return;
      const all = [...new Set(Object.values(mapping).flat())];
      const active = mapping[value(name)] || [];
      all.forEach(fieldName => {
        const group = form.querySelector('[data-event-choice-field="' + fieldName + '"]');
        // Price notes stay optional for every price mode.
        if (group && fieldName !== 'price_text') group.hidden = !active.includes(fieldName);
      });
    });
  }
  ['price_mode', 'registration_method'].forEach(name => field(name)?.addEventListener('change', syncChoices));
  function syncFormat() {
    formatRadios.forEach(radio => radio.closest('[data-owner-format-card]').classList.toggle('is-selected', radio.checked));
    const notice = form.querySelector('[data-event-online-notice]'); notice.hidden = !online(); notice.style.display = online() ? '' : 'none';
    physical.forEach(block => {
      block.hidden = online(); block.style.display = online() ? 'none' : '';
      block.querySelectorAll('input,select,textarea,button').forEach(input => input.disabled = online());
    });
    if (!online()) syncVenue(false);
  }
  function syncEndDate() {
    if (!multiDay || !endContainer) return;
    endContainer.hidden = !multiDay.checked; endContainer.style.display = multiDay.checked ? '' : 'none';
    if (!multiDay.checked) setValue('end_date', value('event_date'));
    const end = field('end_date'); if (end?._flatpickr) end._flatpickr.set('minDate', value('event_date') || null);
  }
  function setValue(name, val) {
    const input = field(name); if (!input || input instanceof RadioNodeList) return;
    input.value = val;
    if (input._flatpickr) input._flatpickr.setDate(val, false);
  }
  function selectedVenue() { const select = field('related_place'); return select?.options?.[select.selectedIndex]; }
  function venueChoice() { return venueRadios.find(radio => radio.checked)?.value || 'custom'; }
  let customLocation = null;
  const locationFields = ['address','region','district','metro','lat','lng'];
  function syncVenue(change) {
    const related = venueChoice() === 'related';
    const block = form.querySelector('[data-venue-block="related"]'); block.hidden = !related; block.style.display = related ? '' : 'none';
    const place = field('related_place'); place.disabled = !related || online();
    venueRadios.forEach(radio => radio.closest('label').classList.toggle('is-selected', radio.checked));
    if (change && related) customLocation = Object.fromEntries(locationFields.map(name => [name, value(name)]));
    if (related && selectedVenue()?.value) {
      const option = selectedVenue();
      ['address','lat','lng','region'].forEach(name => setValue(name, option.dataset[name] || ''));
      field('region')?.dispatchEvent(new Event('change', {bubbles:true}));
      ['district','metro'].forEach(name => setValue(name, option.dataset[name] || ''));
      field('district')?.dispatchEvent(new Event('change', {bubbles:true}));
    } else if (change && !related && customLocation) locationFields.forEach(name => setValue(name, customLocation[name] || ''));
    // Never advertise a custom address as the selected venue snapshot.
    if (field('address')) field('address').readOnly = related;
    const map = form.querySelector('[data-venue-block="map"]'); if (map) { map.hidden = related; map.style.display = related ? 'none' : ''; }
    const venueStatus = form.querySelector('[data-venue-status]');
    if (venueStatus) venueStatus.textContent = related && !selectedVenue()?.value ? copy.venueRequired : '';
    const phoneButton = form.querySelector('[data-use-venue-phone]'); if (phoneButton) phoneButton.disabled = online() || !selectedVenue()?.dataset.phone;
  }
  organizerRadios.forEach(radio => radio.addEventListener('change', () => {syncOrganizer();updatePreview();}));
  formatRadios.forEach(radio => radio.addEventListener('change', () => {syncFormat();updatePreview();}));
  venueRadios.forEach(radio => radio.addEventListener('change', () => {syncVenue(true);updatePreview();}));
  field('related_place')?.addEventListener('change', () => {syncVenue(false);updatePreview();});
  multiDay?.addEventListener('change', () => {syncEndDate();updatePreview();});
  field('event_date')?.addEventListener('change', syncEndDate);
  form.querySelector('[data-use-venue-phone]')?.addEventListener('click', () => {
    const phoneMethod = Object.entries(uiConfig.registrationFields || {}).find(([, fields]) => fields.includes('phone'))?.[0];
    if (phoneMethod) setValue('registration_method', phoneMethod);
    syncChoices();
    setValue('phone',selectedVenue()?.dataset.phone || ''); field('phone').dispatchEvent(new Event('input',{bubbles:true})); reveal(field('phone'));
  });

  const put = (selector, val) => { const node=form.querySelector(selector); if(node) node.textContent=val; };
  function dateInterval() {
    const startDate=value('event_date'), endDate=value('end_date') || startDate;
    const start=startDate && value('start_time_input') ? new Date(startDate+'T'+value('start_time_input')+':00'+form.dataset.eventUtcOffset) : null;
    const end=endDate && value('end_time_input') ? new Date(endDate+'T'+value('end_time_input')+':00'+form.dataset.eventUtcOffset) : null;
    return {start,end,startDate,endDate};
  }
  function updatePreview() {
    const {start,end,startDate,endDate}=dateInterval();
    const dateText = startDate && value('start_time_input') ? startDate+' '+value('start_time_input')+' — '+endDate+' '+value('end_time_input')+' · Asia/Baku' : copy.preview.dateMissing;
    put('[data-preview-title]',value('name_az') || copy.preview.title);
    const org=field('organizer_organization'),spec=field('organizer_specialist');
    const chosen=(org && !org.disabled && org.value ? org : spec && !spec.disabled && spec.value ? spec : null);
    put('[data-preview-organizer-text]',chosen?.options?.[chosen.selectedIndex]?.text || form.querySelector('[data-organizer-locked] strong')?.textContent || copy.preview.organizerMissing);
    put('[data-preview-cat-tag]',field('category')?.selectedOptions?.[0]?.text || '');
    put('[data-preview-format-tag]',online()?copy.preview.online:copy.preview.inPerson);
    put('[data-preview-location-text]',online()?copy.preview.addressOptional:value('address') || copy.preview.addressMissing);
    put('[data-preview-datetime-text]',dateText);
    const ageFrom=value('age_from'),ageTo=value('age_to');
    put('[data-preview-age-text]',ageFrom !== '' && ageTo !== '' ? ageFrom+' – '+ageTo+' '+copy.preview.ageYears : ageFrom !== '' ? ageFrom+'+' : ageTo !== '' ? copy.preview.ageMaximum+ageTo : copy.preview.ageUnknown);
    const priceLabel = field('price_mode')?.selectedOptions?.[0]?.textContent || '';
    const priceFields = uiConfig.priceFields?.[value('price_mode')] || ['price_text'];
    const priceValues = priceFields.filter(name => name !== 'price_text').map(value).filter(Boolean).join(' · ');
    put('[data-preview-price-text]', [priceLabel, priceValues, value('price_text')].filter(Boolean).join(' · ') || '—');
    const contactFields = uiConfig.registrationFields?.[value('registration_method')] || ['phone'];
    put('[data-preview-phone-text]', contactFields.map(value).filter(Boolean).join(' · ') || '—');
    put('#event-description-counter',value('description_az').length);
    const duration=form.querySelector('[data-owner-event-datetime-summary]');
    if(duration){ const valid=start && end && end>start;duration.classList.toggle('is-error',Boolean(start&&end&&!valid));duration.textContent=valid?dateText+' · '+Math.round((end-start)/60000)+' '+copy.preview.minutes:start&&end?form.dataset.endBeforeStartMessage:duration.dataset.emptyLabel; }
    if(missingList){missingList.replaceChildren(); const missing=requirements.filter(rule=>!(rule.physical&&online()) && (!rule.when || rule.when.values.includes(value(rule.when.field))) && (rule.oneOf?!rule.oneOf.some(name=>field(name)&&!field(name).disabled&&value(name)):rule.field==='photo'?!(photoInput.files.length||form.dataset.hasPhoto==='1'):value(rule.field).trim()===''));
      missing.forEach(rule=>{const li=document.createElement('li'),link=document.createElement('a');link.href='#id_'+rule.field;link.textContent=rule.label;link.addEventListener('click',e=>{e.preventDefault();reveal(field(rule.field));});li.append(link);missingList.append(li);});
      if(!missing.length){const li=document.createElement('li');li.textContent=copy.fieldsReady;missingList.append(li);}
    }
  }

  form.querySelector('[data-choose-photo]')?.addEventListener('click',()=>photoInput.click());
  form.querySelector('[data-file-retry-btn]')?.addEventListener('click',()=>photoInput.click());
  photoInput.addEventListener('change',()=>{
    const file=photoInput.files[0],box=form.querySelector('[data-file-error-box]');if(!file)return;
    const supported=/\.(jpe?g|png|webp|heic|heif|hif)$/i.test(file.name);
    if(file.size>Number(form.dataset.photoSourceBytes)||!supported){photoInput.value='';box.style.display='block';put('[data-file-error-title]',copy.photo.selectionFailed);put('[data-file-error-desc]',file.size>Number(form.dataset.photoSourceBytes)?copy.photo.sourceTooLarge:copy.photo.unsupportedType);updatePreview();return;}
    box.style.display='none';if(previewUrl)URL.revokeObjectURL(previewUrl);previewUrl=URL.createObjectURL(file);
    ['[data-owner-photo-preview]','[data-preview-img-wrap]'].forEach(selector=>{const wrap=form.querySelector(selector),img=document.createElement('img');img.src=previewUrl;img.alt=copy.photo.selected;img.onerror=()=>{wrap.replaceChildren(document.createTextNode(copy.photo.previewUnavailable));};wrap.replaceChildren(img);});updatePreview();
  });

  function setStatus(kind) {
    status.textContent = copy.saveStatus[kind];
    status.dataset.state = kind;
  }
  form.addEventListener('input',()=>{if(!sending)setStatus('dirty');updatePreview();});
  form.addEventListener('change',()=>{if(!sending)setStatus('dirty');updatePreview();});
  form.addEventListener('km:map-change',()=>{setStatus('dirty');updatePreview();});
  form.addEventListener('submit',event=>{
    if(sending){event.preventDefault();return;} sending=true;setStatus('saving');form.setAttribute('aria-busy','true');
    // Native submit values must survive disabling buttons; copy the chosen action first.
    const action=document.createElement('input');action.type='hidden';action.name='form_action';action.value=event.submitter?.value || 'submit';action.dataset.eventSubmitAction='';form.append(action);
    form.querySelectorAll('button[type=submit]').forEach(button=>button.disabled=true);
  });
  window.addEventListener('pageshow',()=>{if(sending){sending=false;form.removeAttribute('aria-busy');form.querySelectorAll('[data-event-submit-action]').forEach(node=>node.remove());form.querySelectorAll('button[type=submit]').forEach(button=>button.disabled=false);setStatus('dirty');}});
  // Server errors identify the real control, including visible flatpickr alt inputs.
  form.querySelectorAll('[data-error-field-ref]').forEach(link=>link.addEventListener('click',event=>{event.preventDefault();reveal(field(link.dataset.errorFieldRef));}));
  sections.forEach(section=>section.querySelectorAll('.auth-field-error').forEach(error=>{
    const group=error.closest('.km-field-group')||error.parentElement,input=group.querySelector('input:not([type=hidden]),select,textarea');
    if(input){if(!error.id)error.id='event-error-'+(input.name||'photo');visibleControl(input).setAttribute('aria-invalid','true');visibleControl(input).setAttribute('aria-describedby',error.id);}
  }));
  ['event_date','end_date','start_time_input','end_time_input'].forEach(name=>{const input=field(name),visible=visibleControl(input);if(visible&&visible!==input){visible.setAttribute('aria-label',input.closest('label')?.querySelector('.km-field-label')?.textContent || name);}});
  stepButtons.forEach((button,index)=>{const count=sections[index].querySelectorAll('.auth-field-error').length;button.classList.toggle('has-step-error',count>0);if(count){const badge=document.createElement('span');badge.className='km-step-error-badge';badge.textContent=count;badge.setAttribute('aria-label',copy.errorCount+count);button.append(badge);}});
  form.querySelector('[data-map-search-input]')?.setAttribute('aria-label',form.dataset.mapSearchLabel);
  const summary=form.querySelector('[data-error-summary]');
  syncOrganizer();syncFormat();syncChoices();syncEndDate();showStep(0);updatePreview();
  if(summary){summary.focus();const first=summary.querySelector('[data-error-field-ref]');if(first){const input=field(first.dataset.errorFieldRef),index=sections.findIndex(section=>section.contains(input));if(index>=0)showStep(index);}}
  setStatus(form.dataset.errorCode==='stale_version'?'conflict':summary?'error':form.dataset.explicitSave==='1'?'saved':value('expected_updated_at')?'loaded':'unsaved');
  // Event-only timeout: a map outage does not erase an address or impose a map requirement.
  form.querySelector('details[data-venue-block=map]')?.addEventListener('toggle', event => { if (event.target.open && window.kidsMapRefreshOwnerMapPickers) window.kidsMapRefreshOwnerMapPickers(); });
  const mapRoot=form.querySelector('[data-event-optional-map]'),fallback=form.querySelector('[data-event-map-fallback]');
  if(mapRoot&&fallback){const check=()=>{if(typeof mapRoot._kidsMapRefreshMap!=='function'){fallback.hidden=false;mapRoot.querySelectorAll('[data-map-search],[data-map-locate]').forEach(button=>button.disabled=true);}else fallback.hidden=true;};if(mapRoot.dataset.mapProvider==='unavailable')check();else setTimeout(check,8000);}
  window.kidsMapOwnerEventEntry={getStep:()=>step,showStep,setValue,refresh:()=>{syncOrganizer();syncFormat();syncChoices();syncEndDate();updatePreview();},setStatus};
})();
