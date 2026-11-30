// Run with Playwright CLI run-code on a local homepage with upcoming events
// for link, phone and WhatsApp registration.
async page => {
  const origin = await page.evaluate(() => location.origin);
  const failures = [];
  const widths = [320, 390, 768, 1024, 1280, 1440];

  await page.emulateMedia({ reducedMotion: 'reduce' });
  for (const [language, path] of [['az', '/'], ['ru', '/ru/'], ['en', '/en/']]) {
    await page.goto(origin + path, { waitUntil: 'domcontentloaded' });
    const rail = page.locator('#home-afisha');
    await rail.waitFor();
    await page.evaluate(() => document.fonts.ready);
    const kinds = await rail.locator('[data-event-registration-kind]').evaluateAll(
      links => links.map(link => link.dataset.eventRegistrationKind),
    );
    for (const kind of ['link', 'phone', 'whatsapp']) {
      if (!kinds.includes(kind)) throw new Error('Missing event fixture for ' + kind);
    }

    for (const zoom of [100, 200]) {
      const textSize = zoom === 200 ? await page.addStyleTag({ content: 'html { font-size: 200%; }' }) : null;
      for (const width of widths) {
        await page.setViewportSize({ width, height: 900 });
        await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
        const issues = await rail.locator('.km-ev-card__actions').evaluateAll((rows, zoom) => {
          const issues = [];
          for (const row of rows) {
            const actions = [...row.querySelectorAll('.km-ev-btn')];
            const rowBox = row.getBoundingClientRect();
            const [primary, secondary] = actions.map(action => action.getBoundingClientRect());
            const stacked = secondary.top > primary.top + 1;
            if ((zoom === 100 && stacked) || (!stacked && Math.abs(primary.width - secondary.width) > 1)) {
              issues.push('uneven action columns (' + Math.round(rowBox.width) + 'px)');
            }

            for (const action of actions) {
              const range = document.createRange();
              const walker = document.createTreeWalker(action, NodeFilter.SHOW_TEXT);
              const content = [];
              while (walker.nextNode()) {
                const text = walker.currentNode;
                if (!text.textContent.trim() || text.parentElement.closest('[aria-hidden="true"]')) continue;
                range.selectNodeContents(text);
                content.push(...range.getClientRects());
              }
              const box = action.getBoundingClientRect();
              const label = content.length ? action.innerText.trim().replace(/\s+/g, ' ') : action.href;
              const icon = action.querySelector('.material-symbols-rounded');
              if (icon) content.push(icon.getBoundingClientRect());
              const left = Math.min(...content.map(rect => rect.left));
              const right = Math.max(...content.map(rect => rect.right));
              const top = Math.min(...content.map(rect => rect.top));
              const bottom = Math.max(...content.map(rect => rect.bottom));
              if (zoom === 100 && box.height > 45) issues.push('extra height in ' + label);
              if (box.left < rowBox.left - 1 || box.right > rowBox.right + 1 ||
                  left < box.left - 1 || right > box.right + 1 || top < box.top - 1 || bottom > box.bottom + 1) {
                issues.push('content exceeds bounds in ' + label);
              }
              if (Math.abs((left + right) - (box.left + box.right)) > 3) {
                issues.push('content is off center in ' + label);
              }
            }
          }
          return [...new Set(issues)];
        }, zoom);
        if (issues.length) failures.push(language + ' ' + width + 'px ' + zoom + '%: ' + issues.join(', '));
      }
      if (textSize) await textSize.evaluate(element => element.remove());
    }
  }
  if (failures.length) throw new Error(failures.join('\n'));
  return '36 responsive checks passed';
}
