/* KidsMap · Home map explorer motion layer.
 * Adds scroll reveal, staggered cards, count-up, pointer spotlight and
 * full-screen mode for the map.
 * It only decorates the DOM that home_map.js renders; data, filters,
 * selection and paging stay in home_map.js. */
(async function () {
  "use strict";

  const root = document.querySelector("[data-home-map-explorer]");
  if (!root || root.dataset.kmfxReady) return;
  if (document.currentScript?.dataset.homeMapOverlayCss) {
    root.dataset.kmfxReady = "loading";
    const loaded = await new Promise(resolve => {
      root.addEventListener("kidsmap:home-map-overlay-ready", event => resolve(event.detail), {once: true});
    });
    if (!loaded) {
      delete root.dataset.kmfxReady;
      return;
    }
  }
  root.dataset.kmfxReady = "1";

  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)");
  const finePointer = window.matchMedia("(hover: hover) and (pointer: fine)");
  const expandLabel = root.dataset.fxExpand || "";
  const closeLabel = root.dataset.fxClose || "";

  const workspace = root.querySelector(".home-explorer-workspace");
  const container = root.querySelector(".home-map-container");
  const mapEl = document.getElementById("home-map");
  const list = root.querySelector("[data-home-map-list]");
  const tabs = Array.from(root.querySelectorAll("[data-home-explorer-tab]"));

  const icon = {
    expand: '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M15 3h6v6"/><path d="M9 21H3v-6"/><path d="M21 3l-7 7"/><path d="M3 21l7-7"/></svg>',
    close: '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" aria-hidden="true"><path d="M18 6 6 18"/><path d="m6 6 12 12"/></svg>',
  };

  root.classList.add("kmfx");

  /* ── 1. Scroll reveal ─────────────────────────────────────────────── */
  const revealTargets = [
    ".home-hero-search-area", ".home-map-result-status", ".home-explorer-tabs",
    ".home-explorer-list-panel", ".home-map-pagination",
  ];
  let order = 0;
  revealTargets.forEach((selector) => {
    root.querySelectorAll(":scope " + selector).forEach((el) => {
      if (el.closest(".kmfx-bar")) return;
      el.classList.add("kmfx-reveal");
      el.style.setProperty("--kmfx-i", String(order++));
    });
  });

  function revealNow() {
    if (root.classList.contains("kmfx-in")) return;
    root.classList.add("kmfx-in");
    countUpInitial();
    window.setTimeout(() => root.classList.add("kmfx-settled"), 1700);
  }
  if (reduced.matches || typeof IntersectionObserver !== "function") {
    root.classList.add("kmfx-in", "kmfx-settled");
  } else {
    root.classList.add("kmfx-armed");
    const io = new IntersectionObserver((entries) => {
      if (entries.some((entry) => entry.isIntersecting)) { io.disconnect(); revealNow(); }
    }, {threshold: 0.12, rootMargin: "0px 0px -8% 0px"});
    io.observe(root);
    // Deep links (#home-map-section) and very tall phones: never leave it hidden.
    window.setTimeout(() => { if (root.getBoundingClientRect().top < window.innerHeight) revealNow(); }, 1200);
  }

  /* ── 1b. Map preview live loader ("Mappy Route & Live Coast") ─────── */
  (function initMapPreviewLoader() {
    const lang = (document.documentElement.lang || "az").toLowerCase().split("-")[0];
    const previewRoot = root.querySelector("[data-home-map-preview]");
    const previewSurface = previewRoot?.querySelector(".home-map-preview");
    if (!previewRoot || !previewSurface || previewRoot.classList.contains("is-live")) return;

    // Exact brand bear-pin mark geometry from static/img/logo-mark.svg
    const BRAND_BEAR_PIN_SVG =
      '<svg viewBox="260 60 720 850" aria-hidden="true" focusable="false">' +
        '<path fill="#136f38" stroke="#fcfcfc" stroke-width="26" stroke-linejoin="round" d="M909.1,265.5c25.2-56.6,1.7-122.5-55.6-148.1-48.6-21.7-103.7-4.7-135.5,36.8-4,5.3-11,7.4-17.3,5.3-33.8-11.2-63.8-16.5-93.8-16.3-30-.2-60,5.1-93.8,16.3-6.3,2.1-13.2,0-17.3-5.3-31.8-41.5-86.9-58.6-135.5-36.8-57.3,25.6-80.8,91.5-55.6,148.1,7.5,16.8,18.8,29.9,31.7,42.2,4.2,4,5.8,10.1,4.2,15.7-37.8,128.5,11,223,87.5,324.4l128.5,170.4c13.7,18.2,25.1,36.6,37,55.9,6.1,9.8,20.3,9.8,26.4,0,11.9-19.3,23.3-37.8,37-55.9l128.5-170.4c76.5-101.4,125.3-195.9,87.5-324.4-1.6-5.6,0-11.7,4.2-15.7,13-12.3,24.3-25.5,31.7-42.2Z"/>' +
        '<ellipse fill="#a8d59b" cx="606.9" cy="459.4" rx="107.5" ry="86"/>' +
        '<path fill="#0d4924" d="M652.8,473.8c-2.5,0-4.9,1.8-5.1,4.4-.5,5.4-3.1,10.3-7.3,13.4-4.6,3.4-10.5,4.5-15.9,3-7.5-2.1-12.4-8.7-12.3-16.4v-9.3c.1-2.2,1.1-4,3-5.2l4.4-2.7c7.2-4.4,17.3-14,21.1-21.9,3.7-7.6,3.2-16.9-4.3-21.9-5.3-3.5-11.5-4.1-17.8-4.1h-23.6c-6.3,0-12.5.6-17.8,4.1-7.5,5-8,14.3-4.3,21.9,3.8,7.8,13.9,17.5,21.1,21.9l4.4,2.7c1.9,1.1,2.8,3,2.8,5.2v9.3c.2,7.7-4.7,14.3-12.2,16.4-5.4,1.5-11.2.5-15.9-3-4.2-3.1-6.8-8-7.3-13.4-.2-2.6-2.6-4.4-5.1-4.4-3.3,0-5.6,2.5-5.4,5.8.5,6.6,3.4,12.6,7.9,17.4,7.8,8.1,19.6,11,30.2,7.3,5.7-2,9.4-5.3,13.2-9.8,3.8,4.5,7.5,7.8,13.2,9.8,10.6,3.7,22.4.8,30.2-7.3,4.5-4.7,7.5-10.8,7.9-17.4.2-3.2-2.1-5.8-5.4-5.8Z"/>' +
        '<path fill="#a8d59b" d="M808.2,155.4c-9.5-.2-18.9,1.6-27.6,5.3-9.1,4.3-22.4,11.5-20,22,1.3,4.6,5.9,8.5,9.9,11.6,25.6,17.7,48,39.4,68.2,62.9,6.8,6.9,13.9,8.8,20.5,1.3,10.3-12.6,14-31,11.8-47.1-3.9-31-31.5-55.7-62.6-56.1h-.2ZM404.8,155.4c-28.4.4-54.3,20.8-61.3,48.6-2.5,9.6-2.8,19.9-.9,29.7,3.1,14.9,14.7,42.3,32,24.1,20.2-23.5,42.4-45.4,68-63.1,4.1-3.1,8.7-7.1,9.9-11.7,2.5-10.5-10.8-17.8-19.9-22.2-8.7-3.8-18.2-5.7-27.8-5.5h-.2Z"/>' +
        '<path fill="#0d4924" d="M546.6,341.9v-.2c-5.8-17-22.6-28.4-40.5-30-2.3-.3-4.7-.4-7.1-.4-2.4,0-4.8.2-7.1.4-17.9,1.6-34.7,13-40.4,30v.2c-2.3,6.4-6.6,23.2.5,26.8,3,1.2,7.2-.9,10.2-2.5,3.1-1.7,6.3-3.4,9.6-4.8,8.5-3.5,17.9-5.1,27.2-5.2,9.3,0,18.8,1.7,27.2,5.2,3.3,1.3,6.5,3,9.6,4.8,3,1.6,7.2,3.8,10.2,2.5,7.1-3.6,2.9-20.4.6-26.8Z"/>' +
        '<path fill="#0d4924" d="M761.6,341.9v-.2c-5.8-17-22.6-28.4-40.5-30-2.3-.3-4.7-.4-7.1-.4-2.4,0-4.8.2-7.1.4-17.9,1.6-34.7,13-40.4,30v.2c-2.3,6.4-6.6,23.2.5,26.8,3,1.2,7.2-.9,10.2-2.5,3.1-1.7,6.3-3.4,9.6-4.8,8.5-3.5,17.9-5.1,27.2-5.2,9.3,0,18.8,1.7,27.2,5.2,3.3,1.3,6.5,3,9.6,4.8,3,1.6,7.2,3.8,10.2,2.5,7.1-3.6,2.9-20.4.6-26.8Z"/>' +
      '</svg>';

    // Exact category icons from static/icons/categories/*.svg (explicit 24x24 so nested SVG never expands to 100%)
    const CAT_ICONS = {
      parks: '<svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2 21h20"/><path d="M6 21v-7"/><path d="M6 14C3.8 14 2 12.2 2 10s1.8-4 4-4c.4 0 .8.1 1.1.2C7.8 4.2 9.5 3 11.5 3c2.4 0 4.3 1.8 4.5 4.1 1.2.5 2 1.7 2 3 0 1.9-1.5 3.5-3.4 3.5"/><path d="M14 21l3-11 3 11"/><path d="M15 17h4"/><path d="M17 10v6"/><path d="M15.5 16h3"/></svg>',
      art: '<svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="13.5" cy="6.5" r=".7"/><circle cx="17.5" cy="10.5" r=".7"/><circle cx="8.5" cy="7.5" r=".7"/><circle cx="6.5" cy="12.5" r=".7"/><path d="M12 2C6.5 2 2 6.5 2 12s4.5 10 10 10c.926 0 1.648-.746 1.648-1.688 0-.437-.18-.835-.437-1.125-.29-.289-.438-.652-.438-1.125a1.64 1.64 0 0 1 1.668-1.668h1.996c3.051 0 5.555-2.503 5.555-5.554C21.965 6.012 17.461 2 12 2z"/></svg>',
      sports: '<svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 9H4.5a2.5 2.5 0 0 1 0-5H6"/><path d="M18 9h1.5a2.5 2.5 0 0 0 0-5H18"/><path d="M4 22h16"/><path d="M10 14.66V17c0 .55-.47.98-.97 1.21C7.85 18.75 7 20.24 7 22"/><path d="M14 14.66V17c0 .55.47.98.97 1.21C16.15 18.75 17 20.24 17 22"/><path d="M18 2H6v7c0 6 4 9 6 9s6-3 6-9V2Z"/></svg>',
      museums: '<svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m3 9 9-5 9 5"/><path d="M5 10h14M4 20h16M6.5 10v7M10.2 10v7M13.8 10v7M17.5 10v7"/><path d="M3 22h18"/></svg>',
    };

    function readTotalPlaces() {
      try {
        const meta = JSON.parse(document.getElementById("home-map-page")?.textContent || "{}");
        if (Number.isFinite(meta.count) && meta.count > 0) return meta.count;
      } catch { /* ignore malformed script JSON */ }
      const liveText = root.querySelector("[data-home-map-live-count]")?.textContent || "";
      const parsed = parseInt(liveText, 10);
      return Number.isFinite(parsed) && parsed > 0 ? parsed : 0;
    }

    function ruPlaceNoun(n) {
      const abs = Math.abs(n) % 100;
      const mod = abs % 10;
      if (abs > 10 && abs < 20) return "мест";
      if (mod === 1) return "место";
      if (mod >= 2 && mod <= 4) return "места";
      return "мест";
    }

    const totalPlaces = readTotalPlaces();
    const LOADER_COPY = {
      az: [
        "Mappy Azərbaycan xəritəsini açır…",
        "Parkları, dərnəkləri və muzeyləri yoxlayırıq…",
        totalPlaces > 0 ? (totalPlaces + " məkanı bölgələr üzrə düzürük…") : "Məkanları bölgələr üzrə düzürük…",
        "Az qaldı, son pinləri yerləşdiririk…",
        "Budur! Ən maraqlı yerlər hazırdır",
      ],
      ru: [
        "Mappy разворачивает карту Азербайджана…",
        "Заглядываем в парки, секции и музеи…",
        totalPlaces > 0 ? ("Расставляем " + totalPlaces + " " + ruPlaceNoun(totalPlaces) + " по стране…") : "Расставляем места по стране…",
        "Секундочку, подтягиваем последние пины…",
        "Готово! Выбирайте, куда пойти сегодня",
      ],
      en: [
        "Mappy is unfolding the Azerbaijan map…",
        "Peeking into parks, clubs & museums…",
        totalPlaces > 0 ? ("Pinning " + totalPlaces + " " + (totalPlaces === 1 ? "place" : "places") + " across Azerbaijan…") : "Pinning places across Azerbaijan…",
        "Almost there, polishing the last pins…",
        "All set! Pick your next family spot",
      ],
    };
    const phrases = LOADER_COPY[lang] || LOADER_COPY.az;

    const previewImgSrc = previewSurface.querySelector("img")?.getAttribute("src") || "/static/img/baku-map-preview.webp";
    const azMapUrl = previewRoot.dataset.azMapUrl || previewImgSrc.replace(/baku-map-preview(?:\.[0-9a-f]+)?\.webp(\?.*)?$/, "azerbaijan-map-loader.svg");

    function renderAzPin(idx, x, y, color, iconKey) {
      const delay = ((idx % 4) * 0.35).toFixed(2) + "s";
      const innerIcon = (iconKey && CAT_ICONS[iconKey])
        ? '<circle cx="0" cy="-23.5" r="9.4" fill="#fcfcfc"/>' +
          '<g transform="translate(-7 -30.5) scale(0.58)" style="color:' + color + ';">' + CAT_ICONS[iconKey] + '</g>'
        : '<circle cx="0" cy="-23.5" r="4.8" fill="#eaf1dc"/>';
      const scaleAttr = (iconKey && CAT_ICONS[iconKey]) ? "1" : "0.84";
      return (
        '<g transform="translate(' + x + ' ' + y + ')">' +
          '<g class="kmfx-az-pin" data-kmfx-pin="' + idx + '" style="--kmfx-pin-delay:' + delay + ';">' +
            '<circle class="kmfx-az-pin-ring" cx="0" cy="0" r="7" fill="none" stroke="' + color + '" stroke-width="1.6" opacity="0"/>' +
            '<ellipse cx="0" cy="1" rx="7.5" ry="2.6" fill="rgba(13,73,36,0.22)"/>' +
            '<g class="kmfx-az-pin-body">' +
              '<g transform="scale(' + scaleAttr + ')">' +
                '<path d="M0 0 C-2.2 -7 -13 -14.8 -13 -23.5 A13 13 0 1 1 13 -23.5 C13 -14.8 2.2 -7 0 0 Z" fill="' + color + '" stroke="#fcfcfc" stroke-width="2.2" stroke-linejoin="round"/>' +
                innerIcon +
              '</g>' +
            '</g>' +
          '</g>' +
        '</g>'
      );
    }

    // 8 well-spaced Azerbaijan cities (exact dissolved-silhouette coordinates)
    const AZ_PINS_SVG = [
      renderAzPin(0, 426, 153, "#4caf50", null),       // Şamaxı
      renderAzPin(1, 416, 77,  "#136f38", "parks"),    // Quba
      renderAzPin(2, 363, 116, "#2e8b57", null),       // Qəbələ
      renderAzPin(3, 310, 95,  "#8c5a08", "museums"),  // Şəki
      renderAzPin(4, 246, 147, "#136f38", "sports"),   // Gəncə
      renderAzPin(5, 443, 347, "#136f38", "art"),      // Lənkəran
      renderAzPin(6, 277, 243, "#2e8b57", null),       // Şuşa
      renderAzPin(7, 172, 300, "#136f38", "parks"),    // Naxçıvan
    ].join("");

    const CITY_LABELS = {
      az: {baku: "Bakı", ganja: "Gəncə", quba: "Quba", sheki: "Şəki", lankaran: "Lənkəran", nakhchivan: "Naxçıvan", sea: "Xəzər dənizi"},
      ru: {baku: "Баку", ganja: "Гянджа", quba: "Губа", sheki: "Шеки", lankaran: "Лянкяран", nakhchivan: "Нахчыван", sea: "Каспий"},
      en: {baku: "Baku", ganja: "Ganja", quba: "Quba", sheki: "Sheki", lankaran: "Lankaran", nakhchivan: "Nakhchivan", sea: "Caspian Sea"},
    };
    const cl = CITY_LABELS[lang] || CITY_LABELS.az;

    const loader = document.createElement("div");
    loader.className = "kmfx-loader";
    loader.hidden = true;
    loader.setAttribute("aria-hidden", "true");
    loader.innerHTML =
      '<svg class="kmfx-loader-map" viewBox="0 0 720 480" preserveAspectRatio="xMidYMid meet">' +
        '<image href="' + azMapUrl + '" x="0" y="0" width="720" height="480" preserveAspectRatio="xMidYMid meet"/>' +
        '<path class="kmfx-caspian-wave" d="M568,54 Q612,122 606,194 T550,296 T558,406" fill="none" stroke="#7fb9c2" stroke-width="2" stroke-opacity="0.72"/>' +
        '<path class="kmfx-caspian-wave kmfx-caspian-wave--alt" d="M608,44 Q650,128 640,208 T588,306 T595,420" fill="none" stroke="#7fb9c2" stroke-width="1.5" stroke-opacity="0.5"/>' +
        '<!-- Animated travel routes radiating from Baku across Azerbaijan -->' +
        '<g aria-hidden="true">' +
          '<path class="kmfx-az-route" d="M523,176 Q480,112 416,77"/>' +
          '<path class="kmfx-az-route" d="M523,176 Q474,160 426,153 T363,116 T310,95 T246,147"/>' +
          '<path class="kmfx-az-route" d="M523,176 Q496,268 443,347"/>' +
          '<path class="kmfx-az-route" d="M523,176 Q390,210 277,243 T172,300"/>' +
        '</g>' +
        '<g>' +
          '<text class="kmfx-loader-city-label kmfx-loader-city-label--capital" x="546" y="182">' + cl.baku + '</text>' +
          '<text class="kmfx-loader-city-label" x="192" y="170">' + cl.ganja + '</text>' +
          '<text class="kmfx-loader-city-label" x="436" y="78">' + cl.quba + '</text>' +
          '<text class="kmfx-loader-city-label" x="260" y="95">' + cl.sheki + '</text>' +
          '<text class="kmfx-loader-city-label" x="462" y="356">' + cl.lankaran + '</text>' +
          '<text class="kmfx-loader-city-label" x="108" y="326">' + cl.nakhchivan + '</text>' +
          '<text class="kmfx-loader-sea-label" x="568" y="274">' + cl.sea + '</text>' +
        '</g>' +
        '<circle class="kmfx-svg-ripple" cx="523" cy="176" r="24" fill="rgba(168,213,155,0.22)" stroke="#136f38" stroke-width="2"/>' +
        '<circle class="kmfx-svg-ripple kmfx-svg-ripple--delayed" cx="523" cy="176" r="24" fill="rgba(168,213,155,0.18)" stroke="#136f38" stroke-width="2"/>' +
        AZ_PINS_SVG +
        '<g transform="translate(523 176)">' +
          '<g class="kmfx-svg-hero">' +
            '<ellipse cx="0" cy="2" rx="12" ry="4" fill="rgba(13,73,36,0.34)"/>' +
            '<g transform="translate(-21 -50)">' +
              '<svg width="42" height="50" viewBox="260 60 720 850">' +
                '<path fill="#136f38" stroke="#fcfcfc" stroke-width="28" stroke-linejoin="round" d="M909.1,265.5c25.2-56.6,1.7-122.5-55.6-148.1-48.6-21.7-103.7-4.7-135.5,36.8-4,5.3-11,7.4-17.3,5.3-33.8-11.2-63.8-16.5-93.8-16.3-30-.2-60,5.1-93.8,16.3-6.3,2.1-13.2,0-17.3-5.3-31.8-41.5-86.9-58.6-135.5-36.8-57.3,25.6-80.8,91.5-55.6,148.1,7.5,16.8,18.8,29.9,31.7,42.2,4.2,4,5.8,10.1,4.2,15.7-37.8,128.5,11,223,87.5,324.4l128.5,170.4c13.7,18.2,25.1,36.6,37,55.9,6.1,9.8,20.3,9.8,26.4,0,11.9-19.3,23.3-37.8,37-55.9l128.5-170.4c76.5-101.4,125.3-195.9,87.5-324.4-1.6-5.6,0-11.7,4.2-15.7,13-12.3,24.3-25.5,31.7-42.2Z"/>' +
                '<ellipse fill="#a8d59b" cx="606.9" cy="459.4" rx="107.5" ry="86"/>' +
                '<path fill="#0d4924" d="M652.8,473.8c-2.5,0-4.9,1.8-5.1,4.4-.5,5.4-3.1,10.3-7.3,13.4-4.6,3.4-10.5,4.5-15.9,3-7.5-2.1-12.4-8.7-12.3-16.4v-9.3c.1-2.2,1.1-4,3-5.2l4.4-2.7c7.2-4.4,17.3-14,21.1-21.9,3.7-7.6,3.2-16.9-4.3-21.9-5.3-3.5-11.5-4.1-17.8-4.1h-23.6c-6.3,0-12.5.6-17.8,4.1-7.5,5-8,14.3-4.3,21.9,3.8,7.8,13.9,17.5,21.1,21.9l4.4,2.7c1.9,1.1,2.8,3,2.8,5.2v9.3c.2,7.7-4.7,14.3-12.2,16.4-5.4,1.5-11.2.5-15.9-3-4.2-3.1-6.8-8-7.3-13.4-.2-2.6-2.6-4.4-5.1-4.4-3.3,0-5.6,2.5-5.4,5.8.5,6.6,3.4,12.6,7.9,17.4,7.8,8.1,19.6,11,30.2,7.3,5.7-2,9.4-5.3,13.2-9.8,3.8,4.5,7.5,7.8,13.2,9.8,10.6,3.7,22.4.8,30.2-7.3,4.5-4.7,7.5-10.8,7.9-17.4.2-3.2-2.1-5.8-5.4-5.8Z"/>' +
                '<path fill="#a8d59b" d="M808.2,155.4c-9.5-.2-18.9,1.6-27.6,5.3-9.1,4.3-22.4,11.5-20,22,1.3,4.6,5.9,8.5,9.9,11.6,25.6,17.7,48,39.4,68.2,62.9,6.8,6.9,13.9,8.8,20.5,1.3,10.3-12.6,14-31,11.8-47.1-3.9-31-31.5-55.7-62.6-56.1h-.2ZM404.8,155.4c-28.4.4-54.3,20.8-61.3,48.6-2.5,9.6-2.8,19.9-.9,29.7,3.1,14.9,14.7,42.3,32,24.1,20.2-23.5,42.4-45.4,68-63.1,4.1-3.1,8.7-7.1,9.9-11.7,2.5-10.5-10.8-17.8-19.9-22.2-8.7-3.8-18.2-5.7-27.8-5.5h-.2Z"/>' +
                '<path fill="#0d4924" d="M546.6,341.9v-.2c-5.8-17-22.6-28.4-40.5-30-2.3-.3-4.7-.4-7.1-.4-2.4,0-4.8.2-7.1.4-17.9,1.6-34.7,13-40.4,30v.2c-2.3,6.4-6.6,23.2.5,26.8,3,1.2,7.2-.9,10.2-2.5,3.1-1.7,6.3-3.4,9.6-4.8,8.5-3.5,17.9-5.1,27.2-5.2,9.3,0,18.8,1.7,27.2,5.2,3.3,1.3,6.5,3,9.6,4.8,3,1.6,7.2,3.8,10.2,2.5,7.1-3.6,2.9-20.4.6-26.8Z"/>' +
                '<path fill="#0d4924" d="M761.6,341.9v-.2c-5.8-17-22.6-28.4-40.5-30-2.3-.3-4.7-.4-7.1-.4-2.4,0-4.8.2-7.1.4-17.9,1.6-34.7,13-40.4,30v.2c-2.3,6.4-6.6,23.2.5,26.8,3,1.2,7.2-.9,10.2-2.5,3.1-1.7,6.3-3.4,9.6-4.8,8.5-3.5,17.9-5.1,27.2-5.2,9.3,0,18.8,1.7,27.2,5.2,3.3,1.3,6.5,3,9.6,4.8,3,1.6,7.2,3.8,10.2,2.5,7.1-3.6,2.9-20.4.6-26.8Z"/>' +
              '</svg>' +
            '</g>' +
          '</g>' +
        '</g>' +
      '</svg>' +
      '<div class="kmfx-loader-sheen"></div>' +
      '<div class="kmfx-loader-dock">' +
        '<div class="kmfx-loader-head">' +
          '<div class="kmfx-loader-phrase-wrap"><span class="kmfx-loader-phrase" data-kmfx-phrase></span></div>' +
          '<span class="kmfx-loader-badge">' +
            (totalPlaces > 0
              ? '<span class="kmfx-loader-ratio"><span data-kmfx-count>0</span><span class="kmfx-loader-total">/' + totalPlaces + '</span></span><span class="kmfx-loader-sep">·</span>'
              : '') +
            '<span data-kmfx-pct>14%</span>' +
          '</span>' +
        '</div>' +
        '<div class="kmfx-loader-track">' +
          '<div class="kmfx-loader-dashes"></div>' +
          '<div class="kmfx-loader-fill-clip"><div class="kmfx-loader-fill"></div></div>' +
          '<div class="kmfx-loader-station is-passed" data-kmfx-station="0" style="left:4%;"></div>' +
          '<div class="kmfx-loader-station" data-kmfx-station="1" style="left:36%;"></div>' +
          '<div class="kmfx-loader-station" data-kmfx-station="2" style="left:68%;"></div>' +
          '<div class="kmfx-loader-station" data-kmfx-station="3" style="left:97%;"></div>' +
          '<div class="kmfx-loader-runner">' + BRAND_BEAR_PIN_SVG + '</div>' +
        '</div>' +
      '</div>';

    previewSurface.append(loader);

    const phraseEl = loader.querySelector("[data-kmfx-phrase]");
    const countEl = loader.querySelector("[data-kmfx-count]");
    const pctEl = loader.querySelector("[data-kmfx-pct]");
    const srStatusEl = previewRoot.querySelector("[data-home-map-loading]");
    const stationEls = Array.from(loader.querySelectorAll("[data-kmfx-station]"));
    const pinEls = Array.from(loader.querySelectorAll("[data-kmfx-pin]"));

    const STATION_AT = [0.04, 0.36, 0.68, 0.96];
    const PIN_AT = [0.18, 0.28, 0.38, 0.48, 0.58, 0.68, 0.78, 0.88];

    let activePhraseIdx = -1;
    let currentProgress = 0.14;
    let shownCount = 0;
    let countRaf = null;
    let timers = [];
    let creepInterval = null;
    let started = false;
    let finished = false;

    function stopTimers() {
      timers.forEach((id) => window.clearTimeout(id));
      timers = [];
      if (creepInterval) {
        window.clearInterval(creepInterval);
        creepInterval = null;
      }
      if (countRaf) {
        window.cancelAnimationFrame(countRaf);
        countRaf = null;
      }
    }

    function animateLoaderCount(target, duration) {
      if (!countEl || totalPlaces <= 0) return;
      const clampedTarget = Math.max(shownCount, Math.min(totalPlaces, Math.round(target)));
      if (reduced.matches || duration <= 0 || typeof window.requestAnimationFrame !== "function") {
        shownCount = clampedTarget;
        countEl.textContent = String(shownCount);
        return;
      }
      if (countRaf) window.cancelAnimationFrame(countRaf);
      const from = shownCount;
      const start = performance.now();
      const tick = (now) => {
        const t = Math.min(1, (now - start) / duration);
        const eased = 1 - Math.pow(1 - t, 3);
        shownCount = Math.round(from + (clampedTarget - from) * eased);
        countEl.textContent = String(shownCount);
        if (t < 1) countRaf = window.requestAnimationFrame(tick);
      };
      countRaf = window.requestAnimationFrame(tick);
    }

    function setPhrase(idx, instant) {
      if (idx === activePhraseIdx || !phraseEl) return;
      activePhraseIdx = idx;
      const nextText = phrases[idx] || phrases[0];
      if (srStatusEl && started && !previewRoot.dataset.mapUnavailable && !previewRoot.classList.contains("is-live")) {
        srStatusEl.textContent = nextText;
      }
      if (instant || reduced.matches) {
        phraseEl.classList.remove("is-switching");
        phraseEl.textContent = nextText;
        return;
      }
      phraseEl.classList.add("is-switching");
      timers.push(window.setTimeout(() => {
        phraseEl.textContent = nextText;
        phraseEl.classList.remove("is-switching");
      }, 145));
    }

    function applyProgress(progress, phraseIdx, instant) {
      if (finished) return;
      currentProgress = Math.max(currentProgress, Math.min(1, progress));
      const pct = Math.round(currentProgress * 100);
      loader.style.setProperty("--kmfx-progress", currentProgress.toFixed(3));
      loader.style.setProperty("--kmfx-runner-x", Math.min(97, Math.max(6, pct)) + "%");
      if (pctEl) pctEl.textContent = pct + "%";

      stationEls.forEach((el, idx) => {
        el.classList.toggle("is-passed", currentProgress >= STATION_AT[idx]);
      });
      pinEls.forEach((el, idx) => {
        el.classList.toggle("is-on", currentProgress >= PIN_AT[idx]);
      });

      if (typeof phraseIdx === "number") {
        setPhrase(phraseIdx, Boolean(instant));
      }
      if (totalPlaces > 0) {
        animateLoaderCount(totalPlaces * currentProgress, instant ? 0 : 520);
      }
    }

    function beginActiveSequence() {
      if (started || finished) return;
      started = true;
      loader.hidden = false;
      previewRoot.classList.add("kmfx-loader-ready");
      applyProgress(0.24, 0, activePhraseIdx === 0);

      timers.push(window.setTimeout(() => {
        if (!finished && currentProgress < 0.52) applyProgress(0.52, 1, false);
      }, 720));

      timers.push(window.setTimeout(() => {
        if (!finished && currentProgress < 0.76) applyProgress(0.76, 2, false);
      }, 1580));

      timers.push(window.setTimeout(() => {
        if (!finished) applyProgress(0.92, 3, false);
      }, 2900));

      creepInterval = window.setInterval(() => {
        if (finished || currentProgress >= 0.94) return;
        applyProgress(Math.min(0.94, currentProgress + 0.015));
      }, 420);
    }

    function handleStage(stage) {
      if (finished) return;
      if (!started) beginActiveSequence();
      if (stage === "cluster") {
        applyProgress(0.56, Math.max(activePhraseIdx, 1), false);
      } else if (stage === "tiles") {
        applyProgress(0.84, Math.max(activePhraseIdx, 2), false);
      }
    }

    function finishLoader(isUnavailable) {
      if (finished) return;
      stopTimers();
      if (isUnavailable) {
        finished = true;
        loader.hidden = true;
        return;
      }
      applyProgress(1, 4, false);
      finished = true;
      window.setTimeout(() => {
        loader.hidden = true;
      }, 360);
    }

    // Set initial welcoming state before IntersectionObserver fires
    phraseEl.textContent = phrases[0];
    activePhraseIdx = 0;
    loader.style.setProperty("--kmfx-progress", "0.14");
    loader.style.setProperty("--kmfx-runner-x", "14%");

    if (previewRoot.dataset.mapUnavailable) {
      finishLoader(true);
      return;
    }
    if (previewRoot.dataset.kmLoadStage) {
      handleStage(previewRoot.dataset.kmLoadStage);
    }
    if (mapEl?.__kidsMapMounted) {
      handleStage("tiles");
    }

    previewRoot.addEventListener("kidsmap:map-load-stage", (event) => {
      const stage = event.detail?.stage;
      if (stage) handleStage(stage);
    });
    mapEl?.addEventListener("kidsmap:map-mounted", () => handleStage("tiles"));

    if (typeof MutationObserver === "function") {
      const obs = new MutationObserver(() => {
        if (previewRoot.dataset.mapUnavailable) {
          obs.disconnect();
          finishLoader(true);
        } else if (previewRoot.classList.contains("is-live")) {
          obs.disconnect();
          finishLoader(false);
        } else if (previewRoot.dataset.kmLoadStage) {
          handleStage(previewRoot.dataset.kmLoadStage);
        }
      });
      obs.observe(previewRoot, {
        attributes: true,
        attributeFilter: ["class", "data-map-unavailable", "data-km-load-stage"],
      });
    }
  })();

  /* ── 2. Count-up for the live counter ─────────────────────────────── */
  const counters = Array.from(root.querySelectorAll("[data-home-map-live-count]"));
  const tween = new WeakMap();
  function runCount(el, from, to, duration) {
    if (reduced.matches || from === to || !Number.isFinite(from) || !Number.isFinite(to)) {
      el.dataset.kmfxValue = String(to);
      el.textContent = String(to);
      return;
    }
    const start = performance.now();
    const token = {};
    tween.set(el, token);
    const step = (now) => {
      if (tween.get(el) !== token) return;
      const t = Math.min(1, (now - start) / duration);
      const eased = t === 1 ? 1 : 1 - Math.pow(2, -10 * t);
      const value = Math.round(from + (to - from) * eased);
      el.dataset.kmfxValue = String(value);
      el.textContent = String(value);
      if (t < 1) window.requestAnimationFrame(step);
    };
    window.requestAnimationFrame(step);
    const pill = el.closest(".home-map-live-pill");
    if (pill) { pill.classList.remove("kmfx-bump"); void pill.offsetWidth; pill.classList.add("kmfx-bump"); }
  }
  function countUpInitial() {
    counters.forEach((el) => {
      const target = parseInt(el.textContent, 10);
      if (Number.isFinite(target)) runCount(el, 0, target, 1300);
    });
  }
  if (typeof MutationObserver === "function") {
    counters.forEach((el) => {
      new MutationObserver(() => {
        const shown = el.textContent.trim();
        if (shown === el.dataset.kmfxValue) return; // our own frame
        const next = parseInt(shown, 10);
        const previous = parseInt(el.dataset.kmfxValue || "0", 10);
        if (Number.isFinite(next)) runCount(el, previous, next, 650);
      }).observe(el, {childList: true, characterData: true, subtree: true});
    });
  }

  /* ── 3. Staggered result cards ────────────────────────────────────── */
  let renderedIds = new Set();
  function rowId(row) { return row.querySelector("[data-home-map-member-id]")?.dataset.homeMapMemberId || ""; }
  function decorateRows() {
    if (!list) return;
    const rows = Array.from(list.children);
    const nextIds = new Set();
    let n = 0;
    rows.forEach((row) => {
      const id = rowId(row);
      nextIds.add(id);
      if (row.dataset.kmfxCard) return;
      row.dataset.kmfxCard = "1";
      if (!renderedIds.has(id) && !reduced.matches) {
        row.style.setProperty("--kmfx-card", String(Math.min(n++, 9)));
        row.classList.add("kmfx-card-in");
        row.addEventListener("animationend", () => row.classList.remove("kmfx-card-in"), {once: true});
      }
    });
    renderedIds = nextIds;
  }
  if (list && typeof MutationObserver === "function") {
    new MutationObserver(decorateRows).observe(list, {childList: true});
    decorateRows();
  }

  // Pointer spotlight on cards (desktop only, one listener for the list).
  if (list) {
    list.addEventListener("pointermove", (event) => {
      if (!finePointer.matches) return;
      const card = event.target.closest?.(".home-explorer-card");
      if (!card) return;
      const box = card.getBoundingClientRect();
      card.style.setProperty("--kmfx-mx", (event.clientX - box.left) + "px");
      card.style.setProperty("--kmfx-my", (event.clientY - box.top) + "px");
    }, {passive: true});
  }

  /* ── 4. Mobile panels: animate the view that becomes visible ──────── */
  root.querySelectorAll("[data-home-explorer-list], [data-home-explorer-map]").forEach((panel) => {
    if (typeof MutationObserver !== "function") return;
    new MutationObserver(() => {
      if (panel.hidden || reduced.matches) return;
      panel.classList.remove("kmfx-panel-in"); void panel.offsetWidth; panel.classList.add("kmfx-panel-in");
    }).observe(panel, {attributes: true, attributeFilter: ["hidden"]});
    panel.addEventListener("animationend", (e) => { if (e.target === panel) panel.classList.remove("kmfx-panel-in"); });
  });

  /* ── 5. Full-screen explorer ──────────────────────────────────────── */
  if (!workspace || !container) return;

  const dialog = document.createElement("dialog");
  if (typeof dialog.showModal !== "function") return;
  dialog.id = "home-map-fullscreen";
  dialog.className = "kmfx-fullscreen";
  dialog.setAttribute("aria-labelledby", "home-map-heading");
  workspace.after(dialog);

  const expandBtn = document.createElement("button");
  expandBtn.type = "button";
  expandBtn.className = "kmfx-expand";
  expandBtn.setAttribute("aria-label", expandLabel);
  expandBtn.setAttribute("aria-haspopup", "dialog");
  expandBtn.setAttribute("aria-controls", dialog.id);
  expandBtn.setAttribute("aria-expanded", "false");
  expandBtn.innerHTML = icon.expand + '<span class="kmfx-expand-text"></span>';
  expandBtn.querySelector(".kmfx-expand-text").textContent = expandLabel;
  container.append(expandBtn);

  const bar = document.createElement("div");
  bar.className = "kmfx-bar";
  const heading = root.querySelector(".home-map-head h2")?.textContent.trim() || "";
  bar.innerHTML =
    '<div class="kmfx-bar-title"><span class="kmfx-bar-dot" aria-hidden="true"></span><strong></strong><span class="kmfx-bar-count"></span></div>' +
    '<div class="kmfx-bar-switch" role="group"><button type="button" data-kmfx-view="map"></button><button type="button" data-kmfx-view="list"></button></div>' +
    '<button type="button" class="kmfx-close"></button>';
  bar.querySelector("strong").textContent = heading;
  bar.querySelector('[data-kmfx-view="map"]').textContent = tabs.find((t) => t.dataset.homeExplorerTab === "map")?.textContent.trim() || "";
  bar.querySelector('[data-kmfx-view="list"]').textContent = tabs.find((t) => t.dataset.homeExplorerTab === "list")?.textContent.trim() || "";
  const closeBtn = bar.querySelector(".kmfx-close");
  closeBtn.innerHTML = icon.close + '<span></span>';
  closeBtn.querySelector("span").textContent = closeLabel;
  closeBtn.setAttribute("aria-label", closeLabel);
  workspace.prepend(bar);

  const barCount = bar.querySelector(".kmfx-bar-count");
  function syncBar() {
    const counter = counters[0];
    const pillText = root.querySelector(".home-map-live-text")?.textContent.trim() || "";
    if (counter) barCount.textContent = (counter.dataset.kmfxValue || counter.textContent.trim()) + " " + pillText;
    const view = root.dataset.explorerView || "map";
    bar.querySelectorAll("[data-kmfx-view]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.kmfxView === view)));
  }
  bar.querySelectorAll("[data-kmfx-view]").forEach((b) => {
    b.addEventListener("click", () => {
      tabs.find((t) => t.dataset.homeExplorerTab === b.dataset.kmfxView)?.click();
      syncBar();
    });
  });
  if (typeof MutationObserver === "function") {
    new MutationObserver(syncBar).observe(root, {attributes: true, attributeFilter: ["data-explorer-view"]});
  }

  const placeholder = document.createElement("div");
  placeholder.setAttribute("aria-hidden", "true");
  let returning = false;

  function googleMap() { return mapEl && mapEl.__kidsMapGoogle; }
  function nudgeMap() {
    mapEl?.dispatchEvent(new Event("kidsmap:home-map-visible"));
  }

  function open() {
    if (dialog.open) return;
    placeholder.style.height = workspace.offsetHeight + "px";
    workspace.replaceWith(placeholder);
    closeBtn.autofocus = true;
    dialog.append(workspace);
    root.classList.add("kmfx-expanded");
    document.documentElement.classList.add("kmfx-lock");
    expandBtn.setAttribute("aria-expanded", "true");
    syncBar();
    dialog.showModal();
    googleMap()?.setOptions?.({gestureHandling: "greedy"});
    nudgeMap();
    if (!history.state?.kmfxMap) {
      try { history.pushState({...history.state, kmfxMap: true}, ""); } catch (e) { /* Back remains available to the browser. */ }
    }
  }

  function close(fromHistory) {
    if (!dialog.open) return;
    if (!fromHistory && history.state?.kmfxMap) {
      if (!returning) {
        returning = true;
        history.back();
      }
      return;
    }
    returning = false;
    dialog.close();
    closeBtn.autofocus = false;
    placeholder.replaceWith(workspace);
    root.classList.remove("kmfx-expanded");
    document.documentElement.classList.remove("kmfx-lock");
    expandBtn.setAttribute("aria-expanded", "false");
    googleMap()?.setOptions?.({gestureHandling: "cooperative"});
    nudgeMap();
    // A history entry with a fragment can move focus to its target after popstate.
    window.requestAnimationFrame(() => {
      if (dialog.open) return;
      const visibleControl = expandBtn.getClientRects().length
        ? expandBtn : tabs.find((tab) => tab.getAttribute("aria-selected") === "true");
      visibleControl?.focus({preventScroll: true});
    });
  }

  expandBtn.addEventListener("click", (event) => { event.stopPropagation(); open(); });
  closeBtn.addEventListener("click", () => close(false));
  window.addEventListener("popstate", () => close(true));
  dialog.addEventListener("cancel", (event) => {
    event.preventDefault();
    close(false);
  });
})();
