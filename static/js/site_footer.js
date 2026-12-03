(() => {
  const footer = document.querySelector('.site-footer');
  if (!footer) return;

  const mobile = window.matchMedia('(max-width: 820px)');
  function setExpanded(trigger, content, expanded) {
    trigger.setAttribute('aria-expanded', String(expanded));
    content.hidden = !expanded;
    content.style.maxHeight = mobile.matches && expanded ? `${content.scrollHeight}px` : '';
  }

  const accordions = Array.from(footer.querySelectorAll('[data-footer-accordion]'), (section, index) => {
    const trigger = section.querySelector('.footer-accordion-trigger');
    const content = section.querySelector('.footer-accordion-content');
    content.id = 'footer-section-' + index;
    trigger.setAttribute('aria-controls', content.id);
    trigger.addEventListener('click', () => {
      if (!mobile.matches) return;
      setExpanded(trigger, content, trigger.getAttribute('aria-expanded') !== 'true');
    });
    return { trigger, content };
  });

  function syncAccordion() {
    for (const { trigger, content } of accordions) {
      trigger.disabled = !mobile.matches;
      setExpanded(trigger, content, !mobile.matches || content.contains(document.activeElement));
    }
  }

  footer.dataset.footerReady = '';
  syncAccordion();
  mobile.addEventListener('change', syncAccordion);

  const shelf = footer.querySelector('.footer-guides-shelf');
  if (!shelf) return;
  const rail = shelf.querySelector('[data-guides-rail]');
  const previous = shelf.querySelector('[data-guides-prev]');
  const next = shelf.querySelector('[data-guides-next]');
  const step = () => Math.max(260, rail.clientWidth * 0.72);

  function syncNavigation() {
    const limit = Math.max(0, rail.scrollWidth - rail.clientWidth - 2);
    previous.disabled = rail.scrollLeft <= 2;
    next.disabled = rail.scrollLeft >= limit;
    shelf.classList.toggle('is-scrollable', rail.scrollWidth > rail.clientWidth + 4);
  }

  previous.addEventListener('click', () => rail.scrollBy({ left: -step(), behavior: 'smooth' }));
  next.addEventListener('click', () => rail.scrollBy({ left: step(), behavior: 'smooth' }));
  rail.addEventListener('scroll', syncNavigation, { passive: true });
  window.addEventListener('resize', syncNavigation);
  syncNavigation();
})();
