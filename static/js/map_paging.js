/* Bounded, explicit map loading shared by both public map views. */
(() => {
  'use strict';
  function merge(previous, incoming) {
    const points = new Map(previous.map(point => [point.key || String(point.id), {...point, members: [...(point.members || [point])]}]));
    incoming.forEach(point => {
      const key = point.key || String(point.id), existing = points.get(key);
      if (!existing) points.set(key, {...point, members: [...(point.members || [point])]});
      else {
        const ids = new Set(existing.members.map(member => member.id));
        (point.members || [point]).forEach(member => { if (!ids.has(member.id)) { existing.members.push(member); ids.add(member.id); } });
      }
    });
    return [...points.values()];
  }
  function create({control, initial, getParams, onChange, getPoints = payload => payload.points, autoLoad = false}) {
    const status = control.querySelector('[data-map-status]'), button = control.querySelector('[data-map-more]');
    const showCount = control.dataset.mapPagination !== 'home';
    let points = merge([], initial.points || []), count = initial.count || 0;
    let cursor = initial.next_cursor, more = !!initial.has_more, bounds = null;
    let viewportKey = null;
    let generation = 0, controller = null, busy = false, failed = null, timer = null, autoTimer = null, destroyed = false;
    function scheduleNext() {
      clearTimeout(autoTimer);
      if (autoLoad && more && !failed && !busy && !destroyed) autoTimer = setTimeout(() => api.more(), 0);
    }
    function render() {
      let statusText = '';
      if (failed) {
        statusText = control.dataset.errorLabel;
      } else if (showCount) {
        const shown = points.reduce((sum, point) => sum + point.members.length, 0);
        statusText = (control.dataset.shownLabel || '{shown} / {total}').replace('{shown}', shown).replace('{total}', count);
      }
      status.textContent = statusText;
      button.hidden = !more && !failed;
      if (!showCount) {
        status.hidden = !failed;
        control.hidden = button.hidden;
      }
      button.disabled = busy;
      button.textContent = busy ? control.dataset.loadingLabel || '…' : failed ? control.dataset.retryLabel || 'Retry' : control.dataset.moreLabel || 'More';
      control.setAttribute('aria-busy', busy ? 'true' : 'false');
    }
    async function request(append, windowBounds) {
      if (destroyed) return;
      clearTimeout(autoTimer);
      const current = ++generation;
      if (controller) controller.abort();
      controller = new AbortController(); busy = true; failed = null; render();
      const params = new URLSearchParams(getParams());
      params.delete('after');
      ['south','west','north','east'].forEach(name => params.delete(name));
      if (windowBounds) Object.entries(windowBounds).forEach(([key,value]) => params.set(key,String(value)));
      if (append && cursor !== null && cursor !== undefined) params.set('after',String(cursor));
      try {
        const response = await fetch(control.dataset.mapEndpoint + '?' + params, {signal:controller.signal, credentials:'same-origin', headers:{Accept:'application/json'}});
        if (!response.ok) throw new Error('Map request failed');
        const payload = await response.json();
        if (!Array.isArray(payload.points) || !Number.isFinite(payload.count)) throw new Error('Invalid map response');
        if (payload.has_more && (payload.next_cursor == null || (append && String(payload.next_cursor) === String(cursor)))) throw new Error('Invalid map cursor');
        if (current !== generation || destroyed) return;
        points = merge(append ? points : [], getPoints(payload)); count = payload.count;
        cursor = payload.next_cursor; more = !!payload.has_more; bounds = windowBounds;
        onChange(points, {count, append, bounds, hasMore: more, pointsLabel: payload.points_label});
      } catch (error) {
        if (current !== generation || destroyed || error.name === 'AbortError') return;
        failed = {append, bounds:windowBounds};
      } finally {
        if (current === generation && !destroyed) { busy = false; render(); scheduleNext(); }
      }
    }
    const api = {
      get points() { return points; }, get count() { return count; },
      replace(nextBounds=null) { clearTimeout(timer); timer=null; if (!nextBounds) viewportKey=null; return request(false,nextBounds); },
      more() { if (busy || (!more && !failed)) return Promise.resolve(); const retry=failed; return request(retry ? retry.append : true,retry ? retry.bounds : bounds); },
      viewport(nextBounds) { const key=JSON.stringify(Object.values(nextBounds).map(v=>Number(v).toFixed(5))); if (key===viewportKey) return; viewportKey=key; clearTimeout(timer); timer=setTimeout(() => api.replace(nextBounds),300); },
      destroy() { destroyed=true; generation++; clearTimeout(timer); clearTimeout(autoTimer); controller?.abort(); button.removeEventListener('click',click); },
    };
    function click() { api.more(); }
    button.addEventListener('click',click);render();scheduleNext();return api;
  }
  window.KidsMapPaging = {create};
})();
