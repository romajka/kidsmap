(function () {
  'use strict';
  // The calendar replaces the filter form when the user picks a day or month.
  const hub = document.querySelector('.events-hub');
  if (!hub) return;

  function clear(form, names) {
    for (const name of names) {
      const input = form.elements.namedItem(name);
      if (input) input.value = '';
    }
  }

  hub.addEventListener('input', ({target}) => {
    if (!target.value || !target.form) return;
    if (target.name === 'age') clear(target.form, ['age_from', 'age_to']);
    if (target.name === 'age_from' || target.name === 'age_to') clear(target.form, ['age']);
  });

  hub.addEventListener('change', ({target}) => {
    if (!target.value || !target.form) return;
    if (target.name === 'date_filter') clear(target.form, ['date_from', 'date_to']);
    else if (target.name === 'date_from' || target.name === 'date_to') clear(target.form, ['date_filter']);
    else return;
    target.form.querySelector('[data-events-when]')?.remove();
  });

  // A calendar query selects a whole month. Explicit periods use the list instead.
  hub.addEventListener('formdata', ({formData}) => {
    if (!formData.get('date_filter') && !formData.get('date_from') && !formData.get('date_to')) return;
    formData.delete('date');
    formData.delete('month');
    formData.set('view', 'list');
  });
})();
