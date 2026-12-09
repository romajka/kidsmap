// Run on a populated local homepage with at least two hero photos and a map.
module.exports = async (page, url, width) => {
  await page.setViewportSize({ width, height: 400 });
  await page.emulateMedia({ reducedMotion: 'no-preference' });

  let releaseHero;
  const heroGate = new Promise(resolve => { releaseHero = resolve; });
  const heroBundle = /\/home_hero_bundle(?:\.[a-f0-9]+)?\.js(?:\?|$)/;
  await page.route(heroBundle, async route => {
    await heroGate;
    await route.continue();
  });

  const providerRoute = /maps\.googleapis\.com\/maps\/api\/js|unpkg\.com\/leaflet@[^/]+\/dist\/leaflet\.css/;
  const clusterStyles = /unpkg\.com\/leaflet\.markercluster@[^/]+\/dist\/MarkerCluster(?:\.Default)?\.css/;
  const overlayStyles = /\/home_map_overlays(?:\.[a-f0-9]+)?\.css(?:\?|$)/;
  const providerStyles = /\/public_interactive_maps(?:\.[a-f0-9]+)?\.css(?:\?|$)/;
  const loaderStyles = /\/home_map_loader(?:\.[a-f0-9]+)?\.css(?:\?|$)/;
  const viewerStyles = /\/photo_viewer(?:\.[a-f0-9]+)?\.css(?:\?|$)/;
  const viewerScript = /\/photo_stack_viewer(?:\.[a-f0-9]+)?\.js(?:\?|$)/;
  let overlayRequests = 0;
  let providerStyleRequests = 0;
  let loaderStyleRequests = 0;
  let providerRequests = 0;
  let viewerStyleRequests = 0;
  let viewerScriptRequests = 0;
  function countMapRequests(request) {
    if (providerRoute.test(request.url())) providerRequests++;
    if (overlayStyles.test(request.url())) overlayRequests++;
    if (providerStyles.test(request.url())) providerStyleRequests++;
    if (loaderStyles.test(request.url())) loaderStyleRequests++;
    if (viewerStyles.test(request.url())) viewerStyleRequests++;
    if (viewerScript.test(request.url())) viewerScriptRequests++;
  }
  page.on('request', countMapRequests);
  let releaseProvider;
  const providerGate = new Promise(resolve => { releaseProvider = resolve; });
  async function holdProvider(route) {
    await providerGate;
    await route.fulfill({
      contentType: route.request().resourceType() === 'script' ? 'application/javascript' : 'text/css',
      body: '',
    });
  }
  await page.route(providerRoute, holdProvider);
  await page.route(clusterStyles, holdProvider);
  let releaseViewer;
  const viewerGate = new Promise(resolve => { releaseViewer = resolve; });
  await page.route(viewerStyles, async route => {
    await viewerGate;
    await route.continue();
  });

  try {
    await Promise.all([page.waitForRequest(heroBundle), page.goto(url, { waitUntil: 'commit' })]);
    const stack = page.locator('.home-hero-stack .km-pstack');
    const cards = stack.locator('[data-km-pstack-card]');
    const photo = cards.first().locator('img');
    await photo.waitFor({ state: 'visible' });
    if (await cards.count() < 2) throw new Error('The fixture needs at least two hero photos');
    await photo.evaluate(img => img.decode());
    const firstPaint = await photo.evaluate(img => {
      const hints = document.head.querySelectorAll('link[rel=preload][as=image]');
      const preload = [...hints].find(link => matchMedia(link.media || 'all').matches && (img.srcset
        ? link.imageSrcset === img.srcset && link.imageSizes === img.sizes
        : link.href === img.currentSrc));
      for (let node = img; node; node = node.parentElement) {
        const style = getComputedStyle(node);
        if (style.visibility !== 'visible' || style.opacity !== '1') return false;
      }
      return img.getBoundingClientRect().width > 0 && img.fetchPriority === 'high'
        && preload?.fetchPriority === 'high';
    });
    if (!firstPaint) throw new Error('The first hero photo must be visible and preloaded before JavaScript');
    const sourceWidths = await photo.evaluate(img => {
      if (!matchMedia('(max-width: 767px)').matches || !img.srcset) return null;
      const choices = img.srcset.split(',').map(source => {
        const [url, width] = source.trim().split(/\s+/);
        return { url: new URL(url, location.href).href, width: Number.parseInt(width, 10) };
      }).sort((left, right) => left.width - right.width);
      const slotWidth = img.getBoundingClientRect().width * devicePixelRatio;
      return {
        requested: choices.find(choice => choice.url === img.currentSrc)?.width,
        expected: (choices.find(choice => choice.width >= slotWidth) || choices.at(-1)).width,
      };
    });
    if (sourceWidths && sourceWidths.requested !== sourceWidths.expected) {
      throw new Error(`Hero downloaded ${sourceWidths.requested}px for a ${sourceWidths.expected}px responsive variant`);
    }


    releaseHero();
    await page.waitForLoadState('load');
    await stack.locator('[data-km-pstack-card][data-index="0"].is-top').waitFor();
    if (!await photo.isVisible()) throw new Error('Mounting the stack hid the first photo');

    const map = page.locator('#home-map');
    if (await map.evaluate(node => node.getBoundingClientRect().top < innerHeight + 280)) {
      throw new Error('The fixture needs the map below the initial viewport');
    }
    await page.waitForTimeout(1200);
    if (overlayRequests || providerStyleRequests || loaderStyleRequests) {
      throw new Error('Live map styles requested on the first screen');
    }
    if (providerRequests) throw new Error('Map provider requested while the map was below the viewport');
    if (viewerStyleRequests || viewerScriptRequests) throw new Error('Fullscreen photo assets requested before opening a photo');

    await stack.locator('[data-km-pstack-next]').press('Enter');
    await stack.locator('[data-km-pstack-card][data-index="1"].is-top').waitFor();
    if ((await stack.locator('[data-km-pstack-current]').textContent()).trim() !== '2') {
      throw new Error('The next-photo control did not update the counter');
    }

    const viewer = page.locator('.km-pview[open]');
    await Promise.all([page.waitForRequest(viewerStyles), page.waitForRequest(viewerScript), stack.press('Enter')]);
    if (await viewer.count()) throw new Error('The viewer opened before its stylesheet loaded');
    await page.keyboard.press('Escape');
    releaseViewer();
    await page.waitForFunction(() => Array.from(document.styleSheets).some(sheet => sheet.href?.includes('/photo_viewer')));
    await page.locator('.home-hero-stack .km-pstack:not([aria-busy])').waitFor();
    if (await viewer.count()) throw new Error('Escape must cancel a pending photo viewer');
    await stack.press('Enter');
    await viewer.waitFor({ state: 'visible' });
    if (await viewer.evaluate(node => getComputedStyle(node).position) !== 'fixed') {
      throw new Error('The photo viewer must open with its fullscreen styles applied');
    }
    await page.keyboard.press('Escape');
    await viewer.waitFor({ state: 'hidden' });
    await page.waitForFunction(() => document.activeElement?.matches('.home-hero-stack .km-pstack'));
    if (viewerStyleRequests !== 1 || viewerScriptRequests !== 1) {
      throw new Error('Expected one request for each fullscreen photo asset');
    }

    await Promise.all([
      page.waitForRequest(providerRoute),
      page.waitForRequest(overlayStyles),
      page.waitForRequest(providerStyles),
      page.waitForRequest(loaderStyles),
      map.scrollIntoViewIfNeeded(),
    ]);
    await page.locator('#home-map[data-map-bootstrap-started="1"]').waitFor({ state: 'attached' });
    await page.locator('[data-home-map-explorer][data-kmfx-ready="1"]').waitFor({ state: 'attached' });
    const loader = page.locator('.kmfx-loader');
    await loader.waitFor({ state: 'visible' });
    if (await loader.evaluate(node => getComputedStyle(node).position) !== 'absolute') {
      throw new Error('Map animation is visible before its layout applies');
    }
    const preview = page.locator('.home-map-preview img');
    const completeOverview = await preview.evaluate(async img => {
      await img.decode();
      const image = img.getBoundingClientRect();
      const surface = img.parentElement.getBoundingClientRect();
      return img.naturalWidth === 720 && img.naturalHeight === 540
        && img.loading === 'lazy' && img.fetchPriority === 'high'
        && getComputedStyle(img).objectFit === 'contain'
        && Math.abs(image.width - surface.width) < 1
        && Math.abs(image.height - surface.height) < 1;
    });
    if (!completeOverview) throw new Error('The offline map must fit the entire country inside the reserved surface');
    if (overlayRequests !== 1 || providerStyleRequests !== 1 || loaderStyleRequests !== 1) {
      throw new Error('Expected one request per live map stylesheet near the map');
    }
    if (providerRequests !== 1) throw new Error('Expected one provider request near the map');
  } finally {
    releaseHero();
    releaseProvider();
    releaseViewer();
    page.off('request', countMapRequests);
    await page.unroute(heroBundle);
    await page.unroute(providerRoute);
    await page.unroute(clusterStyles);
    await page.unroute(viewerStyles);
  }
}

