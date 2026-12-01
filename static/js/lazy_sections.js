// Templates keep section assets and their configuration inert until needed.
(function () {
  function loadAsset(source, anchor) {
    return new Promise((resolve, reject) => {
      const asset = document.createElement(source.localName);
      for (const {name, value} of source.attributes) asset.setAttribute(name, value);
      asset.onload = resolve;
      asset.onerror = () => { asset.remove(); reject(new Error("Section asset unavailable")); };
      if (anchor) anchor.after(asset);
      else document.head.appendChild(asset);
    });
  }

  const deferredStyles = new WeakMap();

  function loadDeferredStyle(anchor) {
    const source = anchor?.content.querySelector('link[rel="stylesheet"][href]');
    if (!source) return;
    if (!deferredStyles.has(anchor)) {
      const ready = loadAsset(source, anchor).then(() => true, () => {
        deferredStyles.delete(anchor);
        return false;
      });
      deferredStyles.set(anchor, ready);
    }
    return deferredStyles.get(anchor);
  }
  window.KidsMapLoadDeferredStyle = loadDeferredStyle;

  const searchAnchor = document.querySelector("template[data-search-suggestion-styles]");
  if (searchAnchor) window.KidsMapLoadSearchStyles = () => loadDeferredStyle(searchAnchor);

  for (const group of document.querySelectorAll("template[data-scripts-near]")) {
    const targets = Array.from(document.querySelectorAll(group.dataset.scriptsNear));
    if (!targets.length) continue;
    const styleAnchors = group.dataset.sectionStyles
      ? Array.from(document.querySelectorAll(group.dataset.sectionStyles)) : [];
    const sources = Array.from(group.content.querySelectorAll('link[rel="stylesheet"][href], script[src]'));
    let pending = false;
    let observer;

    async function load() {
      if (pending) return;
      pending = true;
      try {
        if (styleAnchors.length) {
          const ready = await Promise.all(styleAnchors.map(loadDeferredStyle));
          if (!ready.every(Boolean)) return;
        }
        while (sources.length) {
          const source = sources[0];
          const optionalStyle = source.matches("link[data-section-optional]");
          await loadAsset(source, optionalStyle ? group : undefined).catch(error => {
            if (!optionalStyle) throw error;
          });
          sources.shift();
        }
        observer?.disconnect();
        for (const target of targets) {
          target.removeEventListener("focusin", load);
          target.removeEventListener("pointerdown", load);
        }
      } catch {
        // A later intersection or interaction retries the unfinished part of this group.
      } finally {
        pending = false;
      }
    }

    if (!("IntersectionObserver" in window)) { load(); continue; }
    observer = new IntersectionObserver(entries => {
      if (entries.some(entry => entry.isIntersecting && entry.target.getClientRects().length)) load();
    }, {rootMargin: "160px 0px"});
    for (const target of targets) {
      observer.observe(target);
      target.addEventListener("focusin", load);
      target.addEventListener("pointerdown", load, {passive: true});
    }
  }
}());
