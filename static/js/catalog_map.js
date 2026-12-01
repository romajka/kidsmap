(function () {
  let catalogMapState = null;
  let catalogMapDocumentListenersBound = false;
  let catalogMapStylesRequested = false;
  let catalogMapStylesReady = false;
  let catalogGoogleSdkScript = null;
  let catalogGoogleSdkFailed = false;
  const MOBILE_MEDIA_QUERY = "(max-width: 767px)";
  const LEAFLET_DEFAULTS = {
    cssHref: "https://unpkg.com/leaflet@1.9.4/dist/leaflet.css",
    cssIntegrity: "sha256-p4NxAoJBhIIN+hmNHrzRCf9tD/miZyoHS5obTRR9BMY=",
    jsHref: "https://unpkg.com/leaflet@1.9.4/dist/leaflet.js",
    jsIntegrity: "sha256-20nQCchB9co0qIjJZRGuk2/Z9VM+kNiyxNV1lvTlZBo=",
  };
  const CATEGORY_SVGS = {
    CAMP: '<path d="M19 21 10 4 1 21"></path><path d="M1 21h22"></path><path d="m14 21-4-8-4 8"></path>',
    camp: '<path d="M19 21 10 4 1 21"></path><path d="M1 21h22"></path><path d="m14 21-4-8-4 8"></path>',
    SPRT: '<path d="M6 9H4.5a2.5 2.5 0 0 1 0-5H6"></path><path d="M18 9h1.5a2.5 2.5 0 0 0 0-5H18"></path><path d="M4 22h16"></path><path d="M10 14.66V17c0 .55-.47.98-.97 1.21C7.85 18.75 7 20.24 7 22"></path><path d="M14 14.66V17c0 .55.47.98.97 1.21C16.15 18.75 17 20.24 17 22"></path><path d="M18 2H6v7c0 6 4 9 6 9s6-3 6-9V2Z"></path>',
    sprt: '<path d="M6 9H4.5a2.5 2.5 0 0 1 0-5H6"></path><path d="M18 9h1.5a2.5 2.5 0 0 0 0-5H18"></path><path d="M4 22h16"></path><path d="M10 14.66V17c0 .55-.47.98-.97 1.21C7.85 18.75 7 20.24 7 22"></path><path d="M14 14.66V17c0 .55.47.98.97 1.21C16.15 18.75 17 20.24 17 22"></path><path d="M18 2H6v7c0 6 4 9 6 9s6-3 6-9V2Z"></path>',
    MUS: '<path d="M9 18V5l12-2v13"></path><circle cx="6" cy="18" r="3"></circle><circle cx="18" cy="16" r="3"></circle>',
    mus: '<path d="M9 18V5l12-2v13"></path><circle cx="6" cy="18" r="3"></circle><circle cx="18" cy="16" r="3"></circle>',
    TECH: '<rect x="2" y="3" width="20" height="14" rx="2" ry="2"></rect><line x1="8" y1="21" x2="16" y2="21"></line><line x1="12" y1="17" x2="12" y2="21"></line>',
    tech: '<rect x="2" y="3" width="20" height="14" rx="2" ry="2"></rect><line x1="8" y1="21" x2="16" y2="21"></line><line x1="12" y1="17" x2="12" y2="21"></line>',
    EDU: '<path d="M4 19.5v-15A2.5 2.5 0 0 1 6.5 2H20v20H6.5a2.5 2.5 0 0 1 0-5H20"></path>',
    edu: '<path d="M4 19.5v-15A2.5 2.5 0 0 1 6.5 2H20v20H6.5a2.5 2.5 0 0 1 0-5H20"></path>',
    ART: '<circle cx="13.5" cy="6.5" r=".5"></circle><circle cx="17.5" cy="10.5" r=".5"></circle><circle cx="8.5" cy="7.5" r=".5"></circle><circle cx="6.5" cy="12.5" r=".5"></circle><path d="M12 2C6.5 2 2 6.5 2 12s4.5 10 10 10c.926 0 1.648-.746 1.648-1.688 0-.437-.18-.835-.437-1.125-.29-.289-.438-.652-.438-1.125a1.64 1.64 0 0 1 1.668-1.668h1.996c3.051 0 5.555-2.503 5.555-5.554C21.965 6.012 17.461 2 12 2z"></path>',
    art: '<circle cx="13.5" cy="6.5" r=".5"></circle><circle cx="17.5" cy="10.5" r=".5"></circle><circle cx="8.5" cy="7.5" r=".5"></circle><circle cx="6.5" cy="12.5" r=".5"></circle><path d="M12 2C6.5 2 2 6.5 2 12s4.5 10 10 10c.926 0 1.648-.746 1.648-1.688 0-.437-.18-.835-.437-1.125-.29-.289-.438-.652-.438-1.125a1.64 1.64 0 0 1 1.668-1.668h1.996c3.051 0 5.555-2.503 5.555-5.554C21.965 6.012 17.461 2 12 2z"></path>',
    FUN: '<rect x="2" y="6" width="20" height="12" rx="2"></rect><path d="M6 12h4"></path><path d="M8 10v4"></path><circle cx="15" cy="13" r="1"></circle><circle cx="18" cy="11" r="1"></circle>',
    fun: '<rect x="2" y="6" width="20" height="12" rx="2"></rect><path d="M6 12h4"></path><path d="M8 10v4"></path><circle cx="15" cy="13" r="1"></circle><circle cx="18" cy="11" r="1"></circle>',
    'early-development': '<path d="M12 22V12"></path><path d="M12 12C12 12 10 6 5 6C5 6 4 10 12 12Z"></path><path d="M12 16C12 16 15 10 19 10C19 10 20 14 12 16Z"></path>',
    DANCE: '<circle cx="12" cy="4" r="2" /><path d="M6 10c2-3 4-4 6-4s4 1 6 4" /><path d="M12 8c-3 4-5 7-6 11h12c-1-4-3-7-6-11z" /><path d="M10 19v3" /><path d="M14 19v3" />',
    dance: '<circle cx="12" cy="4" r="2" /><path d="M6 10c2-3 4-4 6-4s4 1 6 4" /><path d="M12 8c-3 4-5 7-6 11h12c-1-4-3-7-6-11z" /><path d="M10 19v3" /><path d="M14 19v3" />',
    'intellect-skills': '<path d="M20 7H17.8486C17.3511 7 17 6.49751 17 6C17 4.34315 15.6569 3 14 3C12.3431 3 11 4.34315 11 6C11 6.49751 10.6488 7 10.1513 7H8C7.44771 7 7 7.44772 7 8V10.1513C7 10.6488 6.49751 11 6 11C4.34315 11 3 12.3431 3 14C3 15.6569 4.34315 17 6 17C6.49751 17 7 17.3511 7 17.8486V20C7 20.5523 7.44771 21 8 21L20 21C20.5523 21 21 20.5523 21 20V17.8486C21 17.3511 20.4975 17 20 17C18.3431 17 17 15.6569 17 14C17 12.3431 18.3431 11 20 11C20.4975 11 21 10.6488 21 10.1513L21 8C21 7.44772 20.5523 7 20 7Z"/>',
    'parks-playgrounds': '<path d="M10 22v-6.5M18 22v-5M10 15.5a4.5 4.5 0 1 1 0-9 4.5 4.5 0 0 1 0 9Z" /><path d="M18 17a3.5 3.5 0 1 1 0-7 3.5 3.5 0 0 1 0 7Z" />,',
    PARK: '<path d="M10 22v-6.5M18 22v-5M10 15.5a4.5 4.5 0 1 1 0-9 4.5 4.5 0 0 1 0 9Z" /><path d="M18 17a3.5 3.5 0 1 1 0-7 3.5 3.5 0 0 1 0 7Z" />',
    park: '<path d="M10 22v-6.5M18 22v-5M10 15.5a4.5 4.5 0 1 1 0-9 4.5 4.5 0 0 1 0 9Z" /><path d="M18 17a3.5 3.5 0 1 1 0-7 3.5 3.5 0 0 1 0 7Z" />',
    BEACH: '<path d="M4 11c1.8-3.7 5.1-6 8-6s6.2 2.3 8 6" /><path d="M12 5v14" /><path d="M8 11c.8-2.3 2.2-4.2 4-6 1.8 1.8 3.2 3.7 4 6" /><path d="M4 18c1.4-1 2.8-.5 4 0s2.6 1 4 0 2.8-1 4 0 2.6 1 4 0" />',
    beach: '<path d="M4 11c1.8-3.7 5.1-6 8-6s6.2 2.3 8 6" /><path d="M12 5v14" /><path d="M8 11c.8-2.3 2.2-4.2 4-6 1.8 1.8 3.2 3.7 4 6" /><path d="M4 18c1.4-1 2.8-.5 4 0s2.6 1 4 0 2.8-1 4 0 2.6 1 4 0" />',
    'water-leisure': '<path d="M4 17V3h3"></path><path d="M4 7h3M4 11h3M4 15h3"></path><path d="M7 3c1.5 0 3 .5 4 2l4 6c1 1.5 2.5 2.5 4.5 2.5h2.5"></path><path d="M2 20c1.5-1 3.5-1 5 0s3.5 1 5 0s3.5-1 5 0s3.5 1 5 0"></path>',
    WATERPARK: '<path d="M4 17V3h3"></path><path d="M4 7h3M4 11h3M4 15h3"></path><path d="M7 3c1.5 0 3 .5 4 2l4 6c1 1.5 2.5 2.5 4.5 2.5h2.5"></path><path d="M2 20c1.5-1 3.5-1 5 0s3.5 1 5 0s3.5-1 5 0s3.5 1 5 0"></path>',
    waterpark: '<path d="M4 17V3h3"></path><path d="M4 7h3M4 11h3M4 15h3"></path><path d="M7 3c1.5 0 3 .5 4 2l4 6c1 1.5 2.5 2.5 4.5 2.5h2.5"></path><path d="M2 20c1.5-1 3.5-1 5 0s3.5 1 5 0s3.5-1 5 0s3.5 1 5 0"></path>',
    ZOO: '<path d="M12 12.5c-3 0-5.5 1.8-5.5 4 0 1.8 2 3.5 5.5 3.5s5.5-1.7 5.5-3.5c0-2.2-2.5-4-5.5-4Z"></path><circle cx="6.5" cy="10" r="1.8"></circle><circle cx="10" cy="6.5" r="1.8"></circle><circle cx="14" cy="6.5" r="1.8"></circle><circle cx="17.5" cy="10" r="1.8"></circle>',
    zoo: '<path d="M12 12.5c-3 0-5.5 1.8-5.5 4 0 1.8 2 3.5 5.5 3.5s5.5-1.7 5.5-3.5c0-2.2-2.5-4-5.5-4Z"></path><circle cx="6.5" cy="10" r="1.8"></circle><circle cx="10" cy="6.5" r="1.8"></circle><circle cx="14" cy="6.5" r="1.8"></circle><circle cx="17.5" cy="10" r="1.8"></circle>',
    'museums-culture': '<path d="m3 9 9-5 9 5" /><path d="M5 10h14M4 20h16M6.5 10v7M10.2 10v7M13.8 10v7M17.5 10v7" /><path d="M3 22h18" />',
    'theater-stage': '<path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3Z" /><path d="M19 10v2a7 7 0 0 1-14 0v-2" /><line x1="12" x2="12" y1="19" y2="22" />',
    'development-support': '<path d="M19 14c1.49-1.46 3-3.21 3-5.5A5.5 5.5 0 0 0 16.5 3c-1.76 0-3 .5-4.5 2-1.5-1.5-2.74-2-4.5-2A5.5 5.5 0 0 0 2 8.5c0 2.3 1.5 4.05 3 5.5l7 7Z" />',
    'excursions-tours': '<circle cx="12" cy="12" r="10" /><polygon points="16.24 7.76 14.12 14.12 7.76 16.24 9.88 9.88 16.24 7.76" />'
  };

  function categoryIconDataUrl(place, color) {
    const source = place && place.category_icon_svg;
    if (!source) return "";
    const coloredSource = String(source).replace(/currentColor/g, color || "#6B7280");
    return "data:image/svg+xml;charset=UTF-8," + encodeURIComponent(coloredSource);
  }

  function buildMarkerGlyph(place, colorText) {
    const iconDataUrl = categoryIconDataUrl(place, colorText);
    if (iconDataUrl) {
      return '<image href="' + iconDataUrl + '" x="11" y="10" width="16" height="16" />';
    }
    const categoryCode = place && place.category_code;
    const normalizedCode = String(categoryCode || '').toLowerCase();
    const iconSvgContent = CATEGORY_SVGS[categoryCode] || CATEGORY_SVGS[normalizedCode] || '<circle cx="12" cy="12" r="10"/><polygon points="16.24 7.76 14.12 14.12 7.76 16.24 9.88 9.88 16.24 7.76"/>';
    return (
      '<g transform="translate(11, 10) scale(0.667)">' +
      '<svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="' + colorText + '" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">' +
      iconSvgContent +
      "</svg>" +
      "</g>"
    );
  }

  function buildDynamicMarkerSvg(place) {
    const bg = (place && place.category_color_bg) || "#F3F4F6";
    const text = (place && place.category_color_text) || "#6B7280";

    return '<svg xmlns="http://www.w3.org/2000/svg" width="38" height="48" viewBox="0 0 38 48" fill="none">' +
      '<path d="M19 47C13.5 39 3 31 3 18C3 8.5 10 1 19 1C28 1 35 8.5 35 18C35 31 24.5 39 19 47Z" fill="' + text + '" stroke="white" stroke-width="2.2"/>' +
      '<circle cx="19" cy="18" r="11" fill="white" />' +
      buildMarkerGlyph(place, text) +
      '</svg>';
  }

  function buildMarkerIcon(place) {
    const svg = buildDynamicMarkerSvg(place);
    const pin = window.KidsMapPins ? window.KidsMapPins.PIN : {width: 38, height: 48, anchorX: 19, anchorY: 48};
    return {
      url: "data:image/svg+xml;charset=UTF-8," + encodeURIComponent(svg),
      scaledSize: new google.maps.Size(pin.width, pin.height),
      anchor: new google.maps.Point(pin.anchorX, pin.anchorY),
    };
  }

  function buildGoogleClusterSvg(count) {
    return '<svg xmlns="http://www.w3.org/2000/svg" width="54" height="54" viewBox="0 0 54 54" fill="none">' +
      '<circle cx="27" cy="27" r="27" fill="rgba(17, 117, 67, 0.10)"/>' +
      '<circle cx="27" cy="27" r="25" fill="rgba(17, 117, 67, 0.18)"/>' +
      '<circle cx="27" cy="27" r="19" fill="#087443" stroke="white" stroke-width="3"/>' +
      '<text x="27" y="27" text-anchor="middle" dominant-baseline="central" fill="white" font-family="-apple-system, BlinkMacSystemFont, Segoe UI, Roboto, Helvetica, Arial, sans-serif" font-size="15px" font-weight="800">' + count + '</text>' +
      '</svg>';
  }

  function escapeHtml(value) {
    return String(value || "").replace(/[&<>"']/g, function (char) {
      return {
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#39;",
      }[char];
    });
  }

  function loadStylesheet(href, integrity, anchor) {
    return new Promise(function (resolve, reject) {
      const existing = document.querySelector('link[rel="stylesheet"][href="' + href + '"]');
      if (existing) {
        if (existing.dataset.kmLoaded === "1") {
          resolve(existing);
          return;
        }
        existing.addEventListener("load", function () {
          existing.dataset.kmLoaded = "1";
          resolve(existing);
        }, { once: true });
        existing.addEventListener("error", function () {
          reject(new Error("Failed to load stylesheet: " + href));
        }, { once: true });
        return;
      }

      const link = document.createElement("link");
      link.rel = "stylesheet";
      link.href = href;
      if (integrity) {
        link.integrity = integrity;
        link.crossOrigin = "anonymous";
      }
      link.addEventListener("load", function () {
        link.dataset.kmLoaded = "1";
        resolve(link);
      }, { once: true });
      link.addEventListener("error", function () {
        reject(new Error("Failed to load stylesheet: " + href));
      }, { once: true });
      if (anchor) anchor.after(link);
      else document.head.appendChild(link);
    });
  }

  function ensureCatalogMapStyles() {
    if (catalogMapStylesReady) return true;
    const anchor = document.querySelector("template[data-catalog-map-styles]");
    const href = anchor?.content.querySelector('link[rel="stylesheet"]')?.getAttribute("href");
    if (!href) return true;
    if (!catalogMapStylesRequested) {
      catalogMapStylesRequested = true;
      const resume = function () {
        catalogMapStylesReady = true;
        if (catalogMapState && !catalogMapState.panel.hidden) ensureCatalogMapInitialized();
      };
      const styles = window.KidsMapLoadDeferredStyle?.(anchor) || loadStylesheet(href, null, anchor);
      styles.then(resume, resume);
    }
    return false;
  }

  function loadScript(href, integrity) {
    return new Promise(function (resolve, reject) {
      const existing = document.querySelector('script[src="' + href + '"]');
      if (existing) {
        if (existing.dataset.kmLoaded === "1") {
          resolve(existing);
          return;
        }
        existing.addEventListener("load", function () {
          existing.dataset.kmLoaded = "1";
          resolve(existing);
        }, { once: true });
        existing.addEventListener("error", function () {
          reject(new Error("Failed to load script: " + href));
        }, { once: true });
        return;
      }

      const script = document.createElement("script");
      script.src = href;
      if (integrity) {
        script.integrity = integrity;
        script.crossOrigin = "anonymous";
      }
      script.addEventListener("load", function () {
        script.dataset.kmLoaded = "1";
        resolve(script);
      }, { once: true });
      script.addEventListener("error", function () {
        reject(new Error("Failed to load script: " + href));
      }, { once: true });
      document.head.appendChild(script);
    });
  }

  function hasValidCoordinates(place) {
    return (
      place &&
      Number.isFinite(place.lat) &&
      Number.isFinite(place.lng) &&
      place.lat >= -90 &&
      place.lat <= 90 &&
      place.lng >= -180 &&
      place.lng <= 180 &&
      !(Math.abs(place.lat) < 0.001 && Math.abs(place.lng) < 0.001)
    );
  }

  function isMobileViewport() {
    return window.matchMedia(MOBILE_MEDIA_QUERY).matches;
  }

  function formatRating(place, noRatingLabel) {
    const rating = Number(place.rating);
    const reviewsCount = Number(place.reviews_count || 0);
    if (!Number.isFinite(rating) || rating <= 0 || reviewsCount <= 0) {
      return {
        isEmpty: true,
        text: noRatingLabel,
      };
    }

    return {
      isEmpty: false,
      text: rating.toFixed(1) + " (" + reviewsCount + ")",
    };
  }

  function getAddressText(place, noAddressLabel) {
    return place.address || place.location || noAddressLabel;
  }

  function getRouteUrl(place) {
    if (!hasValidCoordinates(place)) return "";
    return "https://www.google.com/maps/dir/?api=1&destination=" + encodeURIComponent(place.lat + "," + place.lng);
  }


  function renderActionButton(options) {
    const classes = ["catalog-map-card-action", options.kind ? "is-" + options.kind : ""];
    if (options.iconOnly) {
      classes.push("is-icon-only");
    }

    const attrs = [];
    if (options.href) {
      attrs.push('href="' + escapeHtml(options.href) + '"');
    }
    if (options.targetBlank) {
      attrs.push('target="_blank" rel="noopener"');
    }
    if (options.disabled) {
      attrs.push('aria-disabled="true" tabindex="-1"');
    }
    if (options.ariaLabel) {
      attrs.push('aria-label="' + escapeHtml(options.ariaLabel) + '"');
    }

    const tagName = options.href && !options.disabled ? "a" : "span";
    return (
      "<" +
      tagName +
      ' class="' +
      classes.join(" ") +
      (options.disabled ? " is-disabled" : "") +
      '" ' +
      attrs.join(" ") +
      ">" +
      (options.icon || "") +
      (options.label ? '<span class="catalog-map-card-action-label">' + escapeHtml(options.label) + "</span>" : "") +
      "</" +
      tagName +
      ">"
    );
  }

  function renderMapCard(point, labels, isMobile) {
    const members = point.members || [point];
    const close = '<button type="button" class="catalog-map-card-close" data-map-card-close aria-label="' + escapeHtml(labels.closeLabel) + '">×</button>';
    return '<div class="catalog-map-venue" role="region" aria-label="' + escapeHtml(members.map(member => member.name).join(', ')) + '">' + close +
      '<ul class="catalog-map-members">' + members.map(member => '<li>' + renderMemberCard(member, labels, false) + '</li>').join('') + '</ul></div>';
  }

  function renderMemberCard(place, labels, isMobile) {
    const rating = formatRating(place, labels.noRatingLabel);
    const address = getAddressText(place, labels.noAddressLabel);
    const routeUrl = getRouteUrl(place);
    const image = place.image_url
      ? '<img class="catalog-map-card-image" src="' +
        escapeHtml(place.image_url) +
        '" alt="' +
        escapeHtml(place.name || "") +
        '" loading="lazy" decoding="async" />'
      : '<div class="catalog-map-card-image catalog-map-card-image-placeholder">' +
        '<span>' +
        escapeHtml(labels.noImageLabel) +
        "</span>" +
        "</div>";

    const detailsButton = renderActionButton({
      href: place.url || "",
      label: labels.detailsLabel,
      kind: "primary",
    });
    const routeButton = renderActionButton({
      href: routeUrl,
      label: labels.routeLabel,
      kind: "secondary",
      targetBlank: true,
      disabled: !routeUrl,
    });
    const phoneButton = (place.has_phone || place.has_whatsapp) ? window.kidsMapPhoneButton(place.id, "catalog-map-card-action is-secondary", !place.has_phone && place.has_whatsapp) : "";

    return (
      '<div class="catalog-map-card-shell">' +
      (isMobile ? '<div class="catalog-map-card-handle" aria-hidden="true"></div>' : "") +

      '<div class="catalog-map-card-main">' +
      '<div class="catalog-map-card-media">' +
      image +
      "</div>" +
      '<div class="catalog-map-card-body">' +
      '<strong class="catalog-map-card-title" lang="' + escapeHtml(place.content_language || '') + '">' +
      escapeHtml(place.name || "") +
      "</strong>" +
      (place.translation_fallback ? '<p class="meta" data-translation-fallback>' + escapeHtml(place.translation_label || 'AZ') + '</p>' : '') +
      (place.category
        ? '<span class="catalog-map-card-category">' + escapeHtml(place.category) + "</span>"
        : "") +
      (place.age ? '<p class="catalog-map-card-age">' + escapeHtml(place.age) + '</p>' : '') +
      (place.age_note ? '<p class="catalog-map-card-age-note">' + escapeHtml(place.age_note) + '</p>' : '') +
      '<div class="catalog-map-card-rating' +
      (rating.isEmpty ? " is-empty" : "") +
      '">' +
      '<span class="catalog-map-card-rating-star" aria-hidden="true">★</span>' +
      '<span>' +
      escapeHtml(rating.text) +
      "</span>" +
      "</div>" +
      '<div class="catalog-map-card-address">' +
      '<svg class="catalog-map-card-address-icon" width="16" height="16" viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M12 21s6-5.69 6-11a6 6 0 1 0-12 0c0 5.31 6 11 6 11Z" stroke="currentColor" stroke-width="1.8"/><circle cx="12" cy="10" r="2.4" stroke="currentColor" stroke-width="1.8"/></svg>' +
      '<span>' +
      escapeHtml(address) +
      "</span>" +
      "</div>" +
      "</div>" +
      "</div>" +
      '<p class="catalog-map-card-price">' + escapeHtml(place.price || '') + '</p>' +
      '<ul class="catalog-map-offers">' + (place.matched_offers || []).map(offer => '<li><a href="' + escapeHtml(offer.url) + '">' + escapeHtml(offer.name) + '</a><ul>' + offer.groups.map(group => '<li>' + escapeHtml(group.name) + (group.age ? ' · ' + escapeHtml(group.age) : '') + '</li>').join('') + '</ul></li>').join('') + '</ul>' +
      '<div class="catalog-map-card-actions">' +
      detailsButton +
      routeButton +
      phoneButton +
      "</div>" +
      "</div>"
    );
  }

  function setCatalogMapFeedback(state, mode) {
    if (mode === "loading") state.mapEl.setAttribute("aria-busy", "true");
    else state.mapEl.removeAttribute("aria-busy");
    state.mapEl.toggleAttribute("inert", mode === "loading");
    const feedback = state.feedback;
    if (!feedback) return;
    feedback.hidden = !mode;
    feedback.classList.toggle("is-delayed", mode === "delayed");
    const text = mode === "loading" ? state.loadingMessage : mode === "delayed" ? state.tilesMessage : "";
    if (state.feedbackText.textContent !== text) state.feedbackText.textContent = text;
  }

  function renderCatalogMapState(state, message, className) {
    setCatalogMapFeedback(state);
    state.mapEl.innerHTML = '<div class="' + className + '" role="status"><p>' + escapeHtml(message) + "</p></div>";
  }

  function ensureCatalogMapState() {
    if (catalogMapState) return catalogMapState;

    const panel = document.querySelector("[data-catalog-map-panel]");
    const mapEl = document.querySelector("[data-catalog-map]");
    const openBtn = document.querySelector("[data-catalog-map-open]");
    const closeBtn = document.querySelector("[data-catalog-map-close]");
    if (!panel || !mapEl || !openBtn || !closeBtn) return null;

    catalogMapState = {
      panel: panel,
      mapEl: mapEl,
      openBtn: openBtn,
      closeBtn: closeBtn,
      feedback: panel.querySelector("[data-catalog-map-feedback]"),
      feedbackText: panel.querySelector("[data-catalog-map-progress]"),
      fullscreen: panel.querySelector("[data-catalog-map-fullscreen]"),
      places: [],
      requested: false,
      loaded: false,
      provider: (panel.dataset.mapProvider || "").trim(),
      detailsLabel: panel.dataset.detailsLabel || "",
      routeLabel: panel.dataset.routeLabel || "",
      callLabel: panel.dataset.callLabel || "",
      closeLabel: panel.dataset.closeLabel || "",
      noRatingLabel: panel.dataset.noRatingLabel || "",
      noAddressLabel: panel.dataset.noAddressLabel || "",
      noImageLabel: panel.dataset.noImageLabel || "",
      markerLabel: panel.dataset.markerLabel || "{name}",
      emptyMessage: panel.dataset.emptyMessage || "",
      fallbackMessage: panel.dataset.fallbackMessage || "",
      loadingMessage: panel.dataset.loadingMessage || "",
      tilesMessage: panel.dataset.tilesMessage || "",
      tileWaitTimer: null,
      errorMessage: panel.dataset.errorMessage || "",
      retryLabel: panel.dataset.retryLabel || "",
      sdkWaitTimer: null,
      mapId: (panel.dataset.googleMapId || "").trim(),
      initialized: false,
      bound: false,
      googleMap: null,
      followLoadedBounds: true,
      leafletMap: null,
      bounds: null,
      projectionHelper: null,
      markersByUrl: {},
      activePlace: null,
      activeMarker: null,
      desktopCardEl: null,
      mobileSheetEl: null,
      activeListeners: [],
      mobileMedia: window.matchMedia(MOBILE_MEDIA_QUERY),
    };

    resetCatalogPaging(catalogMapState);
    return catalogMapState;
  }

  function resetCatalogPaging(state) {
    state.paging?.destroy();
    const control=state.panel.querySelector('[data-map-pagination="catalog"]');
    if (!control || !window.KidsMapPaging) return;
    state.requested = false;
    state.loaded = false;
    if (!state.googleMap && !state.leafletMap) state.initialized = false;
    state.paging=window.KidsMapPaging.create({
      control, initial: {count: Number(control.dataset.count), points: []},
      getParams: () => {
        const params = new URLSearchParams(window.location.search);
        params.set("lang", control.dataset.language);
        params.set("compact", "1");
        return params;
      },
      onChange:(points, page)=>{
        state.panel.querySelector(".catalog-map-meta .chip")?.remove();
        // A viewport request can finish after the visitor clicks a pin or
        // starts another zoom. Reconcile the selection with the new markers.
        if (!page.bounds || !state.googleMap) {
          closeActiveCard(state);
          state.motion?.cancel();
        }
        state.choice?.close(false);
        if (!state.loaded && !page.hasMore && page.pointsLabel) {
          const chip = document.createElement("span");
          chip.className = "chip";
          chip.textContent = page.pointsLabel;
          state.panel.querySelector(".catalog-map-meta")?.prepend(chip);
        }
        state.places = points.filter(hasValidCoordinates);
        state.loaded = true;
        if (!state.initialized && !state.panel.hidden) ensureCatalogMapInitialized();
        if (state.googleMap) {
          state.syncGooglePlaces();
          if (page.append && !page.bounds) revealCatalogResults(state);
        }
        if (state.leafletMap) state.syncLeafletPlaces();
      },
    });
  }

  function requestCatalogViewport(state) {
    if (!state.paging || state.panel.hidden) return;
    const map=state.googleMap || state.leafletMap,b=map?.getBounds();
    if (!b) return;
    const sw=b.getSouthWest(),ne=b.getNorthEast();
    state.paging.viewport(state.googleMap
      ? {south:sw.lat(),west:sw.lng(),north:ne.lat(),east:ne.lng()}
      : {south:sw.lat,west:sw.lng,north:ne.lat,east:ne.lng});
  }

  function fitCatalogMapBounds(state) {
    if (!state || !state.googleMap || !state.bounds) return;
    if (state.places.length === 1) {
      state.googleMap.setCenter(state.bounds.getCenter());
      state.googleMap.setZoom(15);
      return;
    }
    state.googleMap.fitBounds(state.bounds);
  }

  function revealCatalogResults(state) {
    if (!state.followLoadedBounds || state.panel.hidden || !state.places.length) return;
    const viewport = state.googleMap.getBounds();
    if (!viewport || !viewport.contains(state.bounds.getSouthWest()) ||
        !viewport.contains(state.bounds.getNorthEast())) {
      fitCatalogMapBounds(state);
    }
  }

  function fitCatalogLeafletBounds(state) {
    if (!state || !state.leafletMap || !state.places.length) return;
    if (state.places.length === 1) {
      state.leafletMap.setView([state.places[0].lat, state.places[0].lng], 15);
      return;
    }
    const bounds = L.latLngBounds(
      state.places.map(function (place) {
        return [place.lat, place.lng];
      })
    );
    state.leafletMap.fitBounds(bounds, { padding: [24, 24] });
  }

  function ensureMapChrome(state) {
    if (!state || !state.mapEl) return;

    let desktopCardEl = state.mapEl.querySelector("[data-map-desktop-card]");
    if (!desktopCardEl) {
      desktopCardEl = document.createElement("div");
      desktopCardEl.className = "catalog-map-desktop-card";
      desktopCardEl.setAttribute("data-map-desktop-card", "");
      desktopCardEl.hidden = true;
      state.mapEl.appendChild(desktopCardEl);
    }

    let mobileSheetEl = state.mapEl.querySelector("[data-map-mobile-sheet]");
    if (!mobileSheetEl) {
      mobileSheetEl = document.createElement("div");
      mobileSheetEl.className = "catalog-map-mobile-sheet";
      mobileSheetEl.setAttribute("data-map-mobile-sheet", "");
      mobileSheetEl.hidden = true;
      state.mapEl.appendChild(mobileSheetEl);
    }

    state.desktopCardEl = desktopCardEl;
    state.mobileSheetEl = mobileSheetEl;
  }

  function closeActiveCard(state, restoreMarkerFocus) {
    if (!state) return;
    const marker = state.activeMarker;
    if (state.motion) state.motion.select(null);
    state.activePlace = null;
    state.activeMarker = null;
    if (state.desktopCardEl) {
      state.desktopCardEl.hidden = true;
      state.desktopCardEl.innerHTML = "";
      state.desktopCardEl.classList.remove("is-below");
    }
    if (state.mobileSheetEl) {
      state.mobileSheetEl.hidden = true;
      state.mobileSheetEl.innerHTML = "";
      state.mobileSheetEl.classList.remove("is-open");
    }
    if (restoreMarkerFocus && marker) {
      const markerEl = typeof marker.getElement === "function" ? marker.getElement() : null;
      if (markerEl) markerEl.focus();
    }
  }

  function positionDesktopCard(state) {
    if (!state || !state.activeMarker || !state.desktopCardEl || isMobileViewport()) {
      return;
    }

    let point = null;
    if (state.googleMap && state.projectionHelper) {
      const projection = state.projectionHelper.getProjection();
      if (!projection) return;
      point = projection.fromLatLngToContainerPixel(state.activeMarker.getPosition());
    } else if (state.leafletMap) {
      const latLng = state.activeMarker.getLatLng();
      point = state.leafletMap.latLngToContainerPoint(latLng);
    }
    if (!point) return;

    const mapRect = state.mapEl.getBoundingClientRect();
    state.desktopCardEl.style.setProperty("--catalog-popup-max-height", Math.max(0, mapRect.height - 24) + "px");
    const cardRect = state.desktopCardEl.getBoundingClientRect();
    const left = Math.max(12, Math.min(point.x + 18, mapRect.width - cardRect.width - 12));
    let top = point.y - cardRect.height - 20;
    let placeBelow = false;

    if (top < 12) {
      top = Math.min(point.y + 20, mapRect.height - cardRect.height - 12);
      placeBelow = true;
    }
    top = Math.max(12, Math.min(top, mapRect.height - cardRect.height - 12));

    state.desktopCardEl.style.left = left + "px";
    state.desktopCardEl.style.top = top + "px";
    state.desktopCardEl.classList.toggle("is-below", placeBelow);
  }

  function rebindActiveCard(state, marker) {
    if (!marker) { closeActiveCard(state); return; }
    const previous = state.activePlace;
    const point = marker.__kidsMapPlace;
    const place = previous === state.activeMarker.__kidsMapPlace ? point :
      (point.members || [point]).find(member => member.url === previous.url);
    if (!place) { closeActiveCard(state); return; }
    const mobile = isMobileViewport();
    const card = mobile ? state.mobileSheetEl : state.desktopCardEl;
    const html = renderMapCard(place, state, mobile);
    if (html !== renderMapCard(previous, state, mobile)) {
      const hadFocus = card.contains(document.activeElement);
      card.innerHTML = html;
      if (hadFocus) card.querySelector('[data-map-card-close]')?.focus({preventScroll: true});
    }
    state.activePlace = place;
    state.activeMarker = marker;
    state.motion.select(marker);
    positionDesktopCard(state);
  }

  function openActiveCard(state, place, marker) {
    if (!state || !place || !marker) return;

    ensureMapChrome(state);
    if (state.motion) { state.motion.cancel(); state.motion.select(marker); }
    if (state.choice) state.choice.close(false);
    state.activePlace = place;
    state.activeMarker = marker;
    if (window.KidsMapPins) {
      window.KidsMapPins.markVisited(place);
      marker.getElement?.()?.querySelector('.km-pin')?.classList.add('is-visited');
    }

    const labels = {
      detailsLabel: state.detailsLabel,
      routeLabel: state.routeLabel,
      callLabel: state.callLabel,
      closeLabel: state.closeLabel,
      noRatingLabel: state.noRatingLabel,
      noAddressLabel: state.noAddressLabel,
      noImageLabel: state.noImageLabel,
    };

    if (isMobileViewport()) {
      state.desktopCardEl.hidden = true;
      state.desktopCardEl.innerHTML = "";
      state.mobileSheetEl.innerHTML = renderMapCard(place, labels, true);
      state.mobileSheetEl.hidden = false;
      state.mobileSheetEl.classList.add("is-open");
      state.mobileSheetEl.querySelector('[data-map-card-close]')?.focus({preventScroll: true});
      if (state.googleMap) {
        const projection = state.googleMap.getProjection();
        if (projection) {
          const point = projection.fromLatLngToPoint(marker.getPosition());
          const sheetHeight = state.mobileSheetEl.getBoundingClientRect().height;
          const targetY = Math.max(64, (state.mapEl.clientHeight - sheetHeight - 28) / 2);
          point.y += (state.mapEl.clientHeight / 2 - targetY) / Math.pow(2, state.googleMap.getZoom());
          state.motion.moveTo({center: projection.fromPointToLatLng(point).toJSON(), zoom: state.googleMap.getZoom()});
        }
      }
      window.requestAnimationFrame(function () {
        if (state.leafletMap) {
          state.leafletMap.panTo(marker.getLatLng(), { animate: true });
        }
      });
      return;
    }

    state.mobileSheetEl.hidden = true;
    state.mobileSheetEl.innerHTML = "";
    state.mobileSheetEl.classList.remove("is-open");
    state.desktopCardEl.innerHTML = renderMapCard(place, labels, false);
    state.desktopCardEl.hidden = false;
    positionDesktopCard(state);
    state.desktopCardEl.querySelector('[data-map-card-close]')?.focus({preventScroll: true});
  }

  function createCatalogGoogleMarker(state, place) {
      const position = {lat: place.lat, lng: place.lng};
      const marker = window.kidsMapCreateGoogleMarker({
        position: position,
        title: place.name || "",
        icon: buildMarkerIcon(place),
        visual: window.KidsMapPins ? window.KidsMapPins.placePin(place) : null,
        publicVisual: true, ownerMap: state.googleMap,
        mapId: state.mapId,
      });

      marker.__kidsMapPlace = place;
      (place.members || [place]).forEach(member => { if (member.url) state.markersByUrl[member.url] = marker; });

      marker.addListener("click", function () {
        const peers = Array.from(state.googleItems.values(), item => item.marker).filter(item => item.getPosition().lat() === place.lat && item.getPosition().lng() === place.lng);
        if (peers.length > 1 || (Array.isArray(place.members) && place.members.length > 1)) {
          closeActiveCard(state);
          state.motion.cancel();
          state.choice.show(peers.length > 1 ? peers : [marker], marker);
        } else {
          openActiveCard(state, place, marker);
        }
      });

      marker.addListener("mouseover", function () {
        if (!place.url) return;
        const cardLink = document.querySelector('a[href="' + place.url + '"]');
        if (!cardLink) return;
        const card = cardLink.closest(".card");
        if (!card) return;
        card.style.transform = "translateY(-4px)";
        card.style.boxShadow = "0 16px 32px rgba(34, 61, 73, 0.12)";
      });

      marker.addListener("mouseout", function () {
        if (!place.url) return;
        const cardLink = document.querySelector('a[href="' + place.url + '"]');
        if (!cardLink) return;
        const card = cardLink.closest(".card");
        if (!card) return;
        card.style.transform = "";
        card.style.boxShadow = "";
      });

      return marker;
  }

  function catalogGoogleSdkReady() {
    return typeof window.google?.maps?.Map === "function" && Boolean(window.google.maps.ControlPosition);
  }

  function requestCatalogGoogleSdk(state) {
    const src = state.panel.dataset.catalogGoogleSrc;
    if (!src || catalogGoogleSdkScript || catalogGoogleSdkFailed || catalogGoogleSdkReady()) return;
    const script = document.createElement("script");
    script.src = src;
    script.referrerPolicy = "strict-origin";
    script.async = true;
    script.dataset.catalogGoogleSdk = "";
    script.addEventListener("error", function () {
      if (catalogGoogleSdkScript === script) renderCatalogSdkError(catalogMapState);
    }, {once: true});
    catalogGoogleSdkScript = script;
    document.head.appendChild(script);
  }

  function renderCatalogSdkError(state) {
    if (catalogGoogleSdkReady()) return;
    catalogGoogleSdkFailed = true;
    if (!state || state.initialized) return;
    clearTimeout(state.sdkWaitTimer);
    state.sdkWaitTimer = null;
    if (state.panel.hidden) return;
    renderCatalogMapState(state, state.errorMessage, "catalog-map-empty catalog-map-error");
    const button = document.createElement("button");
    button.type = "button";
    button.className = "btn";
    button.textContent = state.retryLabel;
    button.setAttribute("data-map-sdk-retry", "");
    button.addEventListener("click", function () {
      catalogGoogleSdkScript?.remove();
      catalogGoogleSdkScript = null;
      catalogGoogleSdkFailed = false;
      const closeControl = state.fullscreen?.open
        ? state.fullscreen.querySelector("[data-catalog-map-exit]") : state.closeBtn;
      closeControl.focus({ preventScroll: true });
      if (state.feedback) {
        state.mapEl.replaceChildren();
        setCatalogMapFeedback(state, "loading");
      } else {
        renderCatalogMapState(state, state.loadingMessage, "catalog-map-loading");
      }
      ensureCatalogMapInitialized();
    });
    state.mapEl.querySelector(".catalog-map-error").appendChild(button);
  }

  function initCatalogGoogleMap() {
    const state = ensureCatalogMapState();
    if (!state || state.initialized) return;

    if (!state.places.length) {
      clearTimeout(state.sdkWaitTimer);
      state.sdkWaitTimer = null;
      renderCatalogMapState(state, state.emptyMessage, "catalog-map-empty");
      state.initialized = true;
      return;
    }

    // The async SDK exposes google.maps before the map and its controls exist.
    // Its ready callback retries initialization when the panel is open.
    if (!catalogGoogleSdkReady()) {
      if (catalogGoogleSdkFailed) {
        renderCatalogSdkError(state);
        return;
      }
      setCatalogMapFeedback(state, "loading");
      if (!state.sdkWaitTimer) {
        state.sdkWaitTimer = setTimeout(function () { renderCatalogSdkError(state); }, 12000);
      }
      return;
    }
    clearTimeout(state.sdkWaitTimer);
    state.sdkWaitTimer = null;
    catalogGoogleSdkFailed = false;

    if (!window.markerClusterer) {
      setCatalogMapFeedback(state, "loading");
      loadScript("https://unpkg.com/@googlemaps/markerclusterer/dist/index.min.js")
        .catch(function () {
          window.markerClusterer = { dummy: true };
        })
        .then(initCatalogGoogleMap);
      return;
    }

    setCatalogMapFeedback(state, "loading");
    const mapOptions = {
      center: { lat: state.places[0].lat, lng: state.places[0].lng },
      zoom: state.places.length === 1 ? 15 : 11,
      mapTypeControl: false,
      streetViewControl: false,
      fullscreenControl: false,
      gestureHandling: "cooperative",
      clickableIcons: false,
      cameraControl: false,
      zoomControl: true,
      zoomControlOptions: {position: google.maps.ControlPosition.RIGHT_TOP},
      tilt: 0, heading: 0,
    };
    if (state.mapId) mapOptions.mapId = state.mapId;
    if (window.KidsMapPins) window.KidsMapPins.applyMapDefaults(mapOptions, state.mapId);
    state.googleMap = new google.maps.Map(state.mapEl, mapOptions);
    state.tileWaitTimer = setTimeout(() => setCatalogMapFeedback(state, "delayed"), 12000);
    const tileListener = state.googleMap.addListener("tilesloaded", () => {
      clearTimeout(state.tileWaitTimer);
      tileListener.remove();
      setCatalogMapFeedback(state);
    });
    state.motion = window.KidsMapGoogleMotion.create(state.googleMap);
    state.choice = window.KidsMapGoogleMotion.chooser(state.mapEl, (place, marker) => openActiveCard(state, place, marker));
    state.googleMap.addListener('zoom_changed', () => { closeActiveCard(state); state.choice.close(false); });
    const previousClusterKeys = new Set();

    state.bounds = new google.maps.LatLngBounds();
    ensureMapChrome(state);

    state.projectionHelper = new google.maps.OverlayView();
    state.projectionHelper.onAdd = function () {};
    state.projectionHelper.draw = function () {
      positionDesktopCard(state);
    };
    state.projectionHelper.onRemove = function () {};
    state.projectionHelper.setMap(state.googleMap);

    const activeMarkers = [];
    state.googleItems = new Map();
    state.places.forEach(function (place) {
      const marker = createCatalogGoogleMarker(state, place);
      state.googleItems.set(place.key || place.url || String(place.id), {marker, signature: JSON.stringify(place)});
      activeMarkers.push(marker);
      state.bounds.extend(marker.getPosition());
    });

    if (window.markerClusterer && window.markerClusterer.MarkerClusterer && !window.markerClusterer.dummy) {
      var clusterAlgorithm = (window.markerClusterer.SuperClusterAlgorithm)
        ? new window.markerClusterer.SuperClusterAlgorithm({ maxZoom: 18, radius: 72 })
        : undefined;
      state.markerCluster = new window.markerClusterer.MarkerClusterer({
        map: state.googleMap,
        markers: activeMarkers,
        algorithm: clusterAlgorithm,
        renderer: {
          render: function (cluster, stats, mapInstance) {
            const position = cluster.position;
            const visual = window.KidsMapPins ? window.KidsMapPins.cluster(cluster.markers) : null;
            const count = visual ? visual.total : cluster.count;
            const size = visual ? visual.size : 54;
            const svg = buildGoogleClusterSvg(count);
            const key = cluster.markers.map(m => m.__kidsMapPlace?.id || m.__kidsMapPlace?.url).sort().join('|');
            const skipEntrance = previousClusterKeys.has(key);
            previousClusterKeys.add(key);
            return window.kidsMapCreateGoogleMarker({
              position: position,
              title: window.KidsMapGoogleMotion.clusterTitle(count),
              publicVisual: true, ownerMap: state.googleMap, skipEntrance: skipEntrance,
              visual: visual && visual.element, visualKind: "cluster",
              icon: {
                url: "data:image/svg+xml;charset=UTF-8," + encodeURIComponent(svg),
                scaledSize: new google.maps.Size(size, size),
                anchor: new google.maps.Point(size / 2, size / 2),
              },
              zIndex: 1000000 + count,
              mapId: state.mapId,
            });
          }
        },
        onClusterClick: function (event, cluster) {
          closeActiveCard(state); state.choice.close(false);
          state.motion.expand(cluster, markers => state.choice.show(markers, cluster.marker));
        },
      });
    } else {
      activeMarkers.forEach(function (marker) {
        marker.setMap(state.googleMap);
      });
    }

    const updateMembership = state.markerCluster
      ? window.KidsMapGoogleMotion.membership(state.markerCluster, activeMarkers) : null;
    state.syncGooglePlaces = function () {
      const next = new Map();
      state.markersByUrl = {};
      state.bounds = new google.maps.LatLngBounds();
      state.places.forEach(place => {
        const key = place.key || place.url || String(place.id), signature = JSON.stringify(place);
        let item = state.googleItems.get(key);
        if (!item || item.signature !== signature) item = {marker: createCatalogGoogleMarker(state, place), signature};
        next.set(key, item);
        (place.members || [place]).forEach(member => { if (member.url) state.markersByUrl[member.url] = item.marker; });
        state.bounds.extend(item.marker.getPosition());
      });
      const markers = Array.from(next.values(), item => item.marker);
      if (updateMembership) updateMembership(markers);
      else {
        state.googleItems.forEach(item => { if (!markers.includes(item.marker)) item.marker.setMap(null); });
        markers.forEach(marker => { if (!marker.getMap()) marker.setMap(state.googleMap); });
      }
      state.googleItems = next;
      if (state.activeMarker && !markers.includes(state.activeMarker)) {
        rebindActiveCard(state, state.markersByUrl[state.activePlace.url]);
      }
      let status = state.mapEl.querySelector('[data-map-empty-status]');
      if (!status) {
        status = document.createElement('div'); status.dataset.mapEmptyStatus = '';
        status.className = 'kidsmap-map-empty-status'; status.setAttribute('role', 'status');
        state.mapEl.append(status);
      }
      status.hidden = markers.length > 0; status.textContent = markers.length ? '' : state.emptyMessage;
    };

    state.activeListeners.push(
      state.googleMap.addListener("click", function () {
        closeActiveCard(state);
        state.choice.close(false);
      })
    );
    function markViewportGesture() {
      state.followLoadedBounds = false;
      state.viewportGesture = true;
    }
    state.googleMap.addListener("dragstart", markViewportGesture);
    state.mapEl.addEventListener("pointerdown", () => { state.followLoadedBounds = false; }, {passive:true});
    state.mapEl.addEventListener("wheel", markViewportGesture, {passive:true});
    state.mapEl.addEventListener("keydown", markViewportGesture);
    state.activeListeners.push(
      state.googleMap.addListener("idle", function () {
        positionDesktopCard(state);
        if (state.viewportGesture) { state.viewportGesture=false; requestCatalogViewport(state); }
      })
    );

    state.mapEl.addEventListener("click", function (event) {
      if (event.target.closest("[data-map-card-close]")) {
        event.preventDefault();
        closeActiveCard(state, true);
      }
    });

    state.initialized = true;
    fitCatalogMapBounds(state);
  }

  function initCatalogFallbackState() {
    const state = ensureCatalogMapState();
    if (!state || state.initialized) return;
    if (!state.places.length) {
      renderCatalogMapState(state, state.emptyMessage, "catalog-map-empty");
      state.initialized = true;
      return;
    }

    if (!window.L || !window.L.markerClusterGroup) {
      setCatalogMapFeedback(state, "loading");
      const leafletReady = window.L
        ? Promise.resolve()
        : loadStylesheet(LEAFLET_DEFAULTS.cssHref, LEAFLET_DEFAULTS.cssIntegrity).then(function () {
            return loadScript(LEAFLET_DEFAULTS.jsHref, LEAFLET_DEFAULTS.jsIntegrity);
          });
      leafletReady
        .then(function () {
          if (window.L && window.L.markerClusterGroup) return;
          return Promise.all([
            loadStylesheet("https://unpkg.com/leaflet.markercluster@1.4.1/dist/MarkerCluster.css"),
            loadStylesheet("https://unpkg.com/leaflet.markercluster@1.4.1/dist/MarkerCluster.Default.css"),
            loadScript("https://unpkg.com/leaflet.markercluster@1.4.1/dist/leaflet.markercluster.js")
          ]);
        })
        .then(function () {
          catalogMapState.initialized = false;
          initCatalogFallbackState();
        })
        .catch(function () {
          renderCatalogMapState(state, state.fallbackMessage, "catalog-map-empty");
          state.initialized = true;
        });
      return;
    }

    state.mapEl.innerHTML = "";
    ensureMapChrome(state);
    state.leafletMap = L.map(state.mapEl, {
      maxZoom: 19,
      scrollWheelZoom: false,
      zoomControl: true,
    });

    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
    }).addTo(state.leafletMap);

    function buildLeafletMarkerHtml(place) {
      const categoryCode = place && place.category_code;
      const iconSvgContent = CATEGORY_SVGS[categoryCode] || '<rect x="3" y="3" width="7" height="7" rx="1.5"></rect><rect x="14" y="3" width="7" height="7" rx="1.5"></rect><rect x="14" y="14" width="7" height="7" rx="1.5"></rect><rect x="3" y="14" width="7" height="7" rx="1.5"></rect>';
      const colorBg = (place && place.category_color_bg) || "#F3F4F6";
      const colorText = (place && place.category_color_text) || "#6B7280";
      const iconDataUrl = categoryIconDataUrl(place, colorBg);

      const svg = iconDataUrl
        ? '<img src="' + iconDataUrl + '" alt="" style="width:100%;height:100%;display:block;" />'
        : '<svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="' + colorBg + '" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" style="width: 100%; height: 100%;">' + iconSvgContent + '</svg>';

      return `
        <div class="custom-animated-pin-wrapper">
          <div class="pin-pulse" style="--accent: ${colorText};"></div>
          <div class="pin-body" style="background-color: ${colorText}; color: ${colorBg};">
            <div class="pin-icon-wrap">
              ${svg}
            </div>
            <div class="pin-pointer" style="border-top-color: ${colorText};"></div>
          </div>
        </div>
      `;
    }

    state.markerClusterGroup = L.markerClusterGroup({
      showCoverageOnHover: false,
      zoomToBoundsOnClick: false,
      spiderfyOnMaxZoom: true,
      disableClusteringAtZoom: 14,
      maxClusterRadius: function (zoom) {
        if (zoom >= 12) return 30;
        if (zoom >= 10) return 40;
        return 48;
      },
      iconCreateFunction: function (cluster) {
        const count = cluster.getChildCount();
        return L.divIcon({
          className: "kidsmap-map-cluster",
          html: "<span class=\"kidsmap-map-cluster__count\">" + count + "</span>",
          iconSize: [54, 54],
          iconAnchor: [27, 27],
        });
      }
    });
    state.leafletMap.addLayer(state.markerClusterGroup);
    function handleCatalogClusterClick(event) {
      const childMarkers = event.layer.getAllChildMarkers();

      let allSameCoords = true;
      if (childMarkers.length > 0) {
        const firstLatLng = childMarkers[0].getLatLng();
        for (let i = 1; i < childMarkers.length; i++) {
          const latLng = childMarkers[i].getLatLng();
          if (latLng.lat !== firstLatLng.lat || latLng.lng !== firstLatLng.lng) {
            allSameCoords = false;
            break;
          }
        }
      }

      if (allSameCoords && childMarkers.length > 0) {
        state.leafletMap.setView(childMarkers[0].getLatLng(), 18, { animate: true });
        event.layer.spiderfy();
      } else {
        state.leafletMap.fitBounds(event.layer.getBounds(), {
          padding: [24, 24],
          animate: true,
          duration: 0.35
        });
      }
    }

    state.markerClusterGroup.on("clusterclick", handleCatalogClusterClick);

    state.syncLeafletPlaces = function () {
      state.markerClusterGroup.clearLayers();
      state.markersByUrl = {};
    const layersToAdd = [];
    state.places.forEach(function (place) {
      const htmlContent = buildLeafletMarkerHtml(place);
      const marker = L.marker([place.lat, place.lng], {
        title: place.name || "",
        alt: state.markerLabel.replace("{name}", place.name || ""),
        icon: L.divIcon({
          className: "custom-map-pin",
          html: htmlContent,
          iconSize: [44, 46],
          iconAnchor: [22, 46],
          popupAnchor: [0, -44]
        }),
      });

      window.requestAnimationFrame(function () {
        const markerEl = marker.getElement();
        if (!markerEl) return;
        const markerLabel = state.markerLabel.replace("{name}", place.name || "");
        markerEl.setAttribute("role", "button");
        markerEl.setAttribute("aria-label", markerLabel);
        markerEl.setAttribute("title", markerLabel);
      });

      (place.members || [place]).forEach(member => { if (member.url) state.markersByUrl[member.url] = marker; });

      marker.on("click", function () {
        openActiveCard(state, place, marker);
      });

      layersToAdd.push(marker);
    });

    if (layersToAdd.length) {
      state.markerClusterGroup.addLayers(layersToAdd);
      state.markerClusterGroup.refreshClusters();
    }
    };
    state.syncLeafletPlaces();
    state.leafletMap.on('moveend zoomend',()=>requestCatalogViewport(state));

    state.leafletMap.on("click", function () {
      closeActiveCard(state);
    });
    state.leafletMap.on("move zoom resize", function () {
      positionDesktopCard(state);
    });

    state.mapEl.addEventListener("mouseenter", function () {
      if (state.leafletMap) {
        state.leafletMap.scrollWheelZoom.enable();
      }
    });
    state.mapEl.addEventListener("mouseleave", function () {
      if (state.leafletMap) {
        state.leafletMap.scrollWheelZoom.disable();
      }
    });

    state.initialized = true;
    fitCatalogLeafletBounds(state);
    window.setTimeout(function () {
      if (state.leafletMap) {
        state.leafletMap.invalidateSize();
      }
    }, 0);
  }

  function ensureCatalogMapInitialized() {
    const state = ensureCatalogMapState();
    if (!state || state.panel.hidden) return;

    const stylesReady = ensureCatalogMapStyles();
    if (state.provider === "google" && (!state.loaded || state.places.length)) {
      requestCatalogGoogleSdk(state);
    }
    if (!state.loaded && state.paging) {
      if (!state.requested) {
        state.requested = true;
        const paging = state.paging;
        if (!state.googleMap && !state.leafletMap) setCatalogMapFeedback(state, "loading");
        paging.replace().then(() => {
          if (state.paging === paging && !state.loaded && !state.googleMap && !state.leafletMap) {
            renderCatalogMapState(state, state.errorMessage, "catalog-map-empty");
          }
        });
      }
      return;
    }
    if (!stylesReady) {
      if (state.feedback) setCatalogMapFeedback(state, "loading");
      else renderCatalogMapState(state, state.loadingMessage, "catalog-map-loading");
      return;
    }
    if (state.provider !== "google") {
      renderCatalogMapState(state, state.fallbackMessage, "catalog-map-empty");
      state.initialized = true;
      return;
    }

    initCatalogGoogleMap();
    if (state.googleMap) {
      google.maps.event.trigger(state.googleMap, "resize");
      positionDesktopCard(state);
    }
  }

  function syncCatalogViewControls(state) {
    const isOpen = !state.panel.hidden;
    state.openBtn.setAttribute("aria-expanded", String(isOpen));
    state.openBtn.setAttribute("aria-pressed", String(isOpen));
    state.openBtn.classList.toggle("is-active", isOpen);
    const listBtn = document.querySelector("[data-catalog-list-view]");
    if (listBtn) {
      listBtn.classList.toggle("is-active", !isOpen);
      listBtn.setAttribute("aria-pressed", String(!isOpen));
    }

    const mapHash = "#" + state.panel.id;
    const controls = document.querySelectorAll(
      "#filters-form, .mobile-catalog-search, .catalog-hero-search, [data-catalog-shortcut], " +
      ".mobile-active-chip, .active-filter-chip, .active-filter-reset, .km-filter-head-reset, .km-btn-reset, .catalog-empty-reset"
    );
    controls.forEach(control => {
      const attr = control.tagName === "FORM" ? "action" : "href";
      const url = new URL(control.getAttribute(attr) || location.pathname, location.href);
      if (url.origin !== location.origin || url.pathname !== location.pathname) return;
      if (url.hash && url.hash !== mapHash) return;
      const hash = state.panel.hidden ? "" : mapHash;
      if (url.hash === hash) return;
      url.hash = hash;
      control.setAttribute(attr, url.pathname + url.search + url.hash);
    });
  }

  function setCatalogMapOpen(isOpen) {
    const state = ensureCatalogMapState();
    if (!state) return;

    if (!isOpen && state.fullscreen?.open) state.fullscreen.close();
    state.panel.hidden = !isOpen;
    syncCatalogViewControls(state);
    if (!isOpen && location.hash === "#" + state.panel.id) {
      history.replaceState(history.state, "", location.pathname + location.search);
    }

    if (isOpen) {
      requestAnimationFrame(function () {
        ensureCatalogMapInitialized();
      });
      return;
    }

    if (state.motion) state.motion.cancel();
    if (state.choice) state.choice.close(false);
    closeActiveCard(state);
  }

  function bindCatalogFullscreen(state) {
    const dialog = state.fullscreen;
    if (typeof dialog?.showModal !== "function") return;
    const expand = state.panel.querySelector("[data-catalog-map-expand]");
    const inline = state.panel.querySelector("[data-catalog-map-inline]");
    const content = inline.querySelector("[data-catalog-map-content]");
    const body = dialog.querySelector("[data-catalog-map-fullscreen-body]");
    const exit = dialog.querySelector("[data-catalog-map-exit]");

    function moveMap(target) {
      const center = state.googleMap?.getCenter();
      target.appendChild(content);
      requestAnimationFrame(() => {
        if (state.googleMap) {
          google.maps.event.trigger(state.googleMap, "resize");
          if (center) state.googleMap.setCenter(center);
        }
        state.leafletMap?.invalidateSize({pan: false});
        positionDesktopCard(state);
      });
    }

    expand.hidden = false;
    expand.addEventListener("click", () => {
      dialog.showModal();
      moveMap(body);
    });
    exit.addEventListener("click", () => dialog.close());
    dialog.addEventListener("close", () => {
      moveMap(inline);
      if (!state.panel.hidden) expand.focus({preventScroll: true});
    });
  }

  function initCatalogMapUi() {
    const state = ensureCatalogMapState();
    if (!state || state.bound) return;
    state.bound = true;
    bindCatalogFullscreen(state);
    if (window.ResizeObserver) {
      state.resizeObserver = new ResizeObserver(function () { positionDesktopCard(state); });
      state.resizeObserver.observe(state.mapEl);
    }

    state.openBtn.addEventListener("click", function () {
      setCatalogMapOpen(state.panel.hidden);
    });

    const bindListViewBtn = function () {
      const listBtn = document.querySelector("[data-catalog-list-view]");
      if (listBtn && !listBtn.dataset.boundListView) {
        listBtn.dataset.boundListView = "true";
        listBtn.addEventListener("click", function () {
          setCatalogMapOpen(false);
        });
      }
    };
    bindListViewBtn();

    state.closeBtn.addEventListener("click", function () {
      setCatalogMapOpen(false);
      state.openBtn.focus();
    });

    // Marker keyboard handlers consume Escape before it reaches the document.
    state.mapEl.addEventListener("keydown", function (event) {
      if (event.key !== "Escape" || !event.target.closest(".kidsmap-marker-button")) return;
      event.preventDefault();
      event.stopPropagation();
      if (state.activePlace) closeActiveCard(state, true);
      else if (state.fullscreen?.open) state.fullscreen.close();
      else {
        setCatalogMapOpen(false);
        state.openBtn.focus();
      }
    }, true);

    if (!catalogMapDocumentListenersBound) {
      catalogMapDocumentListenersBound = true;
      window.addEventListener("resize", function () { positionDesktopCard(catalogMapState); });
      ['mouseover', 'mouseout'].forEach((name, index) => document.addEventListener(name, event => {
        const card = event.target.closest('.card');
        if (!card || card.contains(event.relatedTarget)) return;
        const link = card.querySelector('a');
        catalogMapState?.markersByUrl[link?.getAttribute('href')]?.setHighlighted?.(index === 0);
      }));
      document.addEventListener("keydown", function (event) {
        if (event.key !== "Escape") return;
        const currentState = ensureCatalogMapState();
        if (!currentState || currentState.fullscreen?.open) return;
        if (currentState.activePlace) {
          closeActiveCard(currentState, true);
          return;
        }
        if (!currentState.panel.hidden) {
          setCatalogMapOpen(false);
          currentState.openBtn.focus();
        }
      });
    }

    const handleViewportChange = function () {
      if (!state.activePlace || !state.activeMarker) return;
      openActiveCard(state, state.activePlace, state.activeMarker);
    };

    if (typeof state.mobileMedia.addEventListener === "function") {
      state.mobileMedia.addEventListener("change", handleViewportChange);
    } else if (typeof state.mobileMedia.addListener === "function") {
      state.mobileMedia.addListener(handleViewportChange);
    }
    if (location.hash === "#" + state.panel.id) setCatalogMapOpen(true);
  }

  window.kidsMapInitCatalogResultsMap = function () {
    initCatalogMapUi();
    const state = ensureCatalogMapState();
    if (!state || state.panel.hidden) return;
    ensureCatalogMapInitialized();
  };

  window.kidsMapCancelCatalogMapTransition = function () {
    if (catalogMapState?.motion) catalogMapState.motion.cancel();
    if (catalogMapState?.choice) catalogMapState.choice.close(false);
  };

  window.kidsMapRefreshCatalogResultsMap = function () {
    const state = catalogMapState;
    if (state && state.panel === document.querySelector('[data-catalog-map-panel]')) {
      window.kidsMapCancelCatalogMapTransition();
      closeActiveCard(state);
      state.places = [];
      resetCatalogPaging(state);
      const openBtn = document.querySelector('[data-catalog-map-open]');
      if (openBtn && state.openBtn !== openBtn) {
        state.openBtn = openBtn;
        openBtn.addEventListener('click', () => setCatalogMapOpen(state.panel.hidden));
      }
      const listBtn = document.querySelector("[data-catalog-list-view]");
      if (listBtn && !listBtn.dataset.boundListView) {
        listBtn.dataset.boundListView = "true";
        listBtn.addEventListener("click", () => setCatalogMapOpen(false));
      }
      syncCatalogViewControls(state);
      if (!state.panel.hidden) ensureCatalogMapInitialized();
      if (state.googleMap) {
        state.syncGooglePlaces();
        window.google.maps.event.trigger(state.googleMap, "resize");
        revealCatalogResults(state);
      } else if (state.leafletMap) {
        state.syncLeafletPlaces();
      } else if (!state.panel.hidden) {
        state.initialized = false;
        ensureCatalogMapInitialized();
      }
      return;
    }
    catalogMapState?.paging?.destroy();
    clearTimeout(catalogMapState?.sdkWaitTimer);
    clearTimeout(catalogMapState?.tileWaitTimer);
    catalogMapState?.resizeObserver?.disconnect();
    catalogMapState = null;
    initCatalogMapUi();
    const nextState = ensureCatalogMapState();
    if (nextState && !nextState.panel.hidden) ensureCatalogMapInitialized();
  };

  window.kidsMapOpenCatalogMap = function () {
    setCatalogMapOpen(true);
  };

  initCatalogMapUi();
})();
