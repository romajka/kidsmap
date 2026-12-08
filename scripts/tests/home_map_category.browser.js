// Run on a seeded homepage in Chromium with native scrollbars enabled.
async page => {
  const picker = page.locator('[data-home-map-categories]');
  const trigger = picker.locator('summary');
  const menu = picker.locator('.home-map-category-menu');
  const search = page.locator('[data-home-map-query]');
  const isOpen = () => picker.evaluate(element => element.open);
  await trigger.click();

  // Keep this scrollable even when the local fixture contains few categories.
  await menu.evaluate(element => {
    element.style.maxHeight = '175px';
    element.style.scrollbarWidth = 'auto';
  });
  const bounds = await menu.boundingBox();
  const scrollbar = await menu.evaluate(element => element.offsetWidth - element.clientWidth - 2);
  if (scrollbar <= 0) throw new Error('The test requires a visible native scrollbar');
  const scrollbarX = bounds.x + bounds.width - 1 - scrollbar / 2;

  await page.mouse.move(scrollbarX, bounds.y + 24);
  await page.mouse.down();
  await page.mouse.move(scrollbarX, bounds.y + 99, {steps: 5});
  await page.mouse.up();
  if (!(await isOpen())) throw new Error('Using the category scrollbar closed the menu');
  if (!(await menu.evaluate(element => element.scrollTop > 0))) throw new Error('The scrollbar did not scroll the list');

  await page.mouse.move(bounds.x + bounds.width / 2, bounds.y + 85);
  await page.mouse.down();
  await page.mouse.move(bounds.x + bounds.width + 18, bounds.y + 85, {steps: 5});
  await page.mouse.up();
  if (!(await isOpen())) throw new Error('A drag starting inside the category menu closed it');

  await page.keyboard.press('Escape');
  if (await isOpen()) throw new Error('Escape must close the category menu');
  if (!(await trigger.evaluate(element => element === document.activeElement))) {
    throw new Error('Escape must return focus to the category trigger');
  }

  await trigger.press('Enter');
  await search.click();
  if (await isOpen()) throw new Error('Clicking outside must close the category menu');

  await trigger.click();
  const option = menu.locator('button[data-home-map-category]:not([data-home-map-category=""])').first();
  const value = await option.getAttribute('data-home-map-category');
  await option.click();
  if (await isOpen()) throw new Error('Choosing a category must close the menu');
  if (await page.locator('select[name="category"]').inputValue() !== value) {
    throw new Error('Choosing a category must update the map filter');
  }
  return 'Category scrolling, dismissal and selection passed';
};
