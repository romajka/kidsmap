const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const test = require('node:test');
const {JSDOM} = require(process.env.KIDSMAP_JSDOM || 'jsdom');

function filters(t) {
  const markup = '<div class="events-hub"><form class="events-filters__body">' +
    '<input name="when" value="past" data-events-when type="hidden">' +
    '<input name="date_filter"><input name="date_from"><input name="date_to">' +
    '<input name="age"><input name="age_from"><input name="age_to"></form></div>';
  const dom = new JSDOM(markup, {runScripts: 'outside-only'});
  t.after(() => dom.window.close());
  const {window} = dom;
  window.eval(readFileSync('static/js/events_filters.js', 'utf8'));
  const form = window.document.querySelector('form');
  const replacement = form.cloneNode(true);
  form.replaceWith(replacement);
  const field = name => replacement.elements.namedItem(name);
  function edit(name, value, type) {
    field(name).value = value;
    field(name).dispatchEvent(new window.Event(type, {bubbles: true}));
  }
  return {field, edit};
}

test('the replacement Afisha form accepts either a single age or a range', t => {
  const {field, edit} = filters(t);
  edit('age_from', '4', 'input');
  edit('age_to', '7', 'input');
  edit('age', '6', 'input');
  assert.equal(field('age_from').value, '');
  assert.equal(field('age_to').value, '');
  edit('age_to', '8', 'input');
  assert.equal(field('age').value, '');
  edit('age', '', 'input');
  assert.equal(field('age_to').value, '8');
});

test('the replacement Afisha form leaves history and keeps only the latest date choice', t => {
  const {field, edit} = filters(t);
  edit('date_filter', '', 'change');
  assert.equal(field('when').value, 'past');
  edit('date_filter', 'tomorrow', 'change');
  assert.equal(field('when'), null);
  edit('date_from', '2032-02-01', 'change');
  assert.equal(field('date_filter').value, '');
  edit('date_to', '2032-02-04', 'change');
  assert.equal(field('date_from').value, '2032-02-01');
  edit('date_filter', 'weekend', 'change');
  assert.equal(field('date_from').value, '');
  assert.equal(field('date_to').value, '');
});
