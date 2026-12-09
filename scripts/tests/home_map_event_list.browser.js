// Run with Playwright CLI run-code on a homepage with at least 12 upcoming map events.
async (page, widths = [1440, 1024, 768, 767, 390]) => {
  const section = page.locator('#home-map-section');
  const map = section.locator('#home-map');
  const list = section.locator('.km-evlist');
  const rows = list.locator('[data-km-evlist]');
  const places = section.locator('[data-home-map-list]');
  const results = [];

  await page.emulateMedia({ reducedMotion: 'reduce' });
  for (const width of widths) {
    await page.setViewportSize({ width, height: 900 });
    await page.reload({ waitUntil: 'domcontentloaded' });
    await map.scrollIntoViewIfNeeded();
    await section.locator('#home-map[data-map-bootstrap-started="1"]').waitFor({ state: 'attached' });
    await section.locator('#home-map-heading').click();
    const engine = await page.waitForFunction(() => document.querySelector('#home-map')?.__kmEventLayer?.engine);
    await section.locator('.km-mode--events').click();
    if (width < 768) await section.locator('[data-home-explorer-tab="list"]').click();
    await rows.first().waitFor();
    const rowCount = await rows.count();
    if (rowCount < 12) throw new Error('The homepage fixture needs at least 12 upcoming map events');

    const bounds = await list.evaluate(element => ({
      listBottom: element.getBoundingClientRect().bottom,
      panelBottom: element.parentElement.getBoundingClientRect().bottom,
      height: element.clientHeight,
      contentHeight: element.scrollHeight,
    }));
    if (bounds.listBottom > bounds.panelBottom + 1 || bounds.contentHeight <= bounds.height) {
      throw new Error(`Events must scroll inside the map list at ${width}px: ${JSON.stringify(bounds)}`);
    }

    await rows.first().hover();
    const pagePosition = await page.evaluate(() => window.scrollY);
    await page.mouse.wheel(0, 240);
    await page.waitForFunction(() => document.querySelector('.km-evlist').scrollTop > 0);
    if (await page.evaluate(() => window.scrollY) !== pagePosition) {
      throw new Error(`Wheel scrolling over the event list moved the page at ${width}px`);
    }
    await rows.last().focus();
    const lastRowVisible = await rows.last().evaluate(row => {
      const item = row.getBoundingClientRect();
      const scrollport = row.closest('.km-evlist').getBoundingClientRect();
      return item.top >= scrollport.top - 1 && item.bottom <= scrollport.bottom + 1;
    });
    if (!lastRowVisible) throw new Error(`Keyboard focus could not reach the last event at ${width}px`);

    const chosenName = await rows.last().locator('.km-venue__name').textContent();
    const card = section.locator('.km-evcard.is-open');
    await rows.last().press('Enter');
    await card.waitFor();
    if (await card.locator('.km-evcard__title').textContent() !== chosenName) {
      throw new Error(`Opening the event list row selected a different event at ${width}px`);
    }
    if (width < 768) {
      const mapTab = section.locator('[data-home-explorer-tab="map"]');
      const listTab = section.locator('[data-home-explorer-tab="list"]');
      const close = card.locator('[data-km-evcard-close]');
      const focusedInView = await close.evaluate(node => {
        const box = node.getBoundingClientRect();
        return node === document.activeElement && box.top >= 0 && box.bottom <= innerHeight;
      });
      if (await mapTab.getAttribute('aria-selected') !== 'true' || !focusedInView) {
        throw new Error(`Opening the event did not reveal and focus its card at ${width}px`);
      }
      await close.press('Escape');
      await card.waitFor({ state: 'hidden' });
      if (await listTab.getAttribute('aria-selected') !== 'true' || !await rows.last().evaluate(node => node === document.activeElement)) {
        throw new Error(`Escape did not return to the selected event row at ${width}px`);
      }
      await rows.last().click();
      await close.click();
      await card.waitFor({ state: 'hidden' });
      if (await listTab.getAttribute('aria-selected') !== 'true' || !await rows.last().evaluate(node => node === document.activeElement)) {
        throw new Error(`Closing the card did not return to the selected event row at ${width}px`);
      }
    } else {
      await card.locator('[data-km-evcard-close]').click();
    }

    await section.locator('.km-mode--places').click();
    await list.waitFor({ state: 'hidden' });
    await places.locator('button').first().waitFor();
    await section.locator('.km-mode--all').click();
    await places.locator('button').first().waitFor();
    results.push({ width, engine: await engine.jsonValue(), rowCount, listHeight: bounds.height });
  }
  return results;
}
