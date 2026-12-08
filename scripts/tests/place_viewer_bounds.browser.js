// Playwright CLI run-code on the homepage or a place detail with photos.
async page => {
  await page.setViewportSize({ width: 1440, height: 600 });
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.reload({ waitUntil: 'domcontentloaded' });

  const stack = page.locator('[data-km-pstack].is-ready').first();
  await stack.focus();
  await page.keyboard.press('Enter');
  const viewer = page.locator('.km-pview[open]');
  const image = viewer.locator('.km-pview__img');
  await image.evaluate(img => img.decode());
  const focus = await viewer.evaluate(dialog => {
    const close = dialog.querySelector('.km-pview__close');
    const style = getComputedStyle(close);
    return {
      focused: close === document.activeElement,
      outline: [style.outlineStyle, style.outlineWidth, style.outlineColor].join(' '),
      animation: getComputedStyle(dialog).animationName,
    };
  });
  if (!focus.focused || focus.outline !== 'solid 3px rgb(255, 255, 255)' || focus.animation !== 'none') {
    throw new Error(`The photo viewer needs a visible close-button focus ring and reduced motion: ${JSON.stringify(focus)}`);
  }

  for (const [width, height] of [[1440, 600], [390, 760], [844, 390]]) {
    await page.setViewportSize({ width, height });
    await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
    const errors = await viewer.evaluate(dialog => {
      const errors = [];
      const image = dialog.querySelector('img');
      const photo = image.getBoundingClientRect();
      for (const element of dialog.querySelectorAll('button, .km-pview__count')) {
        const rect = element.getBoundingClientRect();
        if (rect.width <= 0 || rect.height <= 0 || rect.top < 0 || rect.left < 0 ||
            rect.bottom > innerHeight || rect.right > innerWidth) {
          errors.push(`${element.className} extends beyond the screen`);
        }
        if (rect.right > photo.left && rect.left < photo.right && rect.bottom > photo.top && rect.top < photo.bottom) {
          errors.push(`${element.className} overlaps the photo`);
        }
      }
      if (photo.width <= 0 || photo.height <= 0 || photo.top < 0 || photo.left < 0 ||
          photo.bottom > innerHeight || photo.right > innerWidth) {
        errors.push('Photo extends beyond the screen');
      }
      const aspect = image.naturalWidth / image.naturalHeight;
      if (Math.abs(photo.width - photo.height * aspect) > 1) errors.push('Photo aspect ratio changed');
      if (dialog.scrollWidth > dialog.clientWidth || dialog.scrollHeight > dialog.clientHeight) {
        errors.push('Viewer has internal overflow');
      }
      return errors;
    });
    if (errors.length) throw new Error(`${width}×${height}: ${errors.join(', ')}`);
  }

  await page.keyboard.press('Escape');
  await viewer.waitFor({ state: 'hidden' });
  if (!(await stack.evaluate(element => element === document.activeElement))) {
    throw new Error('Closing the viewer should return focus to the photo stack');
  }
  return 'Photo viewer fits desktop, mobile portrait and mobile landscape';
}
