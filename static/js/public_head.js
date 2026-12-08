(function () {
  const measurementId = document.currentScript.dataset.measurementId;
  if (measurementId) {
    window.dataLayer = window.dataLayer || [];
    window.gtag = function gtag() {
      window.dataLayer.push(arguments);
    };
    window.gtag("js", new Date());
    window.gtag("config", measurementId);
  }

  if (document.body?.classList.contains("page-place_list")) {
    const mobile = window.matchMedia("(max-width: 820px)");
    const controller = new window.AbortController();
    const {signal} = controller;
    let pendingFilter = null;

    function clearFilterClick() {
      pendingFilter?.removeAttribute("aria-busy");
      pendingFilter = null;
    }

    window.kidsMapTakeEarlyFilterClick = function () {
      const trigger = pendingFilter;
      clearFilterClick();
      controller.abort();
      delete window.kidsMapTakeEarlyFilterClick;
      return trigger;
    };

    document.addEventListener("click", function (event) {
      const trigger = event.target.closest("[data-filters-open]");
      const remember = trigger && mobile.matches && trigger !== pendingFilter;
      clearFilterClick();
      if (remember) {
        pendingFilter = trigger;
        pendingFilter.setAttribute("aria-busy", "true");
      }
    }, {signal});
    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape" && pendingFilter) {
        event.preventDefault();
        clearFilterClick();
      }
    }, {signal});
    window.addEventListener("load", window.kidsMapTakeEarlyFilterClick, {once: true, signal});
  }

  function revealIcons() {
    document.documentElement.classList.add("km-icons-ready");
  }

  if (!document.fonts || !document.fonts.load) {
    revealIcons();
    return;
  }

  document.fonts.load('24px "Material Symbols Rounded"', "home").then(function (fonts) {
    if (fonts.length) revealIcons();
  }, revealIcons);
  window.setTimeout(revealIcons, 12000);
})();
