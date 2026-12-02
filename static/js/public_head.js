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
