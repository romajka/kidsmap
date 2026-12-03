(() => {
  const section = document.querySelector('[data-nearby]');
  if (!section) return;

  function observeCarousel() {
    const loadStyle = window.KidsMapLoadDeferredStyle;
    if (!loadStyle) return;
    const anchors = [...document.querySelectorAll('template[data-place-nearby-styles]')];
    let pending = false;
    let observer;

    async function loadCarousel() {
      if (pending) return;
      pending = true;
      const results = await Promise.all(anchors.map(loadStyle));
      if (!results.every(Boolean)) {
        pending = false;
        return;
      }

      const script = document.createElement('script');
      script.src = section.dataset.nearbyScript;
      script.onload = () => {
        observer?.disconnect();
        section.removeEventListener('focusin', loadCarousel);
        section.removeEventListener('pointerdown', loadCarousel);
      };
      script.onerror = () => {
        script.remove();
        pending = false;
      };
      document.head.append(script);
    }

    section.addEventListener('focusin', loadCarousel);
    section.addEventListener('pointerdown', loadCarousel, {passive: true});
    if ('IntersectionObserver' in window) {
      observer = new IntersectionObserver(entries => {
        if (entries.some(entry => entry.isIntersecting)) loadCarousel();
      }, {rootMargin: '480px 0px'});
      observer.observe(section);
    }
    if (!observer || ['#nearby', '#detail-nearby-rail'].includes(window.location.hash)) loadCarousel();
  }

  if (document.readyState === 'complete') observeCarousel();
  else document.addEventListener('DOMContentLoaded', observeCarousel, {once: true});
})();
