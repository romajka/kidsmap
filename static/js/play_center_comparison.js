(() => {
  const section = document.getElementById('play-compare');
  if (!section) return;

  const limit = 6;
  const table = section.querySelector('table');
  const rows = [...table.querySelectorAll('[data-pc-bands]')];
  const buttons = [...section.querySelectorAll('[data-pc-age]')];
  const count = section.querySelector('[data-pc-count]');
  const empty = section.querySelector('.pc-empty');
  const more = section.querySelector('.pc-more');
  let matches = rows;

  function display(expanded) {
    matches.forEach((row, index) => { row.hidden = !expanded && index >= limit; });
    more.setAttribute('aria-expanded', String(expanded));
    more.hidden = matches.length <= limit;
    more.querySelector('[data-pc-total]').textContent = matches.length;
    count.textContent = matches.length;
    table.hidden = !matches.length;
    empty.hidden = !!matches.length;
  }

  function selectAge(button) {
    const age = button.dataset.pcAge;
    buttons.forEach(item => item.setAttribute('aria-pressed', String(item === button)));
    matches = rows.filter(row => {
      row.hidden = !!age && !row.dataset.pcBands.split(' ').includes(age);
      return !row.hidden;
    });
    display(false);
  }

  buttons.forEach(button => button.addEventListener('click', () => selectAge(button)));
  empty.querySelector('button').addEventListener('click', () => {
    selectAge(buttons[0]);
    buttons[0].focus();
  });
  more.addEventListener('click', event => {
    const expand = more.getAttribute('aria-expanded') !== 'true';
    display(expand);
    if (expand && event.detail === 0) matches[limit].querySelector('a').focus();
    if (!expand) more.scrollIntoView({ block: 'nearest' });
  });

  display(false);
  section.querySelector('.pc-filter').hidden = false;
})();
