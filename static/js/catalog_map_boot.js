(function () {
  const panel = document.querySelector("[data-catalog-map-panel]");
  const status = document.querySelector("[data-catalog-map-status]");
  const bundle = panel?.dataset.catalogMapBundle;
  if (!bundle || !status) return;

  const mapHash = "#" + panel.id;
  const styles = document.querySelector("template[data-catalog-map-styles]");
  let openButton = null;
  let requestedFromHash = false;
  let script = null;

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

  function fail() {
    script.remove();
    script = null;
    resetRequest(openButton ? panel.dataset.errorMessage : "");
  }

  function finish() {
    if (typeof window.kidsMapOpenCatalogMap !== "function") {
      fail();
      return;
    }
    const shouldOpen = Boolean(openButton);
    resetRequest();
    document.removeEventListener("click", handleClick);
    document.removeEventListener("keydown", handleEscape);
    window.removeEventListener("hashchange", openFromHash);
    if (shouldOpen && panel.hidden) window.kidsMapOpenCatalogMap();
  }

  function requestOpen(button, fromHash = false) {
    if (!button || openButton) return;
    openButton = button;
    requestedFromHash = fromHash;
    openButton.setAttribute("aria-busy", "true");
    showStatus(panel.dataset.loadingMessage);
    if (script) return;

    window.KidsMapLoadDeferredStyle?.(styles);
    script = document.createElement("script");
    script.src = bundle;
    script.addEventListener("load", finish, {once: true});
    script.addEventListener("error", fail, {once: true});
    document.head.appendChild(script);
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