module.exports.checkTabletLayout = async (page, url, width) => {
  await page.setViewportSize({ width, height: 620 });
  await page.goto(url, { waitUntil: 'load' });
  const poster = page.locator('#home-afisha .km-ev-card__placeholder').first();
  const track = page.locator('#home-afisha [data-km-rail]');
  const photo = page.locator('.home-hero-stack [data-km-pstack-card] img').first();
  if (await poster.count() === 0) throw new Error('The tablet fixture needs an event without a poster');

  const readWidth = () => page.evaluate(() => document.documentElement.scrollWidth);
  const beforeScroll = await readWidth();
  if (beforeScroll !== width) {
    throw new Error(`Homepage widened to ${beforeScroll}px before scrolling at ${width}px`);
  }
  if (!await photo.isVisible()) throw new Error(`The homepage gallery is hidden at ${width}px`);
  if (await track.evaluate(node => getComputedStyle(node).overflowX !== 'visible')) {
    throw new Error('The initial tablet check must run before the event rail stylesheet loads');
  }

  await track.scrollIntoViewIfNeeded();
  await page.waitForFunction(() => {
    const track = document.querySelector('#home-afisha [data-km-rail]');
    return getComputedStyle(track).scrollSnapType === 'x mandatory';
  });
  if (await readWidth() !== width) throw new Error(`The loaded event rail overflowed at ${width}px`);
};
