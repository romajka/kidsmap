const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const { context } = require('../place_addition/helpers.cjs');
const { chromium } = require(process.env.KIDSMAP_PLAYWRIGHT_MODULE || 'playwright');
const {
  ROUTES, scan, checkSkipLink, checkSpecialistCardFocus, checkSpecialistFilterChips, checkSpecialistSearchTargets,
  checkHomeMapFilters, checkFooterSocialLinks, checkMobileDrawerClose, checkPhoneGroupControls, proveImageAltGate, gatedFindings,
} = require('./accessibility.cjs');
const { collect, writeCoverage } = require('./css_coverage.cjs');
const { mockGoogleMaps, recordCatalogMapStyles } = require('./catalog_map_coverage.cjs');
const checkFirstScreen = require('../../tests/home_first_screen.browser.js');

const viewportWidths = [390, 1366];
const publicIconFont = { filename: 'MaterialSymbolsRounded-Public.woff2', maxBytes: 300_000 };
const eventIconFont = { filename: 'MaterialSymbolsRounded-Events.woff2', maxBytes: 40_000 };
const iconFontBudgets = {
  home: { filename: 'MaterialSymbolsRounded-Home.woff2', maxBytes: 75_000 },
  catalog: publicIconFont,
  'catalog-filtered': publicIconFont,
  'catalog-empty': publicIconFont,
  place: publicIconFont,
  events: eventIconFont,
  'event-detail': eventIconFont,
  specialists: publicIconFont,
  'specialist-detail': publicIconFont,
};

async function recordInteractiveStyles(page, name, width) {
  if (/^catalog-(az|ru|en)$/.test(name)) {
    await recordCatalogMapStyles(page);
  }
  if (name.startsWith('catalog-') && width === 390) {
    await page.locator('.mobile-search-filter[data-filters-open]:visible').first().click();
    await page.locator('body.filters-drawer-open').waitFor();
    const category = page.locator('#custom-select-category .km-custom-select__trigger');
    await category.click();
    await page.locator('#custom-select-category [role="listbox"]').waitFor({ state: 'visible' });
  } else if (name.startsWith('home-') && width === 390) {
    const list = page.locator('[data-home-explorer-tab="list"]');
    if (await list.isVisible()) await list.click();
  } else if (name.startsWith('place-') && !name.startsWith('place-add-')) {
    await page.locator('.place-ticket__call[data-phone-reveal]').press('Enter');
    const touch = width === 390;
    if (touch) {
      for (const selector of ['.detail-back', '[data-copy-address]', '.detail-map__directions-btn', '.detail-map__app-chip']) {
        for (const control of await page.locator(selector).all()) {
          await checkTouchTarget(control, `${selector} on the place page at ${width}px`, 21);
        }
      }
      const viewport = page.viewportSize();
      const bar = page.locator('.detail-mobile-bar:not(.is-tucked):not([inert])');
      for (const mobileWidth of [320, viewport.width]) {
        await page.setViewportSize({ ...viewport, width: mobileWidth });
        await page.locator('footer.site-footer').evaluate(footer => {
          footer.scrollIntoView({ block: 'end', behavior: 'instant' });
        });
        await checkPhoneGroupControls(bar.locator('.km-phone-group'), { touch });
        const number = bar.locator('.km-phone-number');
        assert(await number.evaluate(node => node.scrollWidth <= node.clientWidth
          && node.scrollHeight <= node.clientHeight), `The full contact number must fit at ${mobileWidth}px`);
      }
    }
    await checkPhoneGroupControls(page.locator('.place-ticket__call.km-phone-group'), { touch });
    await page.locator('.detail-contacts__more summary').first().press('Enter');
    await checkPhoneGroupControls(page.locator('.km-phone-group--secondary').first(), { touch });
    const photos = page.locator('[data-km-pstack-card]').first();
    if (await photos.isVisible()) await photos.click();
  } else if (name.startsWith('faq-')) {
    const accordion = page.locator('.faq-accordion-item').nth(1);
    await accordion.locator('summary').click();
    assert.notEqual(await accordion.getAttribute('open'), null);
  } else if (name.startsWith('password-reset-') && width === (name.endsWith('-ru') ? 1366 : 390)) {
    // Submit once per locale to stay within the empty identity's three-attempt budget.
    await Promise.all([
      page.waitForNavigation({ waitUntil: 'load' }),
      page.locator('form.register-form').evaluate(form => form.requestSubmit()),
    ]);
    await page.locator('form.register-form .auth-field-error').waitFor({ state: 'visible' });
  }
}

