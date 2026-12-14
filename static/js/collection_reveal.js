// Reveal each card only when a reader reaches it. The HTML is visible without JS.
(() => {
  const root = document.querySelector('[data-guide-shelf], [data-collection], .parent-guide');
  if (!root) return;

  const index = root.querySelector('[data-reading-index]');
  if (index) {
    const wide = window.matchMedia('(min-width: 921px)');
    const links = [...index.querySelectorAll('nav a')];
    const headings = links.map(link => document.getElementById(link.hash.slice(1)));
    let current;
    let scheduled = false;
    function markChapter() {
      scheduled = false;
      if (!index.open || !wide.matches) return;
      let active = 0;
      for (let i = 1; i < headings.length; i++) {
        if (headings[i].getBoundingClientRect().top > 146) break;
        active = i;
      }
      if (links[active] === current) return;
      current?.removeAttribute('aria-current');
      current = links[active];
      current.setAttribute('aria-current', 'location');
    }
    function followScroll() {
      if (scheduled || !index.open || !wide.matches) return;
      scheduled = true;
      requestAnimationFrame(markChapter);
    }
    function fitIndex() {
      index.open = wide.matches;
      if (!wide.matches) {
        current?.removeAttribute('aria-current');
        current = null;
      }
      followScroll();
    }
    wide.addEventListener('change', fitIndex);
    index.addEventListener('toggle', followScroll);
    window.addEventListener('scroll', followScroll, { passive: true });
    window.addEventListener('resize', followScroll);
    fitIndex();
  }

  if (!window.IntersectionObserver || !Element.prototype.animate) return;

  const reduce = window.matchMedia('(prefers-reduced-motion: reduce)');
  const running = new Set();
  const observer = new IntersectionObserver(entries => {
    let delay = 0;
    for (const {target, isIntersecting} of entries) {
      if (!isIntersecting) continue;
      observer.unobserve(target);
      if (reduce.matches || target.matches(':focus-within, :target') ||
          target.querySelector(':target') || target.getAnimations().length) continue;
      const effect = target.animate(
        [{ opacity: .65, transform: 'translateY(8px)' }, { opacity: 1, transform: 'none' }],
        { duration: 260, delay, easing: 'cubic-bezier(.22,1,.36,1)', fill: 'backwards' }
      );
      running.add(effect);
      effect.onfinish = effect.oncancel = () => running.delete(effect);
      delay = Math.min(delay + 34, 136);
    }
  });
  const targets = root.querySelectorAll([
    '.cs-card', '.cs-links a', '.km-story__chapter', '.km-story__credit', '.km-story__more li',
    '.pg-topic', '.pg-place', '.pg-empty', '.pg-advice', '.pg-faq details', '.pgh-mini',
    '.pg-district', '.pg-situation', '.pg-source'
  ].join(','));
  for (const target of targets) observer.observe(target);
  reduce.addEventListener?.('change', () => {
    if (reduce.matches) running.forEach(effect => effect.cancel());
  });
})();
