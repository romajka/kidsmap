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

  const searchAnchor = document.querySelector("template[data-search-suggestion-styles]");
  const searchStyles = searchAnchor?.content.querySelector('link[rel="stylesheet"][href]');
  if (searchStyles) {
    let ready;
    window.KidsMapLoadSearchStyles = function () {
      if (!ready) {
        ready = loadAsset(searchStyles, searchAnchor).then(() => true, () => {
          ready = null;
          return false;
        });
      }
      return ready;
    };
  }

  for (const group of document.querySelectorAll("template[data-scripts-near]")) {
    const targets = Array.from(document.querySelectorAll(group.dataset.scriptsNear));
    if (!targets.length) continue;
    const sources = Array.from(group.content.querySelectorAll('link[rel="stylesheet"][href], script[src]'));
    let pending = false;
    let observer;

    async function load() {
      if (pending) return;
      pending = true;
      try {
        while (sources.length) {
          await loadAsset(sources[0]);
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
