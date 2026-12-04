/* Organization public page: count-up stats, scroll reveal, scrollspy for the
   section tabs, direction chips wired to the branch filter, and a lazily
   loaded branch map synced with the cards. Progressive: the page works fully
   without it. */
(() => {
  'use strict';
  const reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const doc = document;

  // Scroll reveal ---------------------------------------------------------
  const reveal = doc.querySelectorAll('[data-orgv-reveal], .public-section, .public-branch-item, .public-review-card, .public-program-card');
  if ('IntersectionObserver' in window && !reduce) {
    doc.documentElement.classList.add('orgv-js');
    const io = new IntersectionObserver(entries => entries.forEach(entry => {
      if (entry.isIntersecting) { entry.target.classList.add('is-in'); io.unobserve(entry.target); }
    }), { rootMargin: '0px 0px -8% 0px', threshold: 0.08 });
    reveal.forEach(el => { el.classList.add('orgv-reveal'); io.observe(el); });
  }

  // Count-up --------------------------------------------------------------
  const counters = doc.querySelectorAll('[data-orgv-count]');
  if ('IntersectionObserver' in window && !reduce) {
    const io = new IntersectionObserver(entries => entries.forEach(entry => {
      if (!entry.isIntersecting) return;
      io.unobserve(entry.target);
      const el = entry.target, end = Number(el.dataset.orgvCount) || 0;
      if (end < 2) return;
      const t0 = performance.now(), dur = Math.min(1100, 400 + end * 40);
      const step = now => {
        const k = Math.min(1, (now - t0) / dur);
        el.textContent = Math.round(end * (1 - Math.pow(1 - k, 3)));
        if (k < 1) requestAnimationFrame(step);
      };
      el.textContent = '0';
      requestAnimationFrame(step);
    }), { threshold: 0.6 });
    counters.forEach(el => io.observe(el));
  }

  // Scrollspy for the sticky section tabs ---------------------------------
  const links = [...doc.querySelectorAll('.public-entity-nav__link[href^="#"]')];
  const targets = links.map(a => doc.getElementById(a.getAttribute('href').slice(1))).filter(Boolean);
  if (links.length && 'IntersectionObserver' in window) {
    const setActive = id => links.forEach(a => {
      const on = a.getAttribute('href') === '#' + id;
      a.classList.toggle('is-active', on);
      if (on) a.setAttribute('aria-current', 'true'); else a.removeAttribute('aria-current');
    });
    const spy = new IntersectionObserver(entries => {
      const visible = entries.filter(e => e.isIntersecting).sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top);
      if (visible[0]) setActive(visible[0].target.id);
    }, { rootMargin: '-30% 0px -60% 0px' });
    targets.forEach(t => spy.observe(t));
  }

  // Mobile action bar: shown once the hero scrolls away.
  const mbar = doc.querySelector('[data-orgv-mbar]:not([hidden])');
  const hero = doc.querySelector('.public-org-hero-card');
  if (mbar && hero && 'IntersectionObserver' in window) {
    let heroGone = false;
    const update = () => {
      const on = heroGone;
      mbar.classList.toggle('is-visible', on);
      doc.body.classList.toggle('orgv-mbar-on', on);
      mbar.setAttribute('aria-hidden', String(!on));
      mbar.querySelectorAll('a').forEach(a => a.tabIndex = on ? 0 : -1);
    };
    new IntersectionObserver(([e]) => { heroGone = !e.isIntersecting; update(); }).observe(hero);
  }

  // Direction chips -> branch activity filter -----------------------------
  const chips = doc.querySelectorAll('[data-orgv-activity]');
  const activitySelect = doc.getElementById('branch-activity-filter');
  chips.forEach(chip => chip.addEventListener('click', () => {
    const value = chip.dataset.orgvActivity;
    const active = chip.getAttribute('aria-pressed') === 'true';
    chips.forEach(c => c.setAttribute('aria-pressed', 'false'));
    const next = active ? '' : value;
    if (!active) chip.setAttribute('aria-pressed', 'true');
    if (activitySelect) {
      const option = [...doc.querySelectorAll('#custom-select-activity .km-custom-select__option')].find(o => o.dataset.value === next);
      if (option) option.click();
      else { activitySelect.value = next; activitySelect.dispatchEvent(new Event('change', { bubbles: true })); }
    }
    const branches = doc.getElementById('branches');
    if (branches) branches.scrollIntoView({ behavior: reduce ? 'auto' : 'smooth', block: 'start' });
  }));

  // Branch map ------------------------------------------------------------
  const wrap = doc.querySelector('[data-orgv-branches]');
  const mapBox = doc.querySelector('[data-orgv-map]');
  const viewSwitch = doc.querySelector('[data-orgv-viewswitch]');
  const fallback = doc.querySelector('[data-orgv-map-fallback]');
  const dataEl = doc.getElementById('orgv-map-points');
  if (!wrap || !mapBox || !dataEl) return;

  let points;
  try { points = JSON.parse(dataEl.textContent); } catch { points = []; }
  const canvas = mapBox.querySelector('[data-orgv-map-canvas]');
  const cards = new Map([...wrap.querySelectorAll('[data-branch-id]')].map(card => [card.dataset.branchId, card]));
  const markers = new Map();
  let map, popup, selectedBranchId, tileListener, loadTimeout;
  let failed = false;
  let started = false;

  function showListOnError() {
    if (failed) return;
    failed = true;
    const hadFocus = viewSwitch?.contains(doc.activeElement) || mapBox.contains(doc.activeElement);
    clearTimeout(loadTimeout);
    tileListener?.remove();
    popup?.close();
    markers.forEach(({marker}) => marker.setMap(null));
    markers.clear();
    map = null;
    canvas.replaceChildren();
    mapBox.hidden = true;
    wrap.dataset.view = 'list';
    if (viewSwitch) viewSwitch.hidden = true;
    if (fallback) {
      fallback.hidden = false;
      fallback.textContent = fallback.dataset.message;
      if (hadFocus) fallback.focus({ preventScroll: true });
    }
  }

  function highlight(id, active) {
    const highlighted = active || id === selectedBranchId;
    cards.get(id)?.classList.toggle('is-hot', highlighted);
    markers.get(id)?.visual.classList.toggle('is-hot', highlighted);
  }

  function syncFilter() {
    if (!map) return;
    const positions = [];
    markers.forEach(({marker, position}, id) => {
      const visible = !cards.get(id)?.hidden;
      if (visible) positions.push(position);
      else if (id === selectedBranchId) popup.close();
      const targetMap = visible ? map : null;
      if (marker.getMap() !== targetMap) marker.setMap(targetMap);
    });
    if (wrap.dataset.view !== 'split') return;
    if (positions.length === 1) {
      map.setCenter(positions[0]);
      map.setZoom(15);
    } else if (positions.length > 1) {
      const bounds = new window.google.maps.LatLngBounds();
      positions.forEach(position => bounds.extend(position));
      map.fitBounds(bounds, 46);
    }
  }

  function watchTiles() {
    if (!mapBox.classList.contains('is-ready')) {
      clearTimeout(loadTimeout);
      loadTimeout = setTimeout(showListOnError, 8000);
    }
  }

  function createPopup(point) {
    const link = doc.createElement('a');
    link.className = 'orgv-popup';
    link.href = point.url;
    if (point.image) {
      const photo = doc.createElement('img');
      photo.src = point.image;
      photo.alt = '';
      link.append(photo);
    }
    const name = doc.createElement('strong');
    name.textContent = point.name;
    const address = doc.createElement('span');
    address.textContent = point.address;
    link.append(name, address);
    return link;
  }

  function initGoogleMap() {
    clearTimeout(loadTimeout);
    if (failed || map || wrap.dataset.view !== 'split') return;
    try {
      const mapId = mapBox.dataset.googleMapId;
      const options = {
        center: { lat: points[0].lat, lng: points[0].lng },
        zoom: 15,
        maxZoom: 18,
        mapTypeControl: false,
        streetViewControl: false,
        fullscreenControl: false,
        cameraControl: false,
        zoomControl: true,
        clickableIcons: false,
        gestureHandling: 'cooperative',
      };
      if (mapId) options.mapId = mapId;
      const googleMap = new window.google.maps.Map(canvas, options);
      if (failed) return;
      map = googleMap;
      popup = new window.google.maps.InfoWindow({ maxWidth: 250 });
      popup.addListener('close', () => {
        const previous = selectedBranchId;
        selectedBranchId = null;
        if (previous) highlight(previous, false);
      });
      tileListener = map.addListener('tilesloaded', () => {
        clearTimeout(loadTimeout);
        tileListener.remove();
        mapBox.classList.add('is-ready');
      });
      points.forEach((point, index) => {
        const id = String(point.id);
        const visual = doc.createElement('span');
        visual.className = 'orgv-pin';
        visual.innerHTML = `<span class="orgv-pin__dot"><span class="orgv-pin__shape"><b>${index + 1}</b></span></span>`;
        const position = { lat: point.lat, lng: point.lng };
        const marker = window.kidsMapCreateGoogleMarker({
          position, mapId, ownerMap: map, title: point.name,
          publicVisual: true, visual, skipEntrance: true,
          icon: { scaledSize: new window.google.maps.Size(44, 44), anchor: new window.google.maps.Point(22, 44) },
        });
        visual.addEventListener('mouseenter', () => highlight(id, true));
        visual.addEventListener('mouseleave', () => highlight(id, false));
        marker.addListener('click', event => {
          const previous = selectedBranchId;
          selectedBranchId = id;
          if (previous && previous !== id) highlight(previous, false);
          highlight(id, true);
          popup.setContent(createPopup(point));
          popup.open({ map, anchor: marker, shouldFocus: event?.domEvent?.detail === 0 });
        });
        markers.set(id, { marker, position, visual });
      });
      syncFilter();
      watchTiles();
    } catch {
      showListOnError();
    }
  }

  function startGoogle() {
    if (failed || started || wrap.dataset.view !== 'split') return;
    started = true;
    const previousAuthFailure = window.gm_authFailure;
    window.gm_authFailure = function () {
      showListOnError();
      previousAuthFailure?.();
    };
    if (window.google?.maps?.Map) {
      initGoogleMap();
      return;
    }
    window.kidsMapInitOrganizationMap = initGoogleMap;
    const script = doc.createElement('script');
    script.src = mapBox.dataset.googleSrc;
    script.async = true;
    script.referrerPolicy = 'strict-origin';
    script.onerror = showListOnError;
    loadTimeout = setTimeout(showListOnError, 8000);
    doc.head.appendChild(script);
  }

  if (!points?.length || !mapBox.dataset.googleSrc) {
    showListOnError();
    return;
  }

  const viewButtons = [...doc.querySelectorAll('[data-orgv-view]')];
  viewButtons.forEach(btn => btn.addEventListener('click', () => {
    viewButtons.forEach(b => {
      b.classList.toggle('is-active', b === btn);
      b.setAttribute('aria-selected', String(b === btn));
    });
    wrap.dataset.view = btn.dataset.orgvView;
    if (wrap.dataset.view === 'list') {
      if (map) clearTimeout(loadTimeout);
      popup?.close();
    } else if (map) {
      requestAnimationFrame(syncFilter);
      watchTiles();
    } else if (started && window.google?.maps?.Map) {
      initGoogleMap();
    } else {
      startGoogle();
    }
  }));

  cards.forEach((card, id) => {
    card.addEventListener('mouseenter', () => highlight(id, true));
    card.addEventListener('mouseleave', () => highlight(id, false));
    card.addEventListener('focusin', () => highlight(id, true));
    card.addEventListener('focusout', () => highlight(id, false));
  });

  const list = doc.getElementById('public-branches-list');
  if (list && 'MutationObserver' in window) {
    let pending = 0;
    new MutationObserver(() => {
      cancelAnimationFrame(pending);
      pending = requestAnimationFrame(syncFilter);
    }).observe(list, { attributes: true, subtree: true, attributeFilter: ['hidden'] });
  }

  if ('IntersectionObserver' in window) {
    const io = new IntersectionObserver(entries => {
      if (entries.some(e => e.isIntersecting)) {
        io.disconnect();
        startGoogle();
      }
    }, { rootMargin: '300px' });
    io.observe(mapBox);
  } else {
    startGoogle();
  }
})();
