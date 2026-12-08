const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const {JSDOM} = require(process.env.KIDSMAP_JSDOM_MODULE || 'jsdom');

test('bulk specialist moderation waits for a comment', async () => {
  const copy = {
    returnTitle: 'Return for changes',
    returnHint: 'Write what needs fixing.',
    returnConfirm: 'Return to author',
    label: 'Comment for the author',
    required: 'Write a comment.',
    cancel: 'Cancel',
  };
  const dom = new JSDOM(`
    <script id="km-specialist-moderation-copy" type="application/json">${JSON.stringify(copy)}</script>
    <form id="changelist-form">
      <select name="action"><option value=""></option><option value="return_for_revision">Return</option></select>
      <table><tbody><tr><td><input type="checkbox" class="action-select" name="_selected_action" value="42"></td></tr></tbody></table>
      <div id="km-bulk-bar" hidden><button type="button" data-bulk-submit="return_for_revision">Return</button></div>
    </form>
  `, {url: 'http://localhost/admin/catalog_moderation/moderationspecialist/', runScripts: 'outside-only'});
  const {window} = dom;
  const {document} = window;
  const submitted = [];
  window.HTMLFormElement.prototype.submit = function () {
    submitted.push(Object.fromEntries(new window.FormData(this)));
  };
  window.HTMLDialogElement.prototype.showModal = function () { this.open = true; };
  window.HTMLDialogElement.prototype.close = function () { this.open = false; };
  try {
    window.eval(fs.readFileSync('static/admin/js/kidsmap_place_changelist.js', 'utf8'));
    await new Promise(resolve => document.addEventListener('DOMContentLoaded', resolve, {once: true}));
    document.querySelector('.action-select').click();
    const button = document.querySelector('[data-bulk-submit]');
    button.click();
    assert.equal(submitted.length, 0);
    let dialog = document.querySelector('dialog[open]');
    assert.equal(dialog.querySelector('h2').textContent, copy.returnTitle);
    dialog.querySelector('[value="cancel"]').click();
    assert.equal(document.querySelector('dialog'), null);
    assert.equal(document.querySelector('select').value, '');
    assert.equal(submitted.length, 0);

    button.click();
    dialog = document.querySelector('dialog[open]');
    dialog.querySelector('textarea').value = '  Clarify the schedule.  ';
    dialog.querySelector('form').dispatchEvent(new window.Event('submit', {cancelable: true}));
    assert.deepEqual(submitted, [{
      action: 'return_for_revision',
      _selected_action: '42',
      moderation_comment: 'Clarify the schedule.',
    }]);
  } finally {
    window.close();
  }
});