async function capture(browser, fixture, origin, name, route, width, output, menu, options) {
  const authenticated = name.startsWith('account-') || name.startsWith('place-add-');
  const viewport = { width, height: width === 390 ? 844 : 900 };
  const browserContext = await context(browser, origin, width);
  try {
    // Use the real QA session only for the protected pages.
    if (authenticated) {
      await browserContext.addCookies([{ ...fixture.session, url: origin }]);
    }
    const page = await browserContext.newPage();
    await page.setViewportSize(viewport);
    if (options.cssCoverage) await page.coverage.startCSSCoverage({ resetOnNavigation: false });
    const time = Date.parse(fixture.now);
    await page.clock.install({ time: new Date(time - 2000) });
    await page.clock.pauseAt(new Date(time));
    // Force lazy photos to load during parsing so offscreen content is ready
    // without scrolling. Removing sizes=auto is required for eager srcsets.
    await page.route(url => url.origin === origin, async route => {
      if (route.request().resourceType() !== 'document') return route.fallback();
      const response = await route.fetch({ maxRedirects: 0 });
      if (!response.ok() || !response.headers()['content-type']?.includes('text/html')) {
        return route.fulfill({ response });
      }
      const html = (await response.text()).replace(/<img\b[^>]*>/gi, tag => {
        if (!/\bloading=(["'])lazy\1/i.test(tag)) return tag;
        return tag.replace(/\bloading=(["'])lazy\1/i, 'loading="eager"')
          .replace(/\bsizes=(["'])auto,\s*/i, 'sizes=$1');
      });
      return route.fulfill({ response, body: html });
    });
    const failures = new Set();
    const iconFonts = new Map();
    page.on('pageerror', error => failures.add(error.message));
    page.on('console', message => {
      if (message.type() === 'error' && !message.text().includes('net::ERR_BLOCKED_BY_CLIENT')) {
        failures.add(message.text());
      }
    });
    page.on('response', response => {
      const url = new URL(response.url());
      if (url.origin !== origin) return;
      if (response.status() >= 400) failures.add(`HTTP ${response.status()} ${url.pathname}`);
      const filename = path.basename(url.pathname);
      if (/^MaterialSymbolsRounded(?:-[A-Za-z0-9]+)?\.woff2$/.test(filename)) {
        iconFonts.set(filename, Number(response.headers()['content-length']));
      }
    });
    const destination = new URL(route, origin);
    const response = await page.goto(destination.href, { waitUntil: 'load' });
    assert.equal(response?.status(), 200);
    assert.equal(new URL(page.url()).pathname, destination.pathname);
    assert.equal(await page.locator('html').getAttribute('lang'), name.slice(-2));
    const heading = fixture.markers[name];
    if (heading) {
      assert(await page.getByText(heading, { exact: false }).first().isVisible(), `Missing fixture: ${heading}`);
    }
    if (menu) {
      const toggle = page.locator('button[aria-controls="km-mobile-drawer"]');
      await toggle.click();
      await page.locator('#km-mobile-drawer').waitFor({ state: 'visible' });
      assert.equal(await toggle.getAttribute('aria-expanded'), 'true');
      await page.mouse.move(0, 0);
    }
    // Capture the hydrated below-fold map in full-page screenshots without altering
    // the page's initial request timing in the separate Lighthouse run.
    const toolbar = page.locator('.home-map-toolbar');
    if (await toolbar.count()) {
      await toolbar.dispatchEvent('focusin');
      await page.locator('#home-map[data-map-bootstrap-started="1"]').waitFor({ state: 'attached' });
      await page.locator('.home-explorer-workspace').dispatchEvent('focusin');
      await page.locator('[data-home-map-explorer][data-kmfx-ready="1"]').waitFor({ state: 'attached' });
    }
    const walkthrough = page.locator('#how-it-works');
    if (await walkthrough.count()) {
      await walkthrough.dispatchEvent('focusin');
      await page.waitForFunction(() => ['home_scene_layout.css', 'home_scene_details.css'].every(
        file => [...document.styleSheets].some(stylesheet => stylesheet.href?.endsWith(`/${file}`)),
      ));
    }
    if (await page.locator('[data-places-rail]').count()) {
      const stylesReady = await page.evaluate(() => Promise.all(['home-rail-card-refinements', 'home-rail-presentation-styles', 'home-rail-card-styles']
        .map(id => window.KidsMapLoadDeferredStyle(document.getElementById(id)))));
      assert(stylesReady.every(Boolean), 'Homepage rail styles needed for full-page capture');
    }
    const nearby = page.locator('[data-nearby]');
    if (await nearby.count()) {
      await nearby.dispatchEvent('focusin');
      await page.waitForFunction(() => [...document.querySelectorAll('template[data-place-nearby-styles]')]
        .every(anchor => anchor.nextElementSibling?.sheet));
    }
    const sectionStyles = await page.evaluate(() => Promise.all(
      [
        'home-specialist-styles', 'home-event-controls-styles', 'home-afisha-card-styles', 'home-section-styles',
        'home-phone-styles', 'home-guide-styles', 'home-scene-presentation-styles',
        'place-related-styles', 'place-reviews-layout', 'place-reviews-byline',
        'catalog-lower-styles',
      ]
        .map(id => document.getElementById(id)).filter(Boolean)
        .map(anchor => window.KidsMapLoadDeferredStyle(anchor)),
    ));
    assert(sectionStyles.every(Boolean), 'Section styles needed for full-page capture');
    if (name === 'catalog-ru' && width === 390) {
      const transitions = await page.locator(
        '.catalog-expansion-banner__btn, .catalog-seo-column, .catalog-seo-link-item',
      ).evaluateAll(nodes => nodes.flatMap(node => getComputedStyle(node).transitionDuration.split(',')));
      const arrowTransitions = await page.locator('.catalog-seo-link-item:not(.catalog-seo-link-item--plain)')
        .evaluateAll(nodes => nodes.flatMap(node => getComputedStyle(node, '::after').transitionDuration.split(',')));
      assert(transitions.length > 0, 'The catalog fixture includes the lower sections');
      assert(arrowTransitions.length > 0, 'The catalog fixture includes the shortcut chevrons');
      assert([...transitions, ...arrowTransitions].every(duration => Number.parseFloat(duration) <= 0.001),
        'The catalog lower sections respect reduced motion');
    }
    const footer = page.locator('.site-footer');
    if (await footer.count()) {
      await footer.dispatchEvent('focusin');
      await page.locator('.site-footer[data-footer-ready]').waitFor({ state: 'attached' });
    }
    // Freeze decorative CSS as well as the JS clock before layout is sampled.
    await page.addStyleTag({
      content: '*, *::before, *::after { animation: none !important; transition: none !important; }',
    });
    await page.evaluate(() => document.fonts.ready.then(() => {}));
    const fontBudget = iconFontBudgets[name.slice(0, -3)];
    if (fontBudget) {
      assert.deepEqual([...iconFonts.keys()], [fontBudget.filename], 'Only the expected local icon font is loaded');
      const bytes = iconFonts.get(fontBudget.filename);
      assert(bytes > 0 && bytes <= fontBudget.maxBytes, `${fontBudget.filename}: ${bytes} bytes`);
    }
    if (fontBudget === eventIconFont) {
      const missing = await page.evaluate(() => {
        const context = document.createElement('canvas').getContext('2d');
        context.font = '24px "Material Symbols Rounded"';
        const labels = [...document.querySelectorAll('.material-symbols-rounded, .material-symbols-outlined')]
          .map(icon => icon.textContent.trim()).filter(label => /^[a-z0-9_]+$/.test(label));
        return [...new Set(labels)].filter(label => context.measureText(label).width > 25);
      });
      assert.deepEqual(missing, [], 'Afisha icons render as single glyphs');
    }
    await page.waitForFunction(() => [...document.images].every(image => {
      if (!image.getClientRects().length || !image.getAttribute('src')) return true;
      if (new URL(image.src).origin !== location.origin) return true;
      return image.complete && image.naturalWidth > 0;
    }), null, { polling: 50 });
    if (!options.cssCoverage) await page.waitForLoadState('networkidle');
    await page.evaluate(async () => {
      const images = [...document.images].filter(image => image.naturalWidth && image.getClientRects().length);
      await Promise.all(images.map(image => image.decode()));
    });
    const overflow = await page.evaluate(() => ({
      viewport: document.documentElement.clientWidth,
      width: document.documentElement.scrollWidth,
      height: Math.max(document.body.scrollHeight, document.documentElement.scrollHeight,
        document.body.offsetHeight, document.documentElement.offsetHeight, document.documentElement.clientHeight),
    }));
    assert(overflow.width <= overflow.viewport, `Horizontal overflow (${overflow.width} > ${overflow.viewport}px)`);
    if (!options.axeOnly && !options.cssCoverage && name !== 'login-ru') {
      const filename = `${name}${menu ? '-menu' : ''}-${width}.png`;
      await page.screenshot({
        path: path.join(output, filename), fullPage: !menu, animations: 'disabled',
        caret: 'hide', scale: 'css',
        // Invisible off-canvas descendants can enlarge Playwright's full-page rectangle.
        clip: menu ? undefined : { x: 0, y: 0, width, height: overflow.height },
      });
      console.log(`Captured ${filename}`);
    }
    if (options.cssCoverage) {
      if (!menu) {
        try {
          await recordInteractiveStyles(page, name, width);
        } catch (error) {
          options.coverageErrors.push(`${name} ${width}px: ${error.message}`);
        }
      }
      collect(options.cssCoverage, await page.coverage.stopCSSCoverage(), origin);
      console.log(`Covered ${name}${menu ? ' menu' : ''} ${width}px`);
    } else if (!menu && ROUTES.has(name)) {
      await page.clock.resume();
      options.accessibility.push({ name, width, violations: await scan(page) });
      console.log(`Checked accessibility for ${name} at ${width}px`);
      if (name === 'place-ru' && width === 390) await proveImageAltGate(page);
    }
    if (!options.cssCoverage && !menu && (ROUTES.has(name) || name.startsWith('home-'))) {
      await checkSkipLink(page);
      console.log(`Checked skip link for ${name} at ${width}px`);
      if (name === 'specialists-ru' && width === 390) {
        await checkSpecialistCardFocus(page);
        await checkSpecialistSearchTargets(page);
        await checkSpecialistFilterChips(page);
      }
      if (name === 'home-ru' && width === 390) {
        await checkHomeMapFilters(page);
        await checkFooterSocialLinks(page);
      }
    }
    if (!options.cssCoverage && menu) {
      await page.clock.resume();
      await page.keyboard.press('Escape');
      await checkMobileDrawerClose(page);
      console.log('Checked drawer close tap target and focus');
    }
    assert.deepEqual([...failures], [], 'Browser console, exceptions and same-origin HTTP errors');
  } catch (error) {
    throw new Error(`${name} at ${width}px: ${error.message}`, { cause: error });
  } finally {
    await browserContext.close();
  }
}

async function checkPhotoStackTaps(browser, origin, route, width) {
  const local = await browser.newContext({
    viewport: { width, height: 844 }, isMobile: true, hasTouch: true,
    deviceScaleFactor: 2, reducedMotion: 'reduce',
  });
  try {
    await local.route('**/*', request =>
      new URL(request.request().url()).origin === origin ? request.continue() : request.abort());
    const page = await local.newPage();
    assert.equal((await page.goto(new URL(route, origin).href)).status(), 200);
    const stack = page.locator('[data-km-pstack].is-ready');
    const counter = stack.locator('[data-km-pstack-current]');
    for (const [direction, offset, current] of [['next', 21, '2'], ['prev', -21, '1']]) {
      const button = stack.locator(`[data-km-pstack-${direction}]`);
      await button.evaluate(node => node.scrollIntoView({ block: 'center', behavior: 'instant' }));
      const { x, y, width: size, height } = await button.boundingBox();
      const edge = { x: x + size / 2 + offset, y: y + height / 2 };
      assert(await button.evaluate((node, point) =>
        node.contains(document.elementFromPoint(point.x, point.y)), edge),
      `The ${direction} photo button must receive a tap 21px from its centre on ${route} at ${width}px`);
      await page.touchscreen.tap(edge.x, edge.y);
      await counter.filter({ hasText: new RegExp(`^${current}$`) }).waitFor();
    }
  } finally {
    await local.close();
  }
}

async function checkHomepageLocales(browser, fixture, origin) {
  const routes = new Map([...fixture.routes, ...fixture.coverage_routes]);
  for (const language of ['az', 'ru', 'en']) {
    const route = routes.get(`home-${language}`);
    assert(route, `Missing homepage fixture for ${language}`);
    for (const width of [390, 1440]) {
      const local = await context(browser, origin);
      try {
        await checkFirstScreen(await local.newPage(), origin + route, width);
        console.log(`Checked homepage gallery and deferred map for ${language} at ${width}px`);
      } finally {
        await local.close();
      }
    }
    const place = routes.get(`place-${language}`);
    assert(place, `Missing place fixture for ${language}`);
    for (const width of [320, 390]) {
      await checkPhotoStackTaps(browser, origin, route, width);
      await checkPhotoStackTaps(browser, origin, place, width);
    }
    console.log(`Checked photo stack edge taps on the homepage and a place for ${language}`);
    for (const width of [764, 820]) {
      const local = await context(browser, origin, width);
      try {
        await checkFirstScreen.checkTabletLayout(await local.newPage(), origin + route, width);
        console.log(`Checked homepage gallery and event rail for ${language} at ${width}px`);
      } finally {
        await local.close();
      }
    }
  }
}

async function checkEventMapFetch(browser, fixture, origin, route) {
  const local = await context(browser, origin, 390);
  try {
    const page = await local.newPage();
    await page.setViewportSize({ width: 390, height: 420 });
    await page.clock.setFixedTime(new Date(fixture.now));
    await mockGoogleMaps(page, 'kidsMapHomeMapGoogleLoaded');
    let requests = 0;
    await page.route('**/api/events/map/', async request => {
      requests++;
      if (requests === 1) await request.fulfill({ status: 503, body: 'Unavailable' });
      else await request.continue();
    });
    assert.equal((await page.goto(new URL(route, origin).href)).status(), 200);
    assert.equal(requests, 0, 'The offscreen map did not request events');
    assert.equal(await page.locator('#home-map-events').count(), 0, 'The homepage HTML did not embed event cards');
    const section = page.locator('#home-map-section');
    await section.scrollIntoViewIfNeeded();
    const retry = section.locator('[data-home-events-retry]');
    await retry.waitFor();
    assert.equal(requests, 1);
    await section.locator('.km-mode--places').click();
    await page.waitForFunction(() => document.querySelector('#home-map')?.__kidsMapMounted?.engine === 'google');
    const [response] = await Promise.all([
      page.waitForResponse(value => value.url().endsWith('/ru/api/events/map/') && value.ok()),
      retry.click(),
    ]);
    const events = (await response.json()).points;
    assert.equal(events.length, 16);
    await retry.waitFor({ state: 'hidden' });
    await section.locator('.km-mode--events').click();
    await section.locator('[data-home-explorer-tab="list"]').click();
    await section.locator('[data-km-evlist]').first().waitFor();
    assert.equal(await section.locator('[data-km-evlist]').count(), events.length);
    await page.setViewportSize({ width: 390, height: 844 });
    await section.locator('[data-home-explorer-tab="map"]').click();
    const workspace = page.locator('.home-explorer-workspace');
    await workspace.locator('.kmfx-expand').click();
    await workspace.locator('[data-kmfx-view="list"]').click();
    await workspace.locator('[data-km-evlist]').first().waitFor();
    assert.equal(await workspace.locator('[data-km-evlist]').count(), events.length);
    await workspace.locator('.kmfx-close').click();
    await workspace.locator('.kmfx-close').waitFor({ state: 'hidden' });
    await page.waitForFunction(() => document.activeElement.matches('[data-home-explorer-tab=list][aria-selected=true]'));
    assert.equal(requests, 2);
    console.log('Checked deferred homepage event fetch, failure, retry and fullscreen list');
  } finally {
    await local.close();
  }
}

async function checkHomeMapEvents(browser, fixture, origin, output) {
  const scenario = path.resolve(__dirname, '../../tests/home_map_event_list.browser.js');
  const check = vm.runInThisContext(fs.readFileSync(scenario, 'utf8'), { filename: scenario });
  const routes = new Map([...fixture.routes, ...fixture.coverage_routes]);
  await checkEventMapFetch(browser, fixture, origin, routes.get('home-ru'));
  const results = [];
  for (const language of ['az', 'ru', 'en']) {
    const route = routes.get(`home-${language}`);
    assert(route, `Missing homepage fixture for ${language}`);
    for (const width of [390, 767, 768, 1366]) {
      const local = await context(browser, origin, width);
      try {
        const page = await local.newPage();
        const errors = [];
        page.on('pageerror', error => errors.push(error.message));
        await page.clock.setFixedTime(new Date(fixture.now));
        await mockGoogleMaps(page, 'kidsMapHomeMapGoogleLoaded');
        const response = await page.goto(new URL(route, origin).href, { waitUntil: 'domcontentloaded' });
        assert.equal(response?.status(), 200);
        assert.equal(await page.locator('html').getAttribute('lang'), language);
        const [result] = await check(page, [width]);
        assert.equal(result.engine, 'google', 'Expected the local Google Maps fixture');
        assert.deepEqual(errors, [], 'Homepage map exceptions');
        results.push({ language, ...result });
        console.log(`Checked homepage map events for ${language} at ${width}px`);
      } catch (error) {
        throw new Error(`Homepage map events for ${language} at ${width}px: ${error.message}`, { cause: error });
      } finally {
        await local.close();
      }
    }
  }
  fs.writeFileSync(path.join(output, '..', 'home-map-events.json'), JSON.stringify(results, null, 2) + '\n');
}

async function checkNewestFilters(browser, fixture, origin) {
  const browserContext = await context(browser, origin, 1366);
  try {
    const page = await browserContext.newPage();
    const newest = new URL(fixture.newest_url, origin);
    await page.addInitScript(() => {
      window.addEventListener('pagereveal', event => {
        window.newestNavigationAnimated = Boolean(event.viewTransition);
      }, { once: true });
    });
    const assertReducedNavigation = async () => {
      await page.waitForFunction(() => typeof window.newestNavigationAnimated === 'boolean');
      assert.equal(await page.evaluate(() => window.newestNavigationAnimated), false,
        'Reduced-motion navigation must not create a view transition');
    };
    const filterRequests = [];
    page.on('request', request => {
      if (new URL(request.url()).pathname === newest.pathname && request.url().includes('?')) {
        filterRequests.push(request.isNavigationRequest());
      }
    });

    await page.goto(newest.href);
    const form = page.locator('#filters-form');
    await form.locator('.km-custom-select__trigger').first().click();
    const category = form.locator('[role="option"][data-value="ART"]');
    await Promise.all([
      page.waitForURL(url => url.pathname === newest.pathname && url.searchParams.get('category') === 'ART'),
      category.click(),
    ]);
    assert.equal(await form.locator('select[name="category"]').inputValue(), 'ART');
    await assertReducedNavigation();
    assert(await page.locator('.new-timeline-grid .card').first().isVisible());

    const district = form.locator('select[name="district"]');
    await district.waitFor({ state: 'visible' });
    const districtValue = await district.locator('option:not([value=""])').first().getAttribute('value');
    await Promise.all([
      page.waitForURL(url => url.pathname === newest.pathname && url.searchParams.get('district') === districtValue),
      district.selectOption(districtValue),
    ]);
    assert.equal(await district.inputValue(), districtValue);
    await assertReducedNavigation();
    assert.deepEqual(filterRequests, [true, true], 'Each Newest filter should make one navigation request');
    console.log('Checked New Places filters on desktop');
  } finally {
    await browserContext.close();
  }
}

async function checkCatalogToolbarOnTablet(browser, fixture, origin) {
  const browserContext = await context(browser, origin, 821);
  try {
    const page = await browserContext.newPage();
    const catalog = new URL(new Map(fixture.routes).get('catalog-ru'), origin);
    for (const sort of ['new', 'reviews_desc']) {
      catalog.searchParams.set('sort', sort);
      const response = await page.goto(catalog.href);
      assert.equal(response.status(), 200);
      const positions = await page.locator('.catalog-layout .results-toolbar').evaluate(toolbar => {
        toolbar.scrollIntoView({ block: 'center', behavior: 'instant' });
        const { left, right } = toolbar.getBoundingClientRect();
        const controls = toolbar.querySelectorAll(
          '.results-count-text, [data-catalog-list-view], [data-catalog-map-open], [data-sort-trigger]',
        );
        return Array.from(controls, element => {
          const bounds = element.getBoundingClientRect();
          const hit = document.elementFromPoint(bounds.x + bounds.width / 2, bounds.y + bounds.height / 2);
          return {
            label: element.textContent.trim(),
            reachable: element.contains(hit),
            fits: bounds.left >= left - 1 && bounds.right <= right + 1,
          };
        });
      });
      assert.equal(positions.length, 4);
      assert.ok(
        positions.every(item => item.reachable && item.fits),
        `Catalog toolbar at 821px: ${JSON.stringify(positions)}`,
      );
    }
    console.log('Checked catalog toolbar and sorting at 821px');
  } finally {
    await browserContext.close();
  }
}

async function checkCatalogToolbarTouchTargets(browser, fixture, origin) {
  const browserContext = await browser.newContext({
    viewport: { width: 768, height: 844 }, isMobile: true, hasTouch: true,
    deviceScaleFactor: 2, reducedMotion: 'reduce',
  });
  try {
    await browserContext.route('**/*', route =>
      new URL(route.request().url()).origin === origin ? route.continue() : route.abort());
    const page = await browserContext.newPage();
    const catalog = new URL(new Map(fixture.routes).get('catalog-ru'), origin);
    for (const width of [768, 390]) {
      await page.setViewportSize({ width, height: 844 });
      assert.equal((await page.goto(catalog.href)).status(), 200);
      const controls = page.locator(
        '[data-catalog-list-view], [data-catalog-map-open], [data-sort-trigger], .results-toolbar-actions [data-filters-open]',
      ).filter({ visible: true });
      assert.equal(await controls.count(), width === 390 ? 4 : 3);
      for (const control of await controls.all()) {
        await checkTouchTarget(control, `Catalog toolbar control at ${width}px`);
      }
    }

    const filters = page.locator('.results-toolbar-actions [data-filters-open]');
    await filters.tap();
    const close = page.locator('[data-filters-close]');
    await close.tap({ trial: true });
    await checkTouchTarget(close, 'Catalog filter close button');
    await close.tap();
    await page.locator('body.filters-drawer-open').waitFor({ state: 'detached' });
    assert(await filters.evaluate(button => button === document.activeElement), 'Return focus to the filter button');

    const list = page.locator('[data-catalog-list-view]');
    const map = page.locator('[data-catalog-map-open]');
    await list.focus();
    await page.keyboard.press('Tab');
    assert(await map.evaluate(node => document.activeElement === node
      && node.matches(':focus-visible') && getComputedStyle(node).outlineStyle === 'solid'));
    const { x, y, width, height } = await map.boundingBox();
    await page.touchscreen.tap(x + width / 2, y + height / 2 + 21.75);
    const panel = page.locator('[data-catalog-map-panel]');
    await panel.waitFor({ state: 'visible' });
    assert.equal(await map.getAttribute('aria-pressed'), 'true');
    await list.press('Enter');
    await panel.waitFor({ state: 'hidden' });
    assert.equal(await list.getAttribute('aria-pressed'), 'true');
    console.log('Checked catalog toolbar touch targets and switching');

    const filtered = new URL(new Map(fixture.routes).get('catalog-filtered-ru'), origin);
    for (const width of [390, 820]) {
      const search = await browserContext.newPage();
      await search.setViewportSize({ width, height: 844 });
      assert.equal((await search.goto(filtered.href)).status(), 200);
      const target = width === 390 ? '#catalog-hero-search-input' : '#catalog-mobile-search';
      if (width === 390) {
        const submit = search.locator('.catalog-hero-search .hero-search-submit');
        const { height } = await submit.boundingBox();
        assert(height >= 44, 'The search submit button keeps its 44px height');
      }
      await search.locator(target).fill(filtered.searchParams.get('q'));
      const clear = search.locator(`[data-search-target="${target.slice(1)}"]:visible`);
      await checkTouchTarget(clear, `Search clear at ${width}px`, 21);
      const { x, y, width: size, height } = await clear.boundingBox();
      await Promise.all([
        search.waitForURL(url => url.pathname === filtered.pathname && !url.searchParams.get('q'), { timeout: 10_000 }),
        search.touchscreen.tap(x + size / 2, y + height / 2 + 21),
      ]);
      assert.equal(await search.locator(target).inputValue(), '');
      await search.close();
    }
    console.log('Checked mobile catalog search clear at 390px and 820px');
    await page.setViewportSize({ width: 320, height: 740 });
    await checkNarrowCatalogFilters(page, fixture, origin);
  } finally {
    await browserContext.close();
  }
}

async function checkNarrowCatalogFilters(page, fixture, origin) {
  const catalog = new URL(new Map(fixture.routes).get('catalog-ru'), origin);
  assert.equal((await page.goto(catalog.href)).status(), 200);
  // Reproduce a long selected label without tying this fixture to a particular taxonomy ID.
  await page.locator('#custom-select-category .km-custom-select__trigger-text').evaluate(label => {
    label.textContent = 'Научные и интерактивные музеи (1)';
  });
  const open = page.locator('[data-filters-open]:visible:not([data-filter-focus])').first();
  await open.tap();
  const close = page.locator('[data-filters-close]');
  await close.tap({ trial: true });
  await page.evaluate(() => document.fonts.ready);
  const sheet = page.locator('#filters-form');
  assert(await sheet.evaluate(form => form.scrollWidth <= form.clientWidth && form.scrollLeft === 0),
    'A long selected label must not pan the filter sheet at 320px');
  await checkTouchTarget(close, 'Narrow catalog filter close button');
  await close.tap();
  await page.locator('body.filters-drawer-open').waitFor({ state: 'detached' });
  assert(await open.evaluate(button => button === document.activeElement), 'Return focus after narrow filters');
  console.log('Checked a long label in the 320px catalog filter sheet');
}

async function checkTouchTarget(control, description, offset = 21.75) {
  assert(await control.evaluate((node, offset) => {
    node.scrollIntoView({ block: 'center', behavior: 'instant' });
    const { left, top, width, height } = node.getBoundingClientRect();
    const x = left + width / 2;
    const y = top + height / 2;
    const hit = (x, y) => node.contains(document.elementFromPoint(x, y));
    return hit(x, y - offset) && hit(x, y + offset)
      && hit(x - offset, y) && hit(x + offset, y);
  }, offset), `${description} needs a reachable 44px target`);
}

async function checkAfishaCalendar(page, events) {
  const calendar = new URL(events);
  calendar.search = '?view=calendar&month=2032-02&date=2032-02-01&q=concert';
  assert.equal((await page.goto(calendar.href)).status(), 200);
  for (const width of [320, 390, 1024]) {
    await page.setViewportSize({ width, height: 844 });
    await page.evaluate(async () => {
      await document.fonts.ready;
      await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    });
    const controls = page.locator('.km-cal__nav, .km-cal__today, a.km-cal__day');
    assert.equal(await controls.count(), 32, 'February 2032 has 29 days and three navigation links');
    for (const control of await controls.all()) {
      await checkTouchTarget(control, 'Afisha calendar control at ' + width);
    }
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  }
  await page.setViewportSize({ width: 390, height: 844 });
  let navigations = 0;
  page.on('request', request => {
    if (request.isNavigationRequest() && request.frame() === page.mainFrame()) navigations++;
  });
  const form = page.locator('#events-filters form');
  const field = name => form.locator('[name="' + name + '"]');
  for (const selector of [
    '[data-date="2032-02-02"]', '[data-date="2032-02-03"]', '[data-date="2032-02-02"]',
    '[data-events-month="next"]', '[data-events-month="previous"]', '[data-events-month="next"]',
  ]) {
    const link = page.locator('[data-km-calendar] a' + selector);
    const target = new URL(await link.getAttribute('href'), calendar);
    await Promise.all([page.waitForURL(target.href), link.click()]);
    const date = target.searchParams.get('date');
    assert.equal(await page.locator('.km-cal__day[aria-current="date"]').getAttribute('data-date'), date);
    assert.equal(await field('date').inputValue(), date, 'Filters must submit the selected day on repeat visits');
    assert.equal(await field('month').inputValue(), target.searchParams.get('month'));
    assert.equal(await field('q').inputValue(), 'concert');
  }
  assert.equal(navigations, 0, 'Revisiting a month must not reload the document');

  await page.locator('.events-filters__toggle').click();
  await form.locator('.events-more-filters summary').click();
  const fields = form.locator('.events-filter-input, .events-filter-select, .events-more-filters summary, .events-free-control');
  for (const control of await fields.all()) {
    const box = await control.boundingBox();
    assert(box && box.height >= 44 && box.width >= 44, 'Afisha filters need a 44px target');
  }
  await field('age_from').fill('4');
  await field('age').fill('6');
  assert.equal(await field('age_from').inputValue(), '');
  await field('date_from').fill('2032-03-04');
  await field('date_filter').selectOption('tomorrow');
  assert.equal(await field('date_from').inputValue(), '');
  await Promise.all([page.waitForURL(url => url.searchParams.get('date_filter') === 'tomorrow'),
    form.locator('button[type=submit]').click()]);
  const submitted = new URL(page.url()).searchParams;
  assert.equal(submitted.get('view'), 'list');
  assert(!submitted.has('month') && !submitted.has('date'), 'The chosen period replaces the calendar selection');
  assert.equal(submitted.get('age'), '6');
  assert.equal(submitted.get('q'), 'concert');
  console.log('Checked repeat day and month visits and submitted Afisha filters');
}

async function checkAfishaHero(browser, fixture, origin) {
  const local = await browser.newContext({
    viewport: { width: 390, height: 844 }, deviceScaleFactor: 3, isMobile: true, reducedMotion: 'reduce',
  });
  try {
    await local.route('**/*', route =>
      new URL(route.request().url()).origin === origin ? route.continue() : route.abort());
    const page = await local.newPage();
    const requests = [];
    page.on('request', request => {
      if (request.resourceType() === 'image') requests.push(request.url());
    });
    const events = new URL(new Map(fixture.routes).get('events-ru'), origin);
    assert.equal((await page.goto(events.href)).status(), 200);
    const hero = await page.locator('.km-afisha-hero__art').evaluate(async image => {
      await image.decode();
      const candidates = image.srcset.split(',').map(item => new URL(item.trim().split(' ')[0], image.baseURI).href);
      return { candidates, current: image.currentSrc, original: image.src };
    });
    assert.notEqual(hero.current, hero.original, 'High-density phones should avoid the full desktop illustration');
    assert.deepEqual(requests.filter(url => hero.candidates.includes(url)), [hero.current],
      'Preload and picture must share a single request for the selected hero');
    console.log('Checked the Afisha illustration on a 3x phone');
  } finally {
    await local.close();
  }
}

async function checkAfishaTouchTargets(browser, fixture, origin) {
  const local = await browser.newContext({
    viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true, reducedMotion: 'reduce',
  });
  try {
    await local.route('**/*', route =>
      new URL(route.request().url()).origin === origin ? route.continue() : route.abort());
    const page = await local.newPage();
    const events = new URL(new Map(fixture.routes).get('events-ru'), origin);
    assert.equal((await page.goto(events.href)).status(), 200);
    await page.evaluate(() => document.fonts.ready);
    const hub = page.locator('.events-hub');
    const dates = hub.locator('.events-chip');
    assert(await dates.count() >= 5, 'Afisha fixture needs the date shortcuts');
    for (const width of [390, 1024]) {
      await page.setViewportSize({ width, height: 844 });
      const controls = hub.locator('.events-chip, .events-mode-btn, .events-filters__toggle');
      for (const control of await controls.all()) {
        await checkTouchTarget(control, 'Afisha ' + (await control.getAttribute('class')) + ' at ' + width);
      }
    }
    await checkAfishaCalendar(page, events);
    console.log('Checked Afisha dates, display modes and filters at 390px and 1024px');
  } finally {
    await local.close();
  }
}

async function checkFooterLegalTouch(browser, fixture, origin) {
  const browserContext = await browser.newContext({
    viewport: { width: 320, height: 900 }, isMobile: true, hasTouch: true,
    reducedMotion: 'reduce',
  });
  try {
    await browserContext.route('**/*', route =>
      new URL(route.request().url()).origin === origin ? route.continue() : route.abort());
    const page = await browserContext.newPage();
    const catalog = new URL(new Map(fixture.routes).get('catalog-ru'), origin);
    assert.equal((await page.goto(catalog.href)).status(), 200);
    const footer = page.locator('.site-footer');
    await footer.dispatchEvent('focusin');
    await page.locator('.site-footer[data-footer-ready]').waitFor({ state: 'attached' });
    const links = footer.locator('.footer-legal-links a');
    const first = links.first();
    await first.evaluate(node => node.scrollIntoView({ block: 'center', behavior: 'instant' }));
    const { x, y, width, height } = await first.boundingBox();
    const second = await links.nth(1).boundingBox();
    assert(second.y >= y + height + 4, 'Wrapped legal links need space between touch targets');
    const target = new URL(await first.getAttribute('href'), origin);
    await Promise.all([
      page.waitForURL(url => url.href !== catalog.href),
      page.touchscreen.tap(x + width / 2, y + height - 1),
    ]);
    assert.equal(page.url(), target.href, 'The tap must follow the first legal link');
    console.log('Checked the bottom edge of a footer legal link');
  } finally {
    await browserContext.close();
  }
}

async function checkMobileHome(browser, fixture, origin) {
  const browserContext = await browser.newContext({
    viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true,
    reducedMotion: 'reduce',
  });
  try {
    await browserContext.route('**/*', route =>
      new URL(route.request().url()).origin === origin ? route.continue() : route.abort());
    const page = await browserContext.newPage();
    const requestedImages = new Set();
    page.on('request', request => {
      if (request.resourceType() === 'image') requestedImages.add(request.url());
    });
    const home = new URL(new Map(fixture.routes).get('home-ru'), origin);
    assert.equal((await page.goto(home.href)).status(), 200);
    const photos = page.locator('[data-rail-original] .card-media-img');
    await page.evaluate(() => document.fonts.ready);
    const candidates = await photos.evaluateAll(images => images.map(image => [
      image.src, ...image.srcset.split(',').filter(Boolean).map(source =>
        new URL(source.trim().split(' ')[0], image.baseURI).href),
    ]));
    assert(candidates.length >= 2, 'The phone fixture needs two recommendation photos');
    assert(!candidates.flat().some(url => requestedImages.has(url)),
      'Photos below the map must not compete with the first screen');
    await page.locator('[data-places-rail]').scrollIntoViewIfNeeded();
    const current = await photos.first().evaluate(async image => {
      await image.decode();
      return image.currentSrc;
    });
    assert(requestedImages.has(current) && await photos.first().isVisible(),
      'The first recommendation photo should load on scroll');

    const question = page.locator('.home-faq-item').first();
    await question.locator('summary').press('Enter');
    await page.waitForFunction(() => {
      const answer = document.querySelector('.home-faq-item[open] .home-faq-answer-wrapper');
      return answer && !answer.getAnimations().length;
    });
    const vote = question.locator('[data-vote="yes"]');
    await vote.evaluate(node => node.scrollIntoView({ block: 'center', behavior: 'instant' }));
    const { x, y, width, height } = await vote.boundingBox();
    assert(width >= 44 && height >= 44, 'The FAQ vote needs a 44px touch target in both axes');
    await page.touchscreen.tap(x + width - 1, y + height / 2);
    await question.locator('.home-faq-vote-thanks').waitFor({ state: 'visible' });
    console.log('Checked the edge of a home FAQ vote button');
  } finally {
    await browserContext.close();
  }
}

async function checkSpecialistDrawerLayers(page) {
  const button = page.locator('[data-km-filter-open]');
  const panel = page.locator('#km-specialists-filters');
  const back = page.locator('[data-back-to-top]');
  const checkLabels = async width => {
    const clipped = await panel.locator('.km-filter-group label[for], .km-select__value').evaluateAll(fields =>
      fields.filter(field => field.clientWidth && field.scrollWidth > field.clientWidth + 1)
        .map(field => field.textContent.trim()));
    assert.deepEqual(clipped, [], 'Specialist filter labels at ' + width + 'px');
  };
  for (const [width, height] of [[320, 640], [768, 1024]]) {
    await page.setViewportSize({ width, height });
    // Come back from the guides to the filters, as on a short results page.
    await page.locator('.site-footer').evaluate(node => node.scrollIntoView({ behavior: 'instant' }));
    await page.locator('.site-footer[data-footer-ready]').waitFor({ state: 'attached' });
    await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
    await button.evaluate(node => node.scrollIntoView({ block: 'center', behavior: 'instant' }));
    if (width === 320) await back.waitFor({ state: 'visible' });
    await button.tap();
    await page.locator('#km-specialists-filters.is-open').waitFor();
    const issues = await panel.evaluate(async drawer => {
      await Promise.all(drawer.getAnimations().map(animation => animation.finished));
      const problems = new Set();
      const rect = drawer.getBoundingClientRect();
      const backdrop = document.querySelector('.km-specialists-page .km-filter-overlay');
      if (document.elementFromPoint(innerWidth / 2, 36) !== backdrop) problems.add('uncovered header');
      for (const top of [0, drawer.scrollHeight]) {
        drawer.scrollTop = top;
        const actions = drawer.querySelector('.km-filter-actions').getBoundingClientRect();
        if (rect.bottom - actions.bottom > 2) problems.add('gap below actions');
        for (const control of drawer.querySelectorAll('.km-btn-apply, .km-btn-reset, .km-filter-close, .km-select__trigger')) {
          const box = control.getBoundingClientRect();
          if (!box.width) continue;
          if (box.height < 44) problems.add('short ' + control.classList[0]);
          if (control.matches('.km-select__trigger')) continue;
          for (let x = box.left + 5; x < box.right; x += 8) {
            const hit = document.elementFromPoint(x, box.top + box.height / 2);
            if (!control.contains(hit)) problems.add('covered ' + control.classList[0]);
          }
        }
      }
      return [...problems];
    });
    assert.deepEqual(issues, [], 'Specialist drawer targets at ' + width + 'px');
    await checkLabels(width);
    if (width === 768) await page.touchscreen.tap(width / 2, 36);
    else await page.keyboard.press('Escape');
    assert(await button.evaluate(node => document.activeElement === node));
    if (width === 320) await back.waitFor({ state: 'visible' });
  }
  await page.setViewportSize({ width: 769, height: 1024 });
  await page.waitForFunction(() => !document.getElementById('km-specialists-filters').inert);
  await checkLabels(769);
}

async function checkSpecialistFilterInteractions(browser, fixture, origin) {
  const browserContext = await browser.newContext({
    viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true,
    deviceScaleFactor: 2, reducedMotion: 'reduce',
  });
  try {
    await browserContext.route('**/*', route =>
      new URL(route.request().url()).origin === origin ? route.continue() : route.abort());
    const page = await browserContext.newPage();
    const route = new Map(fixture.routes).get('specialists-ru');
    assert.equal((await page.goto(new URL(route, origin).href)).status(), 200);
    await page.locator('[data-km-filter-open]').tap();
    const panel = page.locator('#km-specialists-filters');
    const format = panel.locator('.km-format-chip:has(input[value="online"])');
    const rating = panel.locator('.rating-filter-pill[data-select-value="4.5"]');
    for (const [chip, offset] of [[format, -21.75], [rating, 21.75]]) {
      await chip.evaluate(node => node.scrollIntoView({ block: 'center', behavior: 'instant' }));
      const { x, y, width, height } = await chip.boundingBox();
      await page.touchscreen.tap(x + width / 2, y + height / 2 + offset);
    }
    assert(await format.locator('input').isChecked(), 'A tap near the top must select the format');
    assert.equal(await rating.getAttribute('aria-pressed'), 'true', 'A tap near the bottom must select the rating');

    const trigger = panel.locator('.km-select__trigger').first();
    await trigger.press('Enter');
    const sheet = page.locator('.km-select__panel.is-visible');
    const list = sheet.getByRole('listbox');
    const search = sheet.getByRole('searchbox');
    await search.focus();
    await page.keyboard.press('Tab');
    assert(await list.evaluate(element => {
      const style = getComputedStyle(element);
      return document.activeElement === element && element.matches(':focus-visible') && style.outlineStyle === 'solid';
    }), 'The open mobile select must let Tab reach the visible list inside the filter drawer');
    assert.deepEqual(await scan(page, '.km-select__panel.is-visible'), [], 'axe violations in the open select');
    await page.keyboard.press('Escape');
    assert(await trigger.evaluate(element => document.activeElement === element));
    assert(await panel.evaluate(element => element.classList.contains('is-open')));
    // Restore the location controls hidden by the online-only format.
    await format.tap();
    assert(!(await format.locator('input').isChecked()));
    await page.keyboard.press('Escape');
    await checkSpecialistDrawerLayers(page);
    console.log('Checked specialist filter touch targets, drawer layers and the open select keyboard flow');
  } finally {
    await browserContext.close();
  }
}

async function main() {
  const [manifest, origin, output, mode] = process.argv.slice(2);
  const fixture = JSON.parse(fs.readFileSync(manifest, 'utf8'));
  const options = {
    axeOnly: mode === 'axe-only', accessibility: [], coverageErrors: [],
    cssCoverage: mode === 'css-coverage' ? new Map() : null,
  };
  const browser = await chromium.launch({ headless: true, args: ['--disable-webgl', '--disable-gpu', '--force-color-profile=srgb'] });
  try {
    if (mode === 'home-first-screen') {
      await checkHomepageLocales(browser, fixture, origin);
      return;
    }
    if (mode === 'home-map-events') {
      await checkHomeMapEvents(browser, fixture, origin, output);
      return;
    }
    const routes = options.cssCoverage ? [...fixture.routes, ...fixture.coverage_routes] : fixture.routes;
    for (const [name, route] of routes) {
      if (options.axeOnly && !ROUTES.has(name)) continue;
      for (const width of viewportWidths) {
        await capture(browser, fixture, origin, name, route, width, output, false, options);
      }
    }
    if (!options.axeOnly) {
      await capture(browser, fixture, origin, 'home-ru', '/ru/', 390, output, true, options);
      if (!options.cssCoverage) {
        await checkNewestFilters(browser, fixture, origin);
        await checkCatalogToolbarOnTablet(browser, fixture, origin);
        await checkCatalogToolbarTouchTargets(browser, fixture, origin);
        await checkAfishaHero(browser, fixture, origin);
        await checkAfishaTouchTargets(browser, fixture, origin);
        await checkFooterLegalTouch(browser, fixture, origin);
        await checkMobileHome(browser, fixture, origin);
        await checkSpecialistFilterInteractions(browser, fixture, origin);
      }
    }
    if (!options.cssCoverage) {
      const scanned = new Set(options.accessibility.map(({ name, width }) => `${name}-${width}`));
      const supplementalRoutes = new Map(fixture.coverage_routes);
      for (const name of ROUTES) {
        for (const width of viewportWidths) {
          if (scanned.has(`${name}-${width}`)) continue;
          const route = supplementalRoutes.get(name);
          assert(route, `Missing accessibility fixture for ${name}`);
          await capture(browser, fixture, origin, name, route, width, output, false, { ...options, axeOnly: true });
        }
      }
    }
  } finally {
    await browser.close();
    if (options.cssCoverage) {
      writeCoverage(output, options.cssCoverage);
    } else if (!['home-first-screen', 'home-map-events'].includes(mode)) {
      fs.writeFileSync(path.join(output, '..', 'accessibility.json'), JSON.stringify(options.accessibility, null, 2) + '\n');
    }
  }
  assert.deepEqual(options.coverageErrors, [], 'CSS coverage interactions');
  if (!options.cssCoverage) {
    const scanned = options.accessibility.map(({ name, width }) => `${name}-${width}`);
    const expected = [...ROUTES].flatMap(name => viewportWidths.map(width => `${name}-${width}`));
    assert.deepEqual(scanned.sort(), expected.sort(), 'Axe must scan every configured page at both viewport widths');
  }
  assert.deepEqual(gatedFindings(options.accessibility), [], 'serious/critical axe violations');
}

main().catch(error => { console.error(error); process.exitCode = 1; });
