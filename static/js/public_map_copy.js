(function () {
  "use strict";

  let source;
  let config;

  function read() {
    const current = document.getElementById("km-public-map-copy");
    if (!config || current !== source) {
      source = current;
      config = current ? JSON.parse(current.textContent) : {};
    }
    return config;
  }

  function count(kind, total) {
    const {language, counts} = read();
    const remainder = total % 10;
    const teens = total % 100 >= 11 && total % 100 <= 14;
    let form = total === 1 ? "one" : "many";
    if (language === "ru" && !teens) {
      if (remainder === 1) form = "one";
      else if (remainder >= 2 && remainder <= 4) form = "few";
    }
    const pattern = counts?.[kind]?.[form] || "{count}";
    return pattern.replace("{count}", String(total));
  }

  window.KidsMapPublicMapCopy = {read, count};
})();
