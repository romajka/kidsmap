const { readFileSync } = require('node:fs');
const { test } = require('node:test');
const assert = require('node:assert/strict');
const { JSDOM } = require(process.env.KIDSMAP_JSDOM || 'jsdom');

function setup(t, selectsParent = false) {
  const dom = new JSDOM(`
    <template id="location-tree-options-styles"><link rel="stylesheet" href="/tree.css"></template>
    ${selectsParent ? '' : '<template data-catalog-filter-menu-styles><link rel="stylesheet" href="/menus.css"></template>'}
    <form>
      <select name="district">
        <option value="">All</option>
        <option value="baku" data-label-current="Baku">Baku — 5</option>
        <option value="baku_yasamal" data-label-current="Baku: Yasamal">Yasamal — 2</option>
        <option value="ganja" data-label-current="Ganja &lt;strong&gt;">Ganja — 1</option>
      </select>
      <div data-tree-select="district" ${selectsParent ? 'data-tree-select-parent' : ''}>
        <button type="button" class="km-tree-trigger" aria-expanded="false">
          <span class="km-tree-trigger-text">Region / district</span>
        </button>
        <div role="tree" class="km-tree-dropdown" data-all-baku-label="All Baku districts"
          data-toggle-label="Toggle section" hidden></div>
      </div>
    </form>`, { runScripts: 'outside-only' });
  const { window } = dom;
  const { document } = window;
  t.after(() => window.close());
  window.eval(readFileSync('static/js/lazy_sections.js', 'utf8'));
  window.eval(readFileSync('static/js/location_tree.js', 'utf8'));
  window.kidsMapInitLocationTreeSelect();
  return {
    window, document, trigger: document.querySelector('.km-tree-trigger'),
    dropdown: document.querySelector('.km-tree-dropdown'), select: document.querySelector('select'),
    style: () => document.querySelector('link[href="/tree.css"]'),
    menuStyle: () => document.querySelector('link[href="/menus.css"]'),
  };
}

const settle = () => new Promise(resolve => setImmediate(resolve));

test('the catalog loads the tree styles on intent and preserves keyboard selection', async t => {
  const { window, document, trigger, dropdown, select, style, menuStyle } = setup(t);
  assert.equal(style(), null);
  trigger.focus();
  const sheet = style();
  assert.ok(sheet);
  trigger.click();
  assert.equal(style(), sheet);
  assert.equal(dropdown.hidden, true);
  assert.equal(trigger.getAttribute('aria-busy'), 'true');
  sheet.dispatchEvent(new window.Event('load'));
  await settle();
  assert.equal(dropdown.hidden, true);
  assert.equal(document.activeElement, trigger);
  assert.ok(menuStyle());
  menuStyle().dispatchEvent(new window.Event('error'));
  await settle();
  const parent = document.activeElement;
  assert.equal(parent.dataset.value, 'baku');
  assert.equal(parent.getAttribute('aria-expanded'), 'false');
  parent.click();
  assert.equal(parent.getAttribute('aria-expanded'), 'true');
  assert.equal(select.value, '');
  assert.equal(parent.querySelector('button').getAttribute('aria-label'), 'Toggle section');
  parent.dispatchEvent(new window.KeyboardEvent('keydown', { key: 'End', bubbles: true }));
  assert.equal(document.activeElement.textContent, 'Ganja <strong> — 1');
  assert.equal(document.activeElement.querySelector('strong'), null);
  document.activeElement.dispatchEvent(new window.KeyboardEvent('keydown', { key: 'Enter', bubbles: true }));
  assert.equal(select.value, 'ganja');
  assert.equal(dropdown.hidden, true);
  assert.equal(document.activeElement, trigger);
  assert.equal(trigger.textContent.trim(), 'Ganja <strong>');
});

test('the home tree keeps parent selection and can open after cancellation or CSS failure', async t => {
  const { window, document, trigger, dropdown, select, style } = setup(t, true);
  trigger.click();
  const first = style();
  trigger.dispatchEvent(new window.KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }));
  first.dispatchEvent(new window.Event('error'));
  await settle();
  assert.equal(dropdown.hidden, true);
  assert.equal(trigger.hasAttribute('aria-busy'), false);

  trigger.click();
  assert.notEqual(style(), first);
  style().dispatchEvent(new window.Event('error'));
  await settle();
  assert.equal(dropdown.hidden, false);
  assert.equal(document.activeElement.dataset.value, 'baku');
  document.activeElement.click();
  assert.equal(select.value, 'baku');
  assert.equal(dropdown.hidden, true);
  assert.equal(trigger.textContent.trim(), 'Baku');
});
