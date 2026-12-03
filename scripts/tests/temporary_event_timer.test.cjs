const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const test = require('node:test');
const {JSDOM} = require(process.env.KIDSMAP_JSDOM || 'jsdom');

test('catalog events update their countdown after the results are replaced', t => {
  const dom = new JSDOM('<main></main>', {runScripts: 'outside-only'});
  t.after(() => dom.window.close());
  const {window} = dom;
  const results = window.document.querySelector('main');
  const originalDate = window.Date;
  let now = originalDate.parse('2026-11-18T08:00:00Z');
  window.Date = class extends originalDate {
    constructor(...args) { super(...(args.length ? args : [now])); }
  };
  const scheduled = new Map();
  let nextInterval = 0;
  window.setInterval = callback => {
    scheduled.set(++nextInterval, callback);
    return nextInterval;
  };
  window.clearInterval = id => scheduled.delete(id);
  window.eval(readFileSync('static/js/temporary_event_timer.js', 'utf8'));
  window.document.dispatchEvent(new window.Event('DOMContentLoaded'));
  assert.equal(scheduled.size, 0);

  const card = `<div data-temporary-event-timer
    data-temporary-start="2026-11-18T09:00:00Z" data-temporary-end="2026-11-18T10:00:00Z">
    <span data-temporary-event-timer-text></span></div>`;
  results.innerHTML = card;
  window.kidsMapRefreshTemporaryEventTimers();
  const firstTimer = results.firstElementChild;
  assert.equal(firstTimer.dataset.temporaryState, 'upcoming');
  assert.equal(scheduled.size, 1);

  results.innerHTML = card;
  window.kidsMapRefreshTemporaryEventTimers();
  assert.equal(scheduled.size, 1);
  now = originalDate.parse('2026-11-18T09:30:00Z');
  scheduled.values().next().value();
  assert.equal(results.firstElementChild.dataset.temporaryState, 'running');
  assert.equal(firstTimer.dataset.temporaryState, 'upcoming');

  results.replaceChildren();
  window.kidsMapRefreshTemporaryEventTimers();
  assert.equal(scheduled.size, 0);
});
