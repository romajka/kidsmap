// Keep all session links in the initial HTML. Combine the three filters on the same session.
(() => {
  const story = document.querySelector('[data-collection]');
  const filters = story?.querySelector('[data-filters]');
  if (!filters) return;
  const dates = filters.querySelector('[data-select-date]');
  const ages = filters.querySelector('[data-select-age]');
  const languages = filters.querySelector('[data-select-language]');
  const selects = [...filters.querySelectorAll('select')];
  const clear = filters.querySelector('[data-clear]');
  const count = story.querySelector('[data-session-count]');
  const empty = story.querySelector('[data-no-sessions]');
  const slots = [...story.querySelectorAll('[data-session]')];
  const groups = story.querySelectorAll('[data-day], [data-program]');

  const reduce = window.matchMedia('(prefers-reduced-motion: reduce)');
  function update() {
    for (const field of selects) {
      const option = field.selectedOptions[0];
      const label = field.closest('label');
      label.querySelector('[data-selection]').textContent = option.dataset.short || option.text;
      label.classList.toggle('is-selected', !!field.value);
    }
    let visible = 0;
    for (const slot of slots) {
      slot.hidden = !!((dates?.value && dates.value !== slot.dataset.date) ||
        (ages?.value && !slot.dataset.ages.split(' ').includes(ages.value)) ||
        (languages?.value && !slot.dataset.languages.split(' ').includes(languages.value)));
      if (!slot.hidden) visible++;
    }
    for (const group of groups) group.hidden = !group.querySelector('[data-session]:not([hidden])');
    empty.hidden = visible !== 0;
    if (String(visible) !== count.textContent) {
      count.textContent = String(visible);
      if (!reduce.matches && count.animate) {
        count.getAnimations().forEach(effect => effect.cancel());
        count.animate([{transform: 'scale(.86)'}, {transform: 'scale(1.09)'}, {transform: 'none'}],
          { duration: 260, easing: 'ease-out' });
      }
    }
    clear.hidden = selects.every(field => !field.value);
  }
  filters.addEventListener('change', update);
  function reset() {
    selects.forEach(field => { field.value = ''; });
    selects[0].focus({ preventScroll: true });
    update();
  }
  clear.addEventListener('click', reset);
  empty.querySelector('[data-reset-results]').addEventListener('click', reset);
  window.addEventListener('pageshow', update);
  update();
  filters.hidden = false;
})();
