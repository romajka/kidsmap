const assert = require('node:assert/strict');
const { AxeBuilder } = require('@axe-core/playwright');

const ROUTES = new Set([
  'home-ru', 'catalog-ru', 'place-ru', 'events-ru', 'specialists-ru', 'place-add-ru', 'login-ru',
]);
const GATED_IMPACTS = new Set(['serious', 'critical']);

async function scan(page) {
  let timeout;
  const deadline = new Promise((_, reject) => {
    timeout = setTimeout(() => reject(new Error('axe did not finish within 40 seconds')), 40_000);
  });
  const analysis = new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa']).analyze();
  const { violations } = await Promise.race([analysis, deadline]).finally(() => clearTimeout(timeout));
  return violations.map(({ id, impact, help, nodes }) => ({
    id, impact, help, targets: nodes.map(node => node.target),
  }));
}

async function checkSkipLink(page) {
  const link = page.locator('body > a.skip-link[href="#main"]');
  await page.keyboard.press('Tab');
  assert(await link.evaluate(anchor => document.activeElement === anchor),
    'The first Tab must focus the skip link');
  assert(await link.evaluate(anchor => {
    const bounds = anchor.getBoundingClientRect();
    const style = getComputedStyle(anchor);
    return anchor.matches(':focus-visible') && style.visibility === 'visible' && Number(style.opacity) > 0
      && bounds.width > 0 && bounds.height > 0 && bounds.top >= 0 && bounds.bottom <= innerHeight
      && bounds.left >= 0 && bounds.right <= innerWidth;
  }), 'The focused skip link must be visible inside the viewport');
  await page.keyboard.press('Enter');
  assert(await page.locator('main#main').evaluate(main => document.activeElement === main),
    'Enter on the skip link must move focus to main content');
}

async function checkSpecialistCardFocus(page) {
  await page.emulateMedia({ forcedColors: 'active' });
  try {
    await page.keyboard.press('Tab');
    const card = page.locator('main .sp-directory-card').first();
    await card.focus();
    assert(await card.evaluate(anchor => {
      const style = getComputedStyle(anchor);
      return anchor.matches(':focus-visible') && style.outlineStyle === 'solid'
        && parseFloat(style.outlineWidth) > 0;
    }), 'The specialist card must have a visible keyboard focus outline in forced colors');
  } finally {
    await page.emulateMedia({ forcedColors: 'none' });
  }
}

async function proveImageAltGate(page) {
  await page.evaluate(() => {
    const image = document.querySelector('main img[alt]:not([aria-hidden]):not([role]):not([title])');
    if (!image) throw new Error('The place fixture must have a content image');
    image.removeAttribute('alt');
  });
  assert((await scan(page)).some(rule => rule.id === 'image-alt' && GATED_IMPACTS.has(rule.impact)),
    'Removing alt from a place image must result in a gated axe violation');
}

function gatedFindings(runs) {
  return runs.flatMap(({ name, width, violations }) =>
    violations.filter(rule => GATED_IMPACTS.has(rule.impact)).map(rule =>
      `${name} ${width}px: ${rule.impact} ${rule.id} (${rule.targets.length})`,
    ),
  );
}

module.exports = { ROUTES, scan, checkSkipLink, checkSpecialistCardFocus, proveImageAltGate, gatedFindings };
