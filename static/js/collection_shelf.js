(() => {
  const root = document.querySelector('[data-guide-shelf]');
  if (!root) return;
  const cards = [...root.querySelectorAll('[data-category]')];
  const topics = [...root.querySelectorAll('[data-topic]')];
  const modes = [...root.querySelectorAll('[data-display]')];
  const key = 'kidsmap.collections.view';
  const status = root.querySelector('[data-status]');
  const reduce = window.matchMedia('(prefers-reduced-motion: reduce)');

  const strip = root.querySelector('[data-topics]');
  const bar = strip.parentElement;
  const expand = root.querySelector('[data-expand-topics]');
  function setExpanded(open) {
    bar.classList.toggle('is-open', open);
    expand.setAttribute('aria-expanded', String(open));
  }
  function adjustTopics() {
    if (bar.classList.contains('is-open')) return;
    expand.hidden = true;
    bar.classList.remove('has-more');
    if (strip.scrollWidth > strip.clientWidth) {
      bar.classList.add('has-more');
      expand.hidden = false;
    }
  }

  function display(mode) {
    root.dataset.view = mode === 'list' ? 'list' : 'grid';
    modes.forEach(btn => btn.setAttribute('aria-pressed', String(root.dataset.view === btn.dataset.display)));
  }
  function filter(topic, animate) {
    const selected = topics.find(btn => btn.dataset.topic === topic) || topics[0];
    topics.forEach(btn => btn.setAttribute('aria-pressed', String(btn === selected)));
    setExpanded(false);
    if (strip.scrollWidth > strip.clientWidth) {
      const item = selected.getBoundingClientRect();
      const area = strip.getBoundingClientRect();
      if (item.left < area.left + 5 || item.right > area.right - 22) {
        strip.scrollBy({left: item.left + item.width / 2 - area.left - area.width / 2,
          behavior: animate && !reduce.matches ? 'smooth' : 'instant'});
      }
    }
    let visible = 0;
    for (const item of cards) {
      item.hidden = selected !== topics[0] && selected.dataset.topic !== item.dataset.category;
      if (item.hidden) continue;
      if (animate && !reduce.matches && item.animate) {
        item.getAnimations().forEach(effect => effect.cancel());
        item.animate([{ opacity: .4, transform: 'translateY(9px)' }, { opacity: 1, transform: 'none' }],
          { duration: 260, delay: Math.min(visible, 5) * 32, easing: 'ease-out', fill: 'backwards' });
      }
      visible++;
    }
    root.toggleAttribute('data-single', visible === 1);
    const label = selected.lastChild.textContent.trim();
    status.textContent = label + ' · ' + selected.dataset.total;
  }
  try { display(localStorage.getItem(key)); } catch { display('grid'); }
  for (const btn of modes) btn.addEventListener('click', () => {
    display(btn.dataset.display);
    try { localStorage.setItem(key, root.dataset.view); } catch { /* Private session */ }
    filter(topics.find(item => item.getAttribute('aria-pressed') === 'true').dataset.topic, true);
  });
  const fromHash = () => filter(location.hash.replace(/^#rubric-/, ''), false);
  for (const btn of topics) btn.addEventListener('click', () => {
    const topic = btn.dataset.topic;
    const hash = topic === 'all' ? '' : '#rubric-' + topic;
    if (location.hash !== hash) history.pushState(null, '', location.pathname + location.search + hash);
    filter(topic, true);
  });
  window.addEventListener('hashchange', fromHash);
  expand.addEventListener('click', () => {
    if (bar.classList.contains('is-open')) fromHash();
    else setExpanded(true);
  });
  bar.hidden = false;
  adjustTopics();
  window.addEventListener('resize', adjustTopics);
  document.fonts?.ready.then(adjustTopics);
  root.querySelector('[data-views]').hidden = false;
  fromHash();
})();
