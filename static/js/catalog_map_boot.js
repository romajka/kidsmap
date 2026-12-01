(function () {
  const panel = document.querySelector("[data-catalog-map-panel]");
  const status = document.querySelector("[data-catalog-map-status]");
  const bundle = panel?.dataset.catalogMapBundle;
  if (!bundle || !status) return;

  const mapHash = "#" + panel.id;
  const styles = document.querySelector("template[data-catalog-map-styles]");
  // A direct map link can start loading before the deferred public shell runs.
  const shellReady = !window.KidsMapLoadDeferredStyle && document.readyState !== "complete"
    ? new Promise(resolve => document.addEventListener("DOMContentLoaded", resolve, {once: true}))
    : null;
  let openButton = null;
  let requestedFromHash = false;
  let bundleReady = null;
  let fallbackStyles = null;
  let loading = false;

  function showStatus(message) {
    status.textContent = message;
    status.hidden = !message;
  }

  function resetRequest(message = "") {
    openButton?.removeAttribute("aria-busy");
    openButton = null;
    requestedFromHash = false;
    showStatus(message);
  }

  function loadAsset(asset, attach, isUsable = () => true) {
    return new Promise((resolve, reject) => {
      const fail = () => {
        asset.remove();
        reject(new Error("Map asset unavailable"));
      };
      asset.addEventListener("load", () => {
        if (isUsable()) resolve(true);
        else fail();
      }, {once: true});
      asset.addEventListener("error", fail, {once: true});
      attach(asset);
    });
  }

  function loadBundle() {
    if (bundleReady) return bundleReady;
    const script = document.createElement("script");
    script.src = bundle;
    bundleReady = loadAsset(script, asset => document.head.append(asset),
      () => typeof window.kidsMapOpenCatalogMap === "function").catch(error => {
      bundleReady = null;
      throw error;
    });
    return bundleReady;
  }

  function loadStylesWithoutShell() {
    if (fallbackStyles) return fallbackStyles;
    const source = styles?.content.querySelector('link[rel="stylesheet"][href]');
    if (!source) return;
    fallbackStyles = loadAsset(source.cloneNode(), link => styles.after(link)).catch(error => {
      fallbackStyles = null;
      throw error;
    });
    return fallbackStyles;
  }

  async function loadStyles() {
    if (shellReady) await shellReady;
    const ready = window.KidsMapLoadDeferredStyle?.(styles) ?? loadStylesWithoutShell();
    if (!(await ready)) throw new Error("Map styles unavailable");
  }

  function finish() {
    if (!openButton) return;
    resetRequest();
    document.removeEventListener("click", handleClick);
    document.removeEventListener("keydown", handleEscape);
    window.removeEventListener("hashchange", openFromHash);
    if (panel.hidden) window.kidsMapOpenCatalogMap();
  }

  async function requestOpen(button, fromHash = false) {
    if (!button || openButton) return;
    openButton = button;
    requestedFromHash = fromHash;
    openButton.setAttribute("aria-busy", "true");
    showStatus(panel.dataset.loadingMessage);
    if (loading) return;

    loading = true;
    try {
      await Promise.all([loadStyles(), loadBundle()]);
    } catch {
      resetRequest(openButton ? panel.dataset.errorMessage : "");
      return;
    } finally {
      loading = false;
    }
    finish();
  }

  function cancelOpen() {
    resetRequest();
    if (window.location.hash === mapHash) {
      window.history.replaceState(window.history.state, "", window.location.pathname + window.location.search);
    }
  }

  function handleClick(event) {
    const button = event.target.closest("[data-catalog-map-open]");
    if (button) {
      if (openButton) cancelOpen();
      else requestOpen(button);
    } else if (event.target.closest("[data-catalog-list-view]")) {
      cancelOpen();
    }
  }

  function handleEscape(event) {
    if (!openButton || event.key !== "Escape" || event.defaultPrevented) return;
    event.preventDefault();
    cancelOpen();
    document.querySelector("[data-catalog-map-open]")?.focus({preventScroll: true});
  }

  function openFromHash() {
    if (window.location.hash === mapHash) {
      requestOpen(document.querySelector("[data-catalog-map-open]"), true);
    } else if (requestedFromHash) {
      resetRequest();
    }
  }

  document.addEventListener("click", handleClick);
  document.addEventListener("keydown", handleEscape);
  window.addEventListener("hashchange", openFromHash);
  openFromHash();
}());
