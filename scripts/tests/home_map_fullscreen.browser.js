// Playwright CLI run-code on the homepage with an initialized map.
async page => {
  const workspace = page.locator('.home-explorer-workspace');
  const expand = workspace.locator('.kmfx-expand');
  const close = workspace.locator('.kmfx-close');
  const map = page.locator('#home-map');
  const mobile = await page.evaluate(() => matchMedia('(max-width: 767px)').matches);
  const touch = await page.evaluate(() => matchMedia('(pointer: coarse)').matches);
  const press = button => touch ? button.tap() : button.click();
  await expand.waitFor();
  await expand.scrollIntoViewIfNeeded();
  const initialScroll = await page.evaluate(() => window.scrollY);
  await press(expand);

  const geometry = await workspace.evaluate(element => {
    const { left, top, width, height } = element.getBoundingClientRect();
    return { left, top, width, height, viewportWidth: innerWidth, viewportHeight: innerHeight };
  });
  if (Math.abs(geometry.left) > 1 || Math.abs(geometry.top) > 1 ||
      Math.abs(geometry.width - geometry.viewportWidth) > 1 || Math.abs(geometry.height - geometry.viewportHeight) > 1) {
    throw new Error(`Expanded map must fill the viewport: ${JSON.stringify(geometry)}`);
  }
  if (!(await close.evaluate(button => button === document.activeElement))) {
    throw new Error('The close button should receive focus when the map opens');
  }

  if (mobile) {
    const toolbar = await workspace.locator('.kmfx-bar').boundingBox();
    if ((await map.boundingBox()).y < toolbar.y + toolbar.height) {
      throw new Error('The mobile toolbar covers the map controls');
    }
    const listTab = workspace.locator('[data-kmfx-view="list"]');
    await press(listTab);
    await map.waitFor({ state: 'hidden' });
    await workspace.locator('.home-explorer-list-panel').waitFor({ state: 'visible' });
    await press(workspace.locator('[data-kmfx-view="map"]'));
    await map.waitFor({ state: 'visible' });
  }
  await page.keyboard.press('Escape');
  await close.waitFor({ state: 'hidden' });
  await page.waitForFunction(() => document.activeElement.matches('.kmfx-expand'));
  if (Math.abs((await page.evaluate(() => window.scrollY)) - initialScroll) > 1) {
    throw new Error('Closing the map should preserve the page scroll position');
  }

  const url = page.url();
  await press(expand);
  await page.goBack();
  await close.waitFor({ state: 'hidden' });
  await page.waitForFunction(() => document.activeElement.matches('.kmfx-expand'));
  if (page.url() !== url) throw new Error('Browser Back should close fullscreen and stay on the same page');

  await press(expand);
  await press(close);
  await close.waitFor({ state: 'hidden' });
  await page.waitForFunction(() => document.activeElement.matches('.kmfx-expand'));
  return `Fullscreen map fits ${geometry.viewportWidth}×${geometry.viewportHeight}`;
}
