const assert = require('node:assert/strict');
const { AxeBuilder } = require('@axe-core/playwright');

const ROUTES = new Set([
  'home-ru', 'catalog-ru', 'place-ru', 'events-ru', 'specialists-ru', 'specialist-detail-ru',
  'place-add-ru', 'login-ru',
]);
const GATED_IMPACTS = new Set(['serious', 'critical']);

async function scan(page, scope) {
  let timeout;
  const deadline = new Promise((_, reject) => {
    timeout = setTimeout(() => reject(new Error('axe did not finish within 40 seconds')), 40_000);
  });
  const builder = new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa']);
  if (scope) builder.include(scope);
  const analysis = builder.analyze();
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

async function checkSpecialistSearchTargets(page) {
  const header = page.locator('.sp-directory-head');
  const search = header.locator('input[type="search"]');
  const clear = header.locator('.sp-search-clear');
  await search.fill('Лейла');
  const controls = header.locator('.sp-directory-add, input[type="search"], .sp-directory-search button');
  for (const control of await controls.all()) {
    await control.waitFor({ state: 'visible' });
    const { width, height } = await control.boundingBox();
    assert(width >= 44 && height >= 44, 'Specialist directory controls must have a 44px target on phones');
  }
  await page.keyboard.press('Tab');
  assert(await clear.evaluate(button => {
    const style = getComputedStyle(button);
    return button === document.activeElement && button.matches(':focus-visible')
      && style.outlineStyle === 'solid' && style.outlineWidth === '3px';
  }), 'The search clear button must have a visible keyboard focus ring');
  await page.keyboard.press('Enter');
  assert.equal(await search.inputValue(), '');
  assert(await search.evaluate(input => input === document.activeElement),
    'Clearing the search must return focus to the field');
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

async function checkHomeMapFilters(page) {
  const toggle = page.locator('[data-home-filter-toggle]');
  const filters = page.locator('#home-map-extra-filters');
  const reset = filters.locator('[data-home-search-reset]');
  const age = filters.locator('.km-age-trigger');
  const ageDialog = filters.getByRole('dialog');
  const lower = filters.locator('[name="age_from"]');
  await toggle.press('Enter');
  await filters.waitFor({ state: 'visible' });
  for (const control of [filters.locator('.km-tree-trigger'), age, reset]) {
    await page.keyboard.press('Tab');
    assert(await control.evaluate(element => element === document.activeElement),
      'Tab must reach the district, age and reset controls in order');
  }
  assert(await reset.evaluate(button => {
    const style = getComputedStyle(button);
    return button.matches(':focus-visible') && style.outlineStyle === 'solid'
      && style.outlineWidth === '3px' && button.getBoundingClientRect().height >= 44;
  }), 'The reset button needs a visible focus ring and a 44px target');

  await age.press('Enter');
  const presets = ageDialog.getByRole('option');
  assert(await presets.count() > 1, 'The age dialog must expose its preset options');
  assert(await ageDialog.evaluate(dialog => dialog.scrollHeight <= dialog.clientHeight + 1),
    'The exact age fields must remain visible at the standard mobile viewport height');
  for (const control of await ageDialog.locator('button, input').all()) {
    const { width, height } = await control.boundingBox();
    assert(width >= 44 && height >= 44, 'Age controls must have a 44px target on phones');
  }
  const violations = await scan(page, '#home-map-extra-filters');
  assert.deepEqual(violations.filter(rule => GATED_IMPACTS.has(rule.impact)), []);
  await presets.first().press('ArrowDown');
  await lower.press('Escape');
  await ageDialog.waitFor({ state: 'hidden' });
  assert.equal(await toggle.getAttribute('aria-expanded'), 'true');
  assert(await age.evaluate(button => button === document.activeElement),
    'Escape inside the age dialog must focus its trigger and keep the outer filters open');
  await age.press('Enter');
  assert.equal(await ageDialog.locator('[role="option"][tabindex="0"]').count(), 1);
  await presets.nth(1).press('Enter');
  await ageDialog.waitFor({ state: 'hidden' });
  assert.equal(await lower.inputValue(), '0');
  assert.equal(await filters.locator('[name="age_to"]').inputValue(), '3');
  await age.press('Enter');
  assert(await presets.nth(1).evaluate(option => option === document.activeElement
    && option.getAttribute('aria-selected') === 'true'));
  await lower.press('Escape');
  await toggle.press('Escape');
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

async function checkMobileDrawerClose(page) {
  const opener = page.locator('#km-burger-open');
  const close = page.locator('#km-burger-close');
  await opener.focus();
  await page.keyboard.press('Enter');
  await page.waitForFunction(() => document.activeElement?.id === 'km-burger-close');
  await close.click({ trial: true });
  const edge = await close.evaluate(button => {
    const { left, top, width, height } = button.getBoundingClientRect();
    const style = getComputedStyle(button);
    return {
      x: left + 1, y: top + height / 2, width, height,
      visibleFocus: button.matches(':focus-visible') && style.outlineStyle === 'solid' && parseFloat(style.outlineWidth) >= 3,
    };
  });
  assert(edge.width >= 44 && edge.height >= 44, `Drawer close target is ${edge.width} × ${edge.height}px`);
  assert(edge.visibleFocus, 'The drawer close button needs a visible keyboard focus ring');
  await page.mouse.click(edge.x, edge.y);
  await page.waitForFunction(() => document.activeElement?.id === 'km-burger-open');
  assert.equal(await opener.getAttribute('aria-expanded'), 'false');
  assert.equal(await page.locator('#km-mobile-drawer').getAttribute('aria-hidden'), 'true');
}

async function checkPhoneGroupControls(group, { touch = false } = {}) {
  await group.waitFor({ state: 'visible' });
  const call = group.locator('.km-phone-call-btn');
  const copy = group.locator('.km-phone-copy-btn');
  const check = async (control, name) => {
    const state = await control.evaluate(node => {
      const style = getComputedStyle(node);
      const rect = node.getBoundingClientRect();
      const x = rect.left + rect.width / 2;
      const y = rect.top + rect.height / 2;
      const hitArea = getComputedStyle(node, '::after');
      const width = Math.max(rect.width, Number.parseFloat(hitArea.width) || 0);
      const height = Math.max(rect.height, Number.parseFloat(hitArea.height) || 0);
      // Allow one pixel for browser rounding when probing the edges of the measured 44px target.
      const edge = 21;
      const target = [[x - edge, y], [x + edge, y], [x, y - edge], [x, y + edge]];
      const missed = target.flatMap(([a, b]) => {
        const hit = document.elementFromPoint(a, b);
        return node.contains(hit) ? [] : [hit?.className?.baseVal || hit?.className || 'viewport edge'];
      });
      return {
        focus: document.activeElement === node && node.matches(':focus-visible')
          && style.outlineStyle === 'solid' && style.outlineWidth === '3px'
          && style.outlineColor === style.color && style.outlineOffset === '-3px',
        missed, width, height,
      };
    });
    assert(state.focus, `The phone ${name} action must retain visible keyboard focus`);
    if (touch) {
      const classes = await group.getAttribute('class');
      assert(state.width >= 44 && state.height >= 44,
        `The phone ${name} action in ${classes} measures ${state.width}×${state.height}px`);
      assert.deepEqual(state.missed, [], `The phone ${name} action in ${classes} must have a 44px touch area`);
    }
  };
  // Keep in-page contacts above the fixed mobile contact bar when measuring their targets.
  await group.evaluate(node => node.scrollIntoView({ block: 'center', behavior: 'instant' }));
  await call.focus();
  await check(call, 'call');
  await call.press('Tab');
  await check(copy, 'copy');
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
  ROUTES, scan, checkSkipLink, checkSpecialistCardFocus, checkSpecialistFilterChips, checkSpecialistSearchTargets,
  checkHomeMapFilters, checkFooterSocialLinks, checkMobileDrawerClose, checkPhoneGroupControls, proveImageAltGate, gatedFindings,
};
