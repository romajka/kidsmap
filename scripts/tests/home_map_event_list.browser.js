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
    // Reload can restore the old scroll position after DOMContentLoaded,
    // moving the map out of view before its intersection observer runs.
    await page.reload({ waitUntil: 'load' });
    const tabs = section.locator('.home-explorer-tabs');
    const mapTab = tabs.locator('[data-home-explorer-tab="map"]');
    const listTab = tabs.locator('[data-home-explorer-tab="list"]');
    if (width >= 768 && await tabs.isVisible()) {
      throw new Error(`Map and list are already side by side at ${width}px`);
    }
    await map.scrollIntoViewIfNeeded();
    await section.locator('#home-map[data-map-bootstrap-started="1"]').waitFor({ state: 'attached' });
    await section.locator('#home-map-heading').click();
    const engine = await page.waitForFunction(() => document.querySelector('#home-map')?.__kmEventLayer?.engine);
    const eventsMode = section.locator('.km-mode--events input');
    if (width < 768) {
      await mapTab.press('End');
      const controls = await section.evaluate(node => {
        const tab = node.querySelector('[data-home-explorer-tab="list"]');
        const style = getComputedStyle(tab);
        const size = control => {
          const { width, height } = control.getBoundingClientRect();
          return Math.min(width, height);
        };
        return {
          minimum: parseFloat(style.getPropertyValue('--km-touch-size')),
          tabs: [...node.querySelectorAll('[data-home-explorer-tab]')].map(size),
          modes: [...node.querySelectorAll('.km-mode input')].map(size),
          selected: tab.getAttribute('aria-selected') === 'true',
          focused: tab === document.activeElement && tab.matches(':focus-visible'),
          outline: style.outlineStyle === 'solid' ? parseFloat(style.outlineWidth) : 0,
        };
      });
      if (!controls.selected || !controls.focused || controls.outline < 2 || !Number.isFinite(controls.minimum)
        || [...controls.tabs, ...controls.modes].some(target => target < controls.minimum)) {
        throw new Error(`Map controls need the touch target and visible keyboard focus at ${width}px: ${JSON.stringify(controls)}`);
      }
      await listTab.press('Home');
      if (await mapTab.getAttribute('aria-selected') !== 'true') {
        throw new Error(`Home must select the map tab at ${width}px`);
      }
      await eventsMode.scrollIntoViewIfNeeded();
      const target = await eventsMode.boundingBox();
      await page.mouse.click(target.x + target.width / 2, target.y + 1);
      await listTab.click();
    } else {
      await section.locator('.km-mode--events').click();
    }
    if (!await eventsMode.isChecked()) {
      throw new Error(`Selecting the event mode must check its radio at ${width}px`);
    }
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
      const close = card.locator('[data-km-evcard-close]');
      const focusedInView = await close.evaluate(node => {
        const box = node.getBoundingClientRect();
        return node === document.activeElement && box.top >= 0 && box.bottom <= innerHeight;
      });
      if (await mapTab.getAttribute('aria-selected') !== 'true' || !focusedInView) {
        throw new Error(`Opening the event did not reveal and focus its card at ${width}px`);
      }
      const focus = await close.evaluate(node => {
        const style = getComputedStyle(node);
        return {
          className: node.className,
          visible: node.matches(':focus-visible'),
          outline: style.outlineStyle,
          width: style.outlineWidth,
        };
      });
      if (!focus.visible || focus.outline !== 'solid' || focus.width !== '3px') {
        throw new Error(`The map card close button needs a visible focus ring: ${JSON.stringify(focus)}`);
      }
      await close.press('Escape');
      await card.waitFor({ state: 'hidden' });
      if (await listTab.getAttribute('aria-selected') !== 'true' || !await rows.last().evaluate(node => node === document.activeElement)) {
        throw new Error(`Escape did not return to the selected event row at ${width}px`);
      }
      await rows.last().click();
      const edge = await close.evaluate(node => {
        const box = node.getBoundingClientRect();
        const size = parseFloat(getComputedStyle(node).getPropertyValue('--km-touch-size'));
        const x = box.right - box.width / 2;
        const y = box.top + box.height / 2 - size / 2 + 1;
        return { x, y, hit: node.contains(document.elementFromPoint(x, y)) };
      });
      if (!edge.hit) throw new Error('The map card close button needs a 44px touch target');
      await page.mouse.click(edge.x, edge.y);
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
