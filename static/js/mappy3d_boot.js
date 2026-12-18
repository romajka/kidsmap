/* Mappy 3D: greet on sight in the hero, wait for idle in secondary scenes.
   A still of the current bear ([data-mappy-fallback]) stays until the bear is ready, and stays for good
   without WebGL, on data-saver connections, or in boxes too small for 3D (data-min-size, default 90px). */
(() => {
  'use strict';
  const me = document.currentScript;
  const MODULE = me && me.dataset.module, MODEL = me && me.dataset.model;
  if (!MODULE || !MODEL || !('IntersectionObserver' in window)) return;
  const net = navigator.connection;
  if (net && (net.saveData || /(^|-)2g$/.test(net.effectiveType || ''))) return;
  function hasWebGL2() {
    try {
      const context = document.createElement('canvas').getContext('webgl2');
      context?.getExtension('WEBGL_lose_context')?.loseContext();
      return !!context;
    } catch (_) {
      return false;
    }
  }
  const idle = (fn) => ('requestIdleCallback' in window ? requestIdleCallback(fn, { timeout: 2000 }) : setTimeout(fn, 600));
  const bleedOf = (v) => { const n = (v || '').trim().split(/\s+/).map(Number); return n.length === 4 && n.every(Number.isFinite) ? { top: n[0], right: n[1], bottom: n[2], left: n[3] } : undefined; };
  let lib = null;
  let webGL2;

  function mount(el) {
    if (el.dataset.mappy3dState) return;
    const box = el.getBoundingClientRect();
    if (box.width < (Number(el.dataset.minSize) || 90)) return;          // too small: keep the picture
    if (!(webGL2 ??= hasWebGL2())) return;
    el.dataset.mappy3dState = 'loading';
    (lib ||= import(MODULE)).then(({ mountMappy }) => {
      const helper = el.closest('[data-mappy-helper]');
      const context = el.closest('[data-mappy-context]');
      const awakeLabel = el.dataset.label || el.getAttribute('aria-label') || 'Mappy';
      const dialogue = JSON.parse(el.dataset.mappyDialogue || '{}');
      const mappy = mountMappy(el, {
        src: MODEL, dialogue, mood: el.dataset.mappy3d || 'idle', bleed: bleedOf(el.dataset.bleed),
        label: awakeLabel, sleepAfter: context ? Infinity : (Number(el.dataset.sleep) || 45), bubble: !helper && !context,
      });
      el.mappy = mappy;
      mappy.on('ready', () => { el.dataset.mappy3dState = 'ready'; });
      mappy.on('error', () => { el.dataset.mappy3dState = 'error'; });
      if (helper) {
        // on the home page he speaks through the existing tip bubble
        const text = helper.querySelector('[data-mappy-text]'), content = helper.querySelector('[data-mappy-content]');
        const bubble = helper.querySelector('.mappy-bubble');
        const live = helper.querySelector('[data-mappy-live]');
        const tipLabel = bubble?.getAttribute('aria-label');
        const { mappySleepText, mappyWakeLabel, mappyWakeText } = helper.dataset;
        mappy.on('sleep', () => {
          helper.dataset.mappyState = 'sleeping';
          helper.dispatchEvent(new Event('mappy:sleep'));
          if (text) text.textContent = mappySleepText;
          if (live) live.textContent = '';
          el.setAttribute('aria-label', mappyWakeLabel);
          bubble?.setAttribute('aria-label', mappyWakeLabel);
        });
        mappy.on('wake', () => {
          delete helper.dataset.mappyState;
          helper.dispatchEvent(new Event('mappy:wake'));
          if (text) text.textContent = mappyWakeText;
          if (live) live.textContent = mappyWakeText;
          el.setAttribute('aria-label', awakeLabel);
          if (tipLabel) bubble?.setAttribute('aria-label', tipLabel);
        });
        mappy.on('say', (t) => {
          if (!text || !t || t.startsWith('Zzz')) return;
          helper.dispatchEvent(new Event('mappy:say'));
          // the same word-by-word entrance as the 3D speech cloud
          text.textContent = '';
          t.split(/(\s+)/).forEach((w, i) => {
            if (!w) return;
            if (/^\s+$/.test(w)) { text.appendChild(document.createTextNode(' ')); return; }
            const sp = document.createElement('span'); sp.className = 'mappy-say__w'; sp.style.setProperty('--i', String(i >> 1)); sp.textContent = w;
            text.appendChild(sp);
          });
          if (content) { content.classList.remove('mappy-react'); void content.offsetWidth; content.classList.add('mappy-react'); }
        });
        bubble?.addEventListener('click', event => {
          if (!mappy.ready) return;
          if (helper.dataset.mappyState === 'sleeping') {
            event.preventDefault();
            mappy.touch('belly');
          } else {
            mappy.play('earflick', 0.15);
            mappy.express('happy', 1.2);
          }
        });
      }
    }).catch(() => { el.dataset.mappy3dState = 'error'; });
  }

  function start() {
    const boxes = document.querySelectorAll('[data-mappy3d]');
    if (!boxes.length) return;
    const reduced = matchMedia('(prefers-reduced-motion: reduce)');
    const welcome = new IntersectionObserver(entries => {
      for (const {target, isIntersecting} of entries) {
        if (!isIntersecting) continue;
        welcome.unobserve(target);
        if (reduced.matches) continue;
        // The mobile picture plays the same wave once. Load WebGL only for play.
        if (matchMedia('(max-width: 767px)').matches && !target.dataset.mappyActivated) {
          target.addEventListener('click', () => requestAnimationFrame(() => mount(target)), {once: true});
        } else {
          mount(target);
        }
      }
    });
    const io = new IntersectionObserver((entries) => entries.forEach((e) => {
      if (e.isIntersecting) { io.unobserve(e.target); idle(() => mount(e.target)); }
    }), { rootMargin: '200px 0px' });
    boxes.forEach((el) => {
      if (el.closest('[data-mappy-helper]')) welcome.observe(el);
      else io.observe(el);
    });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start, { once: true });
  else start();
})();
