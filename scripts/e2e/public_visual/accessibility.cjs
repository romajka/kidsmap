const assert = require('node:assert/strict');
const { AxeBuilder } = require('@axe-core/playwright');

const ROUTES = new Set([
  'home-ru', 'catalog-ru', 'place-ru', 'events-ru', 'specialists-ru', 'specialist-detail-ru',
  'place-add-ru', 'login-ru',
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

async function checkSpecialistFilterChips(page) {
  await page.locator('[data-km-filter-open]').click();
  const panel = page.locator('#km-specialists-filters');
  const chips = panel.locator('.km-format-chip, .rating-filter-pill');
  assert(await chips.count(), 'The specialists fixture must include format and rating options');
  for (const chip of await chips.all()) {
    assert(await chip.evaluate(node => {
      node.scrollIntoView({ block: 'center', behavior: 'instant' });
      const { left, top, width, height } = node.getBoundingClientRect();
      const x = left + width / 2;
      const center = top + height / 2;
      return [center - 21.75, center + 21.75].every(y => node.contains(document.elementFromPoint(x, y)));
    }), 'Each specialist filter chip must have a 44px interactive area on phones');
  }

  const online = panel.locator('.km-format-chip input[value="online"]');
  await online.focus();
  await page.keyboard.press('Space');
  assert(await online.isChecked(), 'Space must toggle the native format checkbox');

  const all = panel.locator('.rating-filter-pill[data-select-value=""]');
  const rating = panel.locator('.rating-filter-pill[data-select-value="4.5"]');
  assert.equal(await all.getAttribute('aria-pressed'), 'true');
  await rating.focus();
  await page.keyboard.press('Space');
  assert.equal(await rating.getAttribute('aria-pressed'), 'true');
  assert.equal(await all.getAttribute('aria-pressed'), 'false');
  assert.equal(await panel.locator('input[name="min_rating"]').inputValue(), '4.5');
}

async function checkFooterSocialLinks(page) {
  const contact = page.locator('.site-footer .footer-contact-block');
  const trigger = contact.locator('.footer-accordion-trigger');
  const links = contact.locator('.footer-social-link');
  assert.equal(await trigger.getAttribute('aria-expanded'), 'false');
  await trigger.focus();
  await page.keyboard.press('Enter');
  await links.first().waitFor({ state: 'visible' });
  assert(await links.evaluateAll(anchors => anchors.every(anchor => {
    const { width, height } = anchor.getBoundingClientRect();
    return width >= 44 && height >= 44 && anchor.getAttribute('aria-label');
  })), 'Each mobile social link must have a 44px target and an accessible name');

  await page.keyboard.press('Tab');
  await page.keyboard.press('Tab');
  assert(await links.first().evaluate(anchor => {
    const { outlineWidth, outlineStyle, outlineOffset } = getComputedStyle(anchor);
    return anchor.matches(':focus-visible') && outlineStyle === 'solid' && parseFloat(outlineWidth) >= 3
      && parseFloat(outlineWidth) + parseFloat(outlineOffset) <= 0;
  }), 'Tab must show a focus ring inside the mobile contact accordion');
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

module.exports = {
  ROUTES, scan, checkSkipLink, checkSpecialistCardFocus, checkSpecialistFilterChips,
  checkFooterSocialLinks, proveImageAltGate, gatedFindings,
};
