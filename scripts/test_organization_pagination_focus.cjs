const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { JSDOM } = require('jsdom');

const source = fs.readFileSync(path.join(__dirname, '../static/js/organization_workspace.js'), 'utf8');

function setup(count = 13) {
  const branches = Array.from({ length: count }, (_, i) =>
    `<div data-branch-item data-name="branch ${i + 1}">branch ${i + 1}</div>`
  ).join('');
  const dom = new JSDOM(`<html lang="en">
    <input data-branch-search>
    <div data-branch-list>${branches}</div>
    <nav data-branch-pagination hidden>
      <div class="catalog-pagination-bar">
        <button data-page-control="prev">Back</button>
        <div data-branch-page-numbers></div>
        <button data-page-control="next">Next</button>
      </div>
    </nav>
  </html>`, { runScripts: 'outside-only' });
  dom.window.HTMLElement.prototype.scrollIntoView = () => {};
  dom.window.eval(source);
  const document = dom.window.document;
  const nav = document.querySelector('nav');
  const control = key => nav.querySelector(`[data-page-control="${key}"]`);
  return { dom, document, nav, control };
}

test('paging retains focus on the numbered control and identifies the current page', () => {
  const { dom, document, control } = setup();
  control(2).focus();
  control(2).click();
  assert.equal(document.activeElement, control(2));
  assert.equal(control(2).getAttribute('aria-current'), 'page');
  control(2).click();
  assert.equal(document.activeElement, control(2));
  dom.window.close();
});

test('direction buttons keep focus until disabled, then focus the current page', () => {
  const { dom, document, control } = setup();
  control('next').focus();
  control('next').click();
  assert.equal(document.activeElement, control('next'));
  control('next').click();
  assert.equal(document.activeElement, control(3));
  control('prev').focus();
  control('prev').click();
  assert.equal(document.activeElement, control('prev'));
  control('prev').click();
  assert.equal(document.activeElement, control(1));
  dom.window.close();
});

test('filtering hides pagination when only one page fits and keeps the search focused', () => {
  const { dom, document, nav } = setup();
  assert.equal(document.activeElement, document.body);
  const search = document.querySelector('input');
  search.focus();
  for (const query of ['branch 13', 'no match', '']) {
    search.value = query;
    search.dispatchEvent(new dom.window.Event('input'));
    assert.equal(document.activeElement, search);
    assert.equal(nav.hidden, Boolean(query));
  }
  dom.window.close();
});

test('long pagination keeps the first and last page available', () => {
  const { dom, nav, control } = setup(85);
  const pageLabels = () => [...nav.querySelector('[data-branch-page-numbers]').children]
    .map(page => page.textContent);
  assert.deepEqual(pageLabels(), ['1', '2', '3', '…', '15']);
  control(15).click();
  assert.deepEqual(pageLabels(), ['1', '…', '13', '14', '15']);
  assert.equal(control(15).getAttribute('aria-current'), 'page');
  dom.window.close();
});
