const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { test } = require('node:test');
const { JSDOM } = require(process.env.KIDSMAP_JSDOM || '../../.tmp/phone-dom/node_modules/jsdom');

test('loading footer controls keeps a focused link available in its mobile section', () => {
  const dom = new JSDOM(`
    <footer class="site-footer">
      <section data-footer-accordion>
        <button class="footer-accordion-trigger" aria-expanded="true" disabled>Catalog</button>
        <div class="footer-accordion-content"><a href="/catalog/">All places</a></div>
      </section>
      <section data-footer-accordion>
        <button class="footer-accordion-trigger" aria-expanded="true" disabled>Information</button>
        <div class="footer-accordion-content"><a href="/faq/">FAQ</a></div>
      </section>
    </footer>`, { runScripts: 'outside-only' });
  const { window } = dom;
  try {
    window.matchMedia = () => ({ matches: true, addEventListener() {} });
    const link = window.document.querySelector('a');
    const [catalog, info] = window.document.querySelectorAll('.footer-accordion-trigger');
    link.focus();
    window.eval(readFileSync('static/js/site_footer.js', 'utf8'));

    assert.equal(window.document.activeElement, link);
    assert.equal(link.parentElement.hidden, false);
    assert.equal(catalog.getAttribute('aria-expanded'), 'true');
    assert.equal(info.getAttribute('aria-expanded'), 'false');
    assert.equal(catalog.disabled, false);
    assert.equal(catalog.getAttribute('aria-controls'), link.parentElement.id);

    catalog.click();
    assert.equal(link.parentElement.hidden, true);
    assert.equal(catalog.getAttribute('aria-expanded'), 'false');
  } finally {
    window.close();
  }
});
