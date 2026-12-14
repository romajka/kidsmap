(function () {
  const BRAND_MARKER_COLOR = "#136f38";
  const BRAND_MARKER_INNER_COLOR = "#a8d59b";
  const SCRIPT_CONFIG = (function () {
    const scriptEl = document.currentScript;
    if (!scriptEl) return {};

    return {
      googleMapsSrc: (scriptEl.dataset.homeMapGoogleSrc || "").trim(),
      googleMapsMapId: (scriptEl.dataset.homeMapGoogleMapId || "").trim(),
      overlayCss: (scriptEl.dataset.homeMapOverlayCss || "").trim(),
      providerCss: (scriptEl.dataset.homeMapProviderCss || "").trim(),
      loaderCss: (scriptEl.dataset.homeMapLoaderCss || "").trim(),
      loaderSrc: (scriptEl.dataset.homeMapLoaderSrc || "").trim(),
      leafletCss: (scriptEl.dataset.homeMapLeafletCss || "").trim(),
      leafletCssIntegrity: (scriptEl.dataset.homeMapLeafletCssIntegrity || "").trim(),
      leafletJs: (scriptEl.dataset.homeMapLeafletJs || "").trim(),
      leafletJsIntegrity: (scriptEl.dataset.homeMapLeafletJsIntegrity || "").trim(),
      routeLabel: (scriptEl.dataset.homeMapRouteLabel || "Route").trim(),
      unavailableLabel: (scriptEl.dataset.homeMapUnavailableLabel || "Map is temporarily unavailable.").trim(),
      tilesUnavailableLabel: (scriptEl.dataset.homeMapTilesUnavailableLabel || "The map background is temporarily unavailable.").trim(),
    };
  })();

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

  function normalizeValue(value) {
    return String(value || "").trim();
  }

  function normalizeLocaleSearch(value) {
    const translitMap = {
      "ə": "e",
      "Ə": "e",
      "ı": "i",
      "I": "i",
      "İ": "i",
      "ö": "o",
      "Ö": "o",
      "ü": "u",
      "Ü": "u",
      "ş": "s",
      "Ş": "s",
      "ç": "c",
      "Ç": "c",
      "ğ": "g",
      "Ğ": "g"
    };

    return normalizeValue(value)
      .replace(/[ƏəIİıÖöÜüŞşÇçĞğ]/g, function (char) {
        return translitMap[char] || char;
      })
      .toLocaleLowerCase()
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "");
  }

  function normalizeSearch(value) {
    return normalizeLocaleSearch(value);
  }

  function parsePlaces() {
    const dataEl = document.getElementById("home-map-data");
    if (!dataEl) return [];

    try {
      const points = JSON.parse(dataEl.textContent || "[]");
      const iconData = document.getElementById("home-map-data-icons");
      return iconData ? restorePlaceIcons(points, JSON.parse(iconData.textContent)) : points;
    } catch (_error) {
      return [];
    }
  }

  function restorePlaceIcons(points, icons) {
    if (!Array.isArray(icons)) return points;

    function restoreIcon(row) {
      if (Number.isInteger(row.category_icon_svg)) {
        row.category_icon_svg = icons[row.category_icon_svg] ?? "";
      }
    }
    for (const point of points) {
      restoreIcon(point);
      if (Array.isArray(point.members)) point.members.forEach(restoreIcon);
    }
    return points;
  }

  function getFilterState() {
    const params = currentHomeMapParams();
    return {
      query: normalizeSearch(params.get("q")),
      category: normalizeValue(params.get("category")),
      district: normalizeValue(params.get("district")),
      metro: normalizeValue(params.get("metro")),
      age: normalizeValue(params.get("age")),
      age_from: normalizeValue(params.get("age_from")),
      age_to: normalizeValue(params.get("age_to")),
    };
  }

  function isPlaceInBaku(place) {
    // The payload supplies a canonical location key; addresses and map bounds
    // are not evidence of a district (e.g. Sumgait also lies in the old bbox).
    const district = normalizeValue(place && place.district).toLowerCase();
    return district === "baku" || district.startsWith("baku_");
  }

  function pointMembers(point) {
    if (!Array.isArray(point.members)) return [point];
    // Members in the point's category inherit its icon SVG (sent once per point).
    return point.members.map(member => (member.category_icon_svg || !point.category_icon_svg || member.category_code !== point.category_code)
      ? member : Object.assign({}, member, {category_icon_svg: point.category_icon_svg}));
  }

  function businessCount(points) {
    return points.reduce((count, point) => count + pointMembers(point).length, 0);
  }

  let appliedHomeMapParams = null;

  function readHomeMapForm(form) {
    return new URLSearchParams(form ? new FormData(form) : undefined);
  }

  function currentHomeMapParams() {
    return appliedHomeMapParams ?? readHomeMapForm(document.querySelector("[data-home-map-filter-form]"));
  }

  async function fetchFilteredPoints(signal, params = currentHomeMapParams()) {
    const mapEl = document.getElementById("home-map");
    const response = await fetch(mapEl.dataset.mapEndpoint + "?" + params.toString(), {
      signal: signal, credentials: "same-origin", headers: {Accept: "application/json"},
    });
    if (!response.ok) throw new Error("Map filter request failed");
    const payload = await response.json();
    return payload.points.filter(hasValidCoordinates);
  }

  function serverFilterUpdater(apply, closePopup, onError) {
    let controller = null;
    let generation = 0;
    return async function () {
      const current = ++generation;
      if (controller) controller.abort();
      controller = new AbortController();
      closePopup();
      apply([]);
      try {
        const points = await fetchFilteredPoints(controller.signal);
        if (current === generation) apply(points);
      } catch (error) {
        if (current !== generation || error.name === "AbortError") return;
        apply([]);
        onError();
      }
    };
  }

  function interpolateAgeLabel(template, from, to) {
    return String(template || "")
      .replaceAll("{from}", String(from === null || from === undefined ? "" : from))
      .replaceAll("{to}", String(to === null || to === undefined ? "" : to));
  }

  function formatAgeBadge(place, labels) {
    const from = place.age_from;
    const to = place.age_to;
    if (from !== null && from !== undefined && to !== null && to !== undefined) {
      return interpolateAgeLabel(labels.range, from, to);
    } else if (from !== null && from !== undefined) {
      return interpolateAgeLabel(labels.from, from, to);
    } else if (to !== null && to !== undefined) {
      return interpolateAgeLabel(labels.to, from, to);
    }
    return "";
  }

  function loadHomeMapPhoneStyles() {
    window.KidsMapLoadDeferredStyle?.(document.getElementById("home-phone-styles"));
  }

  function renderPopupContent(point, detailsLabel, ageLabels) {
    return '<div class="home-map-popup-members">' +
      pointMembers(point).map(place => renderMemberPopup(place, detailsLabel, ageLabels)).join("") + "</div>";
  }

  function renderMemberPopup(place, detailsLabel, ageLabels) {
    const placeUrl = safeHomeMapUrl(place.url, false) || "#";
    const imageUrl = safeHomeMapUrl(place.image_url, true);
    const ageBadgeText = place.age || "";
    const priceBadgeText = place.price || "";
    const categoryName = place.category || "";
    const categoryColor = place.category_color_text || "var(--brand-turf)";

    const imageHtml = imageUrl
      ? '<a class="home-map-popup-thumb-link" href="' +
      escapeHtml(placeUrl) +
      '">' +
      '<img class="home-map-popup-thumb-blur" src="' +
      escapeHtml(imageUrl) +
      '" alt="" aria-hidden="true" />' +
      '<img class="home-map-popup-thumb" src="' +
      escapeHtml(imageUrl) +
      '" alt="' +
      escapeHtml(place.name || "") +
      '" loading="lazy" decoding="async" />' +
      (priceBadgeText ? '<span class="home-map-popup-price">' + escapeHtml(priceBadgeText) + "</span>" : "") +
      '<div class="home-map-popup-badges">' +
      (categoryName
        ? '<span class="home-map-popup-badge-cat" style="color: ' +
        escapeHtml(categoryColor) +
        ';">' +
        escapeHtml(categoryName) +
        "</span>"
        : "") +
      (ageBadgeText ? '<span class="home-map-popup-badge-age">' + escapeHtml(ageBadgeText) + "</span>" : "") +
      "</div>" +
      "</a>"
      : '<div class="home-map-popup-no-thumb-header">' +
      '<div class="home-map-popup-badges home-map-popup-badges-standalone">' +
      (categoryName
        ? '<span class="home-map-popup-badge-cat" style="color: ' +
        escapeHtml(categoryColor) +
        ';">' +
        escapeHtml(categoryName) +
        "</span>"
        : "") +
      (ageBadgeText ? '<span class="home-map-popup-badge-age">' + escapeHtml(ageBadgeText) + "</span>" : "") +
      "</div>" +
      "</div>";

    const displayAddress = place.address || place.district_label || place.district || "";
    const addressHtml = displayAddress
      ? '<div class="home-map-popup-info-row">' +
      '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" class="popup-info-icon"><path d="M21 10c0 7-9 13-9 13s-9-6-9-13a9 9 0 0 1 18 0z"></path><circle cx="12" cy="10" r="3"></circle></svg>' +
      '<span class="home-map-popup-info-text">' +
      escapeHtml(displayAddress) +
      "</span>" +
      "</div>"
      : "";

    const scheduleHtml = place.schedule
      ? '<div class="home-map-popup-info-row">' +
      '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" class="popup-info-icon"><circle cx="12" cy="12" r="10"></circle><polyline points="12 6 12 12 16 14"></polyline></svg>' +
      '<span class="home-map-popup-info-text">' +
      escapeHtml(place.schedule) +
      "</span>" +
      "</div>"
      : "";

    let offersHtml = "";
    if (Array.isArray(place.matched_offers) && place.matched_offers.length > 0) {
      offersHtml = '<div class="home-map-popup-offers">' +
        place.matched_offers.map(offer => {
          const offerUrl = safeHomeMapUrl(offer.url, false);
          const titleTag = offerUrl
            ? '<a class="home-map-popup-offer-link" href="' + escapeHtml(offerUrl) + '">' + escapeHtml(offer.name) + '</a>'
            : '<span class="home-map-popup-offer-name">' + escapeHtml(offer.name) + '</span>';
          const groups = (Array.isArray(offer.groups) && offer.groups.length > 0)
            ? '<div class="home-map-popup-groups">' + offer.groups.map(g => '<span class="home-map-popup-group-tag">' + escapeHtml(g.name) + '</span>').join("") + '</div>'
            : '';
          return '<div class="home-map-popup-offer-item">' + titleTag + groups + '</div>';
        }).join("") +
        '</div>';
    }

    const routeHtml = (Number.isFinite(place.lat) && Number.isFinite(place.lng))
      ? '<a class="home-map-popup-route-link" target="_blank" rel="noopener noreferrer" href="https://www.google.com/maps/dir/?api=1&amp;destination=' + encodeURIComponent(place.lat + ',' + place.lng) + '">' +
        '<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" class="popup-info-icon"><polygon points="3 11 22 2 13 21 11 13 3 11"/></svg>' +
        '<span>' + escapeHtml(SCRIPT_CONFIG.routeLabel || "Route") + '</span>' +
        '</a>'
      : "";

    const phoneHtml = (place.has_phone || place.has_whatsapp)
      ? window.kidsMapPhoneButton(place.id, "home-map-popup-phone-link", !place.has_phone && place.has_whatsapp)
      : "";

    const actionsRowHtml = (routeHtml || phoneHtml)
      ? '<div class="home-map-popup-actions-row">' + routeHtml + phoneHtml + '</div>'
      : "";

    return (
      '<div class="home-map-popup">' +
      imageHtml +
      '<div class="home-map-popup-body">' +
      '<a href="' +
      escapeHtml(placeUrl) +
      '" class="home-map-popup-title-link">' +
      '<strong class="home-map-popup-title" lang="' + escapeHtml(place.content_language || '') + '">' +
      escapeHtml(place.name) +
      "</strong>" +
      "</a>" +
      (place.translation_fallback ? '<p class="meta" data-translation-fallback>' + escapeHtml(place.translation_label || 'AZ') + '</p>' : '') +
      '<div class="home-map-popup-details">' +
      (place.age_note ? '<p class="home-map-popup-age-note">' + escapeHtml(place.age_note) + "</p>" : "") +
      addressHtml +
      offersHtml +
      scheduleHtml +
      actionsRowHtml +
      "</div>" +
      '<a class="home-map-popup-link-btn" href="' +
      escapeHtml(placeUrl) +
      '">' +
      escapeHtml(detailsLabel) +
      ' <span class="arrow">→</span>' +
      "</a>" +
      "</div>" +
      "</div>"
    );
  }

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
      '<circle cx="19" cy="18" r="11" fill="' + bg + '" />' +
      buildMarkerGlyph(place, text) +
      '</svg>';
  }

  function buildGoogleMarkerIcon(place) {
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

  function renderMapUnavailable(mapEl, mapNoteEl) {
    if (!mapEl) return;
    const preview = mapEl.closest("[data-home-map-preview]");
    if (preview) {
      preview.classList.remove("is-live");
      preview.dataset.mapUnavailable = "1";
      mapEl.inert = true;
      const loading = preview.querySelector("[data-home-map-loading]");
      if (loading) loading.textContent = "";
      const status = preview.querySelector(".home-map-preview-status");
      if (status) status.hidden = false;
      return;
    }
    const catalogUrl = mapEl.dataset.catalogUrl || "/catalog/";
    const catalogLabel = mapEl.dataset.catalogLabel || "Открыть каталог";
    const msg = escapeHtml(SCRIPT_CONFIG.unavailableLabel);
    mapEl.innerHTML =
      '<div class="home-map-empty">' +
        '<div class="home-map-empty-inner">' +
          '<div class="home-map-empty-icon" aria-hidden="true">' +
            '<svg width="30" height="30" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">' +
              '<path d="M21 10c0 7-9 13-9 13s-9-6-9-13a9 9 0 0 1 18 0z"></path>' +
              '<circle cx="12" cy="10" r="3"></circle>' +
            '</svg>' +
          '</div>' +
          '<p class="home-map-empty-title">' + msg + '</p>' +
          '<a class="home-map-empty-action" href="' + escapeHtml(catalogUrl) + '">' +
            '<span>' + escapeHtml(catalogLabel) + '</span>' +
            '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><line x1="7" y1="17" x2="17" y2="7"></line><polyline points="7 7 17 7 17 17"></polyline></svg>' +
          '</a>' +
        '</div>' +
      '</div>';
    setMapNote(mapNoteEl, "", true);
  }

  function loadStylesheet(href, integrity, after) {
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
      if (after) after.after(link);
      else document.head.appendChild(link);
    });
  }

  function loadScript(href, { integrity, referrerPolicy } = {}) {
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
      if (referrerPolicy) script.referrerPolicy = referrerPolicy;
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

  function buildSharedState(mapEl, mapNoteEl) {
    const places = parsePlaces();
    const validPlaces = places.filter(function (place) {
      return typeof place.lat === "number" && typeof place.lng === "number";
    });

    return {
      places: validPlaces,
      awaitingPlaces: mapEl.hasAttribute("data-home-map-deferred"),
      detailsLabel: mapEl.dataset.detailsLabel || "Details",
      ageLabels: {
        range: mapEl.dataset.ageRangeLabel || "{from}–{to}",
        from: mapEl.dataset.ageFromLabel || "{from}+",
        to: mapEl.dataset.ageToLabel || "0–{to}",
      },
      mapEl: mapEl,
      mapNoteEl: mapNoteEl,
    };
  }

  function setMapNote(mapNoteEl, emptyLabel, hasVisiblePlaces) {
    if (!mapNoteEl) return;
    mapNoteEl.hidden = hasVisiblePlaces;
    mapNoteEl.textContent = hasVisiblePlaces ? "" : emptyLabel || "";
  }

  let homePaging = null;
  let homeExplorer = null;
  let homeSelectionGeneration = 0;
  function updateLiveCount(count) {
    if (homePaging) count = homePaging.count;
    const counterEls = document.querySelectorAll("[data-home-map-live-count]");
    counterEls.forEach(function (el) {
      if (el.textContent.trim() === String(count)) return;
      el.textContent = count;
      if (typeof el.animate === "function" &&
          !window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
        el.getAnimations().forEach(function (animation) { animation.cancel(); });
        el.animate([{ opacity: 0.45 }, { opacity: 1 }], { duration: 180, easing: "ease-out" });
      }
    });
  }

  let pendingFocusPlaceId = null;
  let activeMapFocusHandler = null;
  let loadMapProvider = null;

  function scrollToMap({focus = false} = {}) {
    const mapSection = document.getElementById("home-map-section");
    if (mapSection) {
      if (focus) mapSection.focus({preventScroll: true});
      loadMapProvider?.();
      mapSection.scrollIntoView({
        behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth",
        block: "start"
      });
      mapSection.classList.remove("is-highlighted");
      void mapSection.offsetWidth;
      mapSection.classList.add("is-highlighted");
    }
  }

  function requestFocusPlace(placeId, {scroll = true} = {}) {
    const generation = ++homeSelectionGeneration;
    homeExplorer?.showMap();
    if (scroll) scrollToMap();
    if (typeof activeMapFocusHandler === "function" && !homeExplorer?.awaitingPlaces) {
      activeMapFocusHandler(placeId, generation);
    } else {
      pendingFocusPlaceId = placeId;
      loadMapProvider?.();
    }
  }
  window.kidsMapFocusPlaceOnHomeMap = requestFocusPlace;

  function highlightMatch(text, query) {
    if (!text) return "";
    if (!query) return escapeHtml(text);

    const normText = normalizeSearch(text);
    const normQ = normalizeSearch(query);
    const idx = normText.indexOf(normQ);
    if (idx === -1) {
      return escapeHtml(text);
    }
    const matchLen = query.length;
    const before = text.slice(0, idx);
    const matched = text.slice(idx, idx + matchLen);
    const after = text.slice(idx + matchLen);
    return escapeHtml(before) + "<b>" + escapeHtml(matched) + "</b>" + escapeHtml(after);
  }

  function initHomeSearchAutocomplete(updateMap) {
    const form = document.querySelector("[data-home-map-filter-form]");
    if (!form) return;

    const queryInput = form.querySelector('[name="q"]');
    const autocompleteEl = document.getElementById("home-search-autocomplete");
    if (!queryInput || !autocompleteEl) return;

    const listEl = autocompleteEl.querySelector("[data-hs-ac-list]");
    const emptyEl = autocompleteEl.querySelector("[data-hs-ac-empty]");
    const footerEl = autocompleteEl.querySelector("[data-hs-ac-footer]");
    const showAllBtn = autocompleteEl.querySelector("[data-hs-ac-show-all]");
    const showAllText = autocompleteEl.querySelector("[data-hs-ac-show-all-text]");
    const clearBtn = form.querySelector("[data-home-search-clear]");

    let allPlaces = parsePlaces().flatMap(pointMembers);
    let autocompleteGeneration = 0;
    let selectedIndex = -1;
    let currentMatches = [];
    let autocompleteController = null;
    let autocompleteTimer = null;
    const statusEl = autocompleteEl.querySelector('[data-hs-ac-status]');
    queryInput.setAttribute('role', 'combobox');
    queryInput.setAttribute('aria-autocomplete', 'list');
    queryInput.setAttribute('aria-controls', 'home-search-options');
    queryInput.setAttribute('aria-expanded', 'false');

    function hideAutocomplete() {
      autocompleteGeneration += 1;
      window.clearTimeout(autocompleteTimer);
      autocompleteController?.abort();
      autocompleteEl.hidden = true;
      queryInput.setAttribute('aria-expanded', 'false');
      queryInput.removeAttribute('aria-activedescendant');
      selectedIndex = -1;
    }

    function fitAutocompleteToViewport() {
      if (autocompleteEl.hidden || !window.visualViewport) return;
      const viewport = window.visualViewport;
      const top = queryInput.getBoundingClientRect().bottom + 8;
      const available = Math.max(100, viewport.height + viewport.offsetTop - top - 12);
      autocompleteEl.style.setProperty('--suggestions-available-height', available + 'px');
    }
    window.visualViewport?.addEventListener('resize', fitAutocompleteToViewport);
    window.visualViewport?.addEventListener('scroll', fitAutocompleteToViewport);

    async function showAutocomplete(generation, stylesReady) {
      autocompleteController?.abort();
      autocompleteController = new AbortController();
      const q = normalizeSearch(queryInput.value);
      if (!q) {
        hideAutocomplete();
        return;
      }

      try {
        const points = await fetchFilteredPoints(autocompleteController.signal, readHomeMapForm(form));
        if (stylesReady && !await stylesReady) return;
        if (generation !== autocompleteGeneration || q !== normalizeSearch(queryInput.value)) return;
        allPlaces = points.flatMap(pointMembers);
        currentMatches = allPlaces;
      } catch (error) {
        if (error.name === 'AbortError' || (stylesReady && !await stylesReady) || generation !== autocompleteGeneration) return;
        autocompleteEl.setAttribute('aria-busy', 'false');
        if (statusEl) { statusEl.hidden = false; statusEl.textContent = autocompleteEl.dataset.labelError || 'Could not load results'; }
        return;
      }

      autocompleteEl.setAttribute('aria-busy', 'false');
      if (statusEl) statusEl.hidden = true;
      queryInput.setAttribute('aria-expanded', 'true');

      selectedIndex = -1;

      if (!currentMatches.length) {
        if (listEl) listEl.innerHTML = "";
        if (emptyEl) emptyEl.hidden = false;
        if (footerEl) footerEl.hidden = true;
        autocompleteEl.hidden = false;
        return;
      }

      if (emptyEl) emptyEl.hidden = true;

      const displayList = currentMatches.slice(0, 7);
      if (listEl) {
        listEl.innerHTML = displayList.map(function (place, idx) {
          const iconHtml = place.category_icon_svg
            ? place.category_icon_svg
            : (place.category_icon_url
              ? '<img src="' + escapeHtml(place.category_icon_url) + '" alt="" />'
              : '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/></svg>');

          const ageBadge = formatAgeBadge(place, {
            range: "{from}–{to}",
            from: "{from}+",
            to: "0–{to}"
          }) || place.age || "";

          const highlightedName = highlightMatch(place.name, queryInput.value);
          const imageUrl = safeHomeMapUrl(place.image_url, true);

          return (
            '<li role="option" aria-selected="false" id="home-search-option-' + idx + '" class="hs-ac-item" data-place-id="' + escapeHtml(place.id || place.url || place.name) + '" data-index="' + idx + '">' +
              '<div class="hs-ac-item-cover" aria-hidden="true">' +
                '<span class="hs-ac-item-icon">' + iconHtml + '</span>' +
                (imageUrl ? '<img class="hs-ac-item-photo" src="' + escapeHtml(imageUrl) + '" alt="" decoding="async" />' : '') +
              '</div>' +
              '<div class="hs-ac-item-content">' +
                '<div class="hs-ac-item-top">' +
                  '<span class="hs-ac-item-name">' + highlightedName + '</span>' +
                  (place.price ? '<span class="hs-ac-item-price">' + escapeHtml(place.price) + '</span>' : '') +
                '</div>' +
                '<div class="hs-ac-item-meta">' +
                  (place.category ? '<span class="hs-ac-item-cat">' + escapeHtml(place.category) + '</span>' : '') +
                  (place.district_label ? '<span class="hs-ac-item-sep">•</span><span class="hs-ac-item-dist">' + escapeHtml(place.district_label) + '</span>' : '') +
                  (ageBadge ? '<span class="hs-ac-item-sep">•</span><span class="hs-ac-item-age">' + escapeHtml(ageBadge) + '</span>' : '') +
                '</div>' +
              '</div>' +
            '</li>'
          );
        }).join('');
        listEl.querySelectorAll('.hs-ac-item-photo').forEach(function (img) {
          img.addEventListener('error', function () { img.hidden = true; });
        });
      }

      if (currentMatches.length && footerEl && showAllText) {
        footerEl.hidden = false;
        const pattern = autocompleteEl.dataset.labelShowAll || "Все результаты";
        showAllText.textContent = pattern.replace("{count}", String(currentMatches.length));
      } else if (footerEl) {
        footerEl.hidden = true;
      }

      autocompleteEl.hidden = false;
      fitAutocompleteToViewport();
    }

    function selectPlaceById(placeId) {
      const place = allPlaces.find(function (p) {
        return (placeId && String(p.id) === String(placeId)) ||
               (p.url && p.url === placeId) ||
               (p.name && p.name === placeId);
      });
      if (!place) return;

      hideAutocomplete();
      queryInput.value = place.name;
      if (clearBtn) clearBtn.hidden = false;
      pendingFocusPlaceId = place.id;
      homeExplorer?.showMap();
      if (typeof updateMap === "function") {
        updateMap();
      }
      queryInput.blur();
    }

    function scheduleAutocomplete(event) {
      hideAutocomplete();
      if (event?.isComposing || !normalizeSearch(queryInput.value)) return;
      currentMatches = []; selectedIndex = -1;
      if (listEl) listEl.replaceChildren();
      if (emptyEl) emptyEl.hidden = true;
      if (footerEl) footerEl.hidden = true;
      if (statusEl) { statusEl.hidden = false; statusEl.textContent = autocompleteEl.dataset.labelLoading || 'Searching…'; }
      autocompleteEl.setAttribute('aria-busy', 'true');
      const generation = autocompleteGeneration;
      const stylesReady = window.KidsMapLoadSearchStyles?.();
      function showLoading(ready) {
        if (!ready || generation !== autocompleteGeneration) return;
        autocompleteEl.hidden = false;
        queryInput.setAttribute('aria-expanded', 'true');
        fitAutocompleteToViewport();
      }
      if (stylesReady) stylesReady.then(showLoading);
      else showLoading(true);
      autocompleteTimer = window.setTimeout(() => showAutocomplete(generation, stylesReady), 180);
    }
    queryInput.addEventListener('input', scheduleAutocomplete);
    queryInput.addEventListener('compositionend', scheduleAutocomplete);
    if (document.activeElement === queryInput && queryInput.value.trim()) scheduleAutocomplete();
    clearBtn?.addEventListener('click', hideAutocomplete);
    form.addEventListener('submit', hideAutocomplete);

    queryInput.addEventListener("focus", function () {
      if (queryInput.value.trim()) {
        scheduleAutocomplete();
      } else {
        window.KidsMapLoadSearchStyles?.();
      }
    });

    if (listEl) {
      listEl.addEventListener("click", function (e) {
        const item = e.target.closest(".hs-ac-item");
        if (item && item.dataset.placeId) {
          selectPlaceById(item.dataset.placeId);
        }
      });
    }

    if (showAllBtn) {
      showAllBtn.addEventListener("click", function () {
        hideAutocomplete();
        if (typeof updateMap === "function") {
          updateMap();
        }
        homeExplorer?.showMap();
        queryInput.blur();
      });
    }

    // Keyboard navigation
    queryInput.addEventListener("keydown", function (e) {
      if (e.key === 'Escape' || e.key === 'Tab') { hideAutocomplete(); return; }
      if (autocompleteEl.hidden) return;

      const items = listEl ? Array.from(listEl.querySelectorAll(".hs-ac-item")) : [];
      if (!items.length) return;

      if (e.key === "ArrowDown") {
        e.preventDefault();
        selectedIndex = (selectedIndex + 1) % items.length;
        updateItemSelection(items);
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        selectedIndex = (selectedIndex - 1 + items.length) % items.length;
        updateItemSelection(items);
      } else if (e.key === "Enter" && selectedIndex >= 0 && items[selectedIndex]) {
        e.preventDefault();
        const selectedPlaceId = items[selectedIndex].dataset.placeId;
        selectPlaceById(selectedPlaceId);
      }
    });

    function updateItemSelection(items) {
      items.forEach(function (el, idx) {
        const isSel = idx === selectedIndex;
        el.classList.toggle("is-selected", isSel);
        el.setAttribute("aria-selected", isSel ? "true" : "false");
        if (isSel) {
          queryInput.setAttribute('aria-activedescendant', el.id);
          el.scrollIntoView({ block: "nearest" });
        }
      });
    }

    document.addEventListener("click", function (e) {
      if (!autocompleteEl.contains(e.target) && e.target !== queryInput) {
        hideAutocomplete();
      }
    });
  }

  function bindHomeMapCategory(form, select, refreshMap) {
    const widget = form.querySelector("[data-home-map-category-widget]");
    if (!widget) return null;
    const picker = widget.querySelector("[data-home-map-categories]");
    const trigger = picker.querySelector("summary");
    const label = trigger.querySelector("[data-home-map-category-label]");
    const icon = trigger.querySelector("[data-home-map-category-icon]");
    const options = Array.from(picker.querySelectorAll("[data-home-map-category]"));
    const clear = widget.querySelector("[data-home-map-category-clear]");
    const defaultLabel = label.textContent.trim();

    function sync() {
      const selected = options.find(option => option.dataset.homeMapCategory === select.value) || options[0];
      for (const option of options) {
        option.setAttribute("aria-pressed", String(option === selected));
      }
      label.textContent = select.value ? selected.querySelector("[data-category-label]").dataset.categoryLabel : defaultLabel;
      const selectedIcon = selected.querySelector("[data-category-icon]");
      icon.replaceChildren(...Array.from(selectedIcon.childNodes, node => node.cloneNode(true)));
      for (const property of ["--map-category-bg", "--map-category-color"]) {
        icon.style.setProperty(property, selectedIcon.style.getPropertyValue(property));
      }
      clear.hidden = !select.value;
      form.classList.toggle("has-category", !!select.value);
    }

    function closeAndFocus() {
      picker.open = false;
      trigger.focus({preventScroll: true});
    }

    function chooseCategory(value) {
      select.value = value;
      closeAndFocus();
      refreshMap();
    }

    for (const option of options) {
      option.addEventListener("click", () => chooseCategory(option.dataset.homeMapCategory));
    }
    clear.addEventListener("click", () => chooseCategory(""));
    picker.addEventListener("keydown", event => {
      if (event.key !== "Escape" || !picker.open) return;
      closeAndFocus();
      event.stopPropagation();
    });
    picker.addEventListener("focusout", event => {
      if (event.relatedTarget && !picker.contains(event.relatedTarget)) picker.open = false;
    });
    document.addEventListener("pointerdown", event => {
      if (picker.open && !picker.contains(event.target)) picker.open = false;
    }, true);
    select.hidden = true;
    widget.hidden = false;
    sync();
    return {sync, close() { picker.open = false; }};
  }

  function bindFilterListeners(updateMap) {
    const form = document.querySelector("[data-home-map-filter-form]");
    if (!form || typeof updateMap !== "function") return;

    // Bind once before the provider loads and swap in its update callback on mount.
    form.kidsMapFilterUpdate = updateMap;
    if (form.dataset.homeFiltersBound === "1") return;
    form.dataset.homeFiltersBound = "1";

    const query = form.querySelector('[name="q"]');
    const clear = form.querySelector("[data-home-search-clear]");
    const district = form.querySelector('[name="district"]');
    const category = form.querySelector('select[name="category"]');
    const ageFrom = form.querySelector('[name="age_from"]');
    const ageTo = form.querySelector('[name="age_to"]');
    const reset = form.querySelector("[data-home-search-reset]");
    const filterToggle = form.querySelector("[data-home-filter-toggle]");
    const extra = form.querySelector("#home-map-extra-filters");
    const badge = form.querySelector("[data-home-filter-badge]");
    const section = form.closest?.("[data-home-map-explorer]");
    const placesMode = section?.querySelector('[data-km-mode][value="places"]');
    const eventsMode = section?.querySelector('[data-km-mode][value="events"]');
    const chips = [...(form.querySelectorAll?.(".home-search-popular-chip") || [])];

    let timer;
    let resetting = false;
    let pendingExtra = null;
    const categoryPicker = bindHomeMapCategory(form, category, refreshMap);
    appliedHomeMapParams = readHomeMapForm(form);

    function syncControls() {
      if (clear) clear.hidden = !query.value;
      categoryPicker?.sync();
      const count = Number(!!district?.value) + Number(!!(ageFrom?.value || ageTo?.value));
      if (badge) {
        badge.hidden = !count;
        badge.textContent = count;
      }
      for (const chip of chips) {
        const code = chip.dataset.popularCategory;
        chip.classList.toggle("is-active", !!code && code === category.value && (chip.dataset.popularQuery || "") === query.value);
      }
    }

    function setExtraOpen(open) {
      if (!extra || !filterToggle) return;
      pendingExtra = null;
      filterToggle.removeAttribute("aria-busy");
      extra.hidden = !open;
      filterToggle.setAttribute("aria-expanded", String(open));
      if (open) categoryPicker?.close();
    }

    function toggleExtra() {
      if (!extra.hidden || pendingExtra) {
        setExtraOpen(false);
        return;
      }

      const anchor = document.querySelector("template[data-home-filter-styles]");
      const styles = window.KidsMapLoadDeferredStyle?.(anchor);
      if (!styles) {
        setExtraOpen(true);
        return;
      }

      const opening = {};
      pendingExtra = opening;
      filterToggle.setAttribute("aria-busy", "true");
      styles.then(() => {
        if (pendingExtra === opening) setExtraOpen(true);
      });
    }

    function dismissExtraOutside(event) {
      if ((pendingExtra || !extra.hidden) && !extra.contains(event.target) && !filterToggle.contains(event.target)) {
        setExtraOpen(false);
      }
    }

    function dismissExtraOnEscape(event) {
      if ((extra.hidden && !pendingExtra) || event.key !== "Escape" || event.defaultPrevented) return;
      event.preventDefault();
      event.stopPropagation();
      setExtraOpen(false);
      filterToggle.focus({preventScroll: true});
    }

    function syncMode() {
      form.hidden = !!eventsMode?.checked;
      if (form.hidden) {
        window.clearTimeout(timer);
        if (query) query.value = appliedHomeMapParams.get("q") || "";
        syncControls();
        categoryPicker?.close();
        setExtraOpen(false);
      }
    }

    function refreshMap() {
      window.clearTimeout(timer);
      if (resetting || [ageFrom, ageTo].some(field => field?.checkValidity && !field.checkValidity())) return;
      appliedHomeMapParams = readHomeMapForm(form);
      syncControls();
      const params = appliedHomeMapParams;
      if (placesMode && !placesMode.checked &&
          ["q", "category", "district", "age_from", "age_to"].some(name => params.get(name)?.trim())) {
        placesMode.checked = true;
        placesMode.dispatchEvent(new Event("change", {bubbles: true}));
      }
      return form.kidsMapFilterUpdate();
    }

    function scheduleRefresh(event) {
      if (clear) clear.hidden = !query.value;
      if (event.isComposing) return;
      window.clearTimeout(timer);
      timer = window.setTimeout(refreshMap, 250);
    }

    query?.addEventListener("input", scheduleRefresh);
    query?.addEventListener("compositionend", scheduleRefresh);
    clear?.addEventListener("click", () => {
      query.value = "";
      query.focus({preventScroll: true});
      refreshMap();
    });
    for (const field of [district, category, ageFrom, ageTo]) {
      field?.addEventListener("change", refreshMap);
    }
    if (filterToggle && extra) {
      filterToggle.hidden = false;
      filterToggle.addEventListener("click", toggleExtra);
      filterToggle.addEventListener("keydown", dismissExtraOnEscape);
      extra.addEventListener("keydown", dismissExtraOnEscape);
      document.addEventListener("pointerdown", dismissExtraOutside, true);
      document.addEventListener("focusin", dismissExtraOutside);
    }
    if (eventsMode) {
      section.querySelectorAll("[data-km-mode]").forEach(mode => mode.addEventListener("change", syncMode));
      syncMode();
    }

    reset?.addEventListener("click", () => {
      resetting = true;
      for (const field of [query, district, category, ageFrom, ageTo]) {
        if (field) field.value = "";
      }
      district?.dispatchEvent(new Event("change", {bubbles: true}));
      resetting = false;
      refreshMap();
    });

    for (const chip of chips) {
      chip.addEventListener("click", event => {
        if (chip.hasAttribute("data-popular-link") || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey || event.button !== 0) return;
        event.preventDefault();
        if (chip.dataset.popularAction === "reset") {
          reset.click();
          return;
        }
        const wasActive = chip.classList.contains("is-active");
        query.value = wasActive ? "" : (chip.dataset.popularQuery || "");
        category.value = wasActive ? "" : chip.dataset.popularCategory;
        setExtraOpen(false);
        filterToggle.focus({preventScroll: true});
        refreshMap();
      });
    }

    form.addEventListener("submit", event => {
      event.preventDefault();
      refreshMap();
    });
    syncControls();
    initHomeSearchAutocomplete(refreshMap);
  }

  function showLiveMap(mapEl) {
    const preview = mapEl.closest("[data-home-map-preview]");
    if (!preview) return;
    delete preview.dataset.mapUnavailable;
    mapEl.inert = false;
    preview.classList.add("is-live");
    const loading = preview.querySelector("[data-home-map-loading]");
    if (loading) loading.textContent = "";
    const status = preview.querySelector(".home-map-preview-status");
    if (status) status.hidden = true;
  }

  // Optional layers (static/js/map_event_layer.js) attach to whichever engine mounted.
  function announceHomeMap(mapEl, detail) {
    mapEl.__kidsMapMounted = detail;
    mapEl.dispatchEvent(new CustomEvent("kidsmap:map-mounted", {detail: detail}));
  }

  // Afisha venue markers join the place clusterer, so places and events never
  // stack as two separate cluster layers. The layer decides which are visible.
  // placeMarkers: the place markers about to be shown. An afisha venue that
  // sits on one of them is merged into that place pin instead of a second pin.
  function homeEventMarkers(mapEl, placeMarkers) {
    const layer = mapEl.__kmEventLayer;
    return layer && typeof layer.visibleMarkers === "function" ? layer.visibleMarkers(placeMarkers || []) : [];
  }
  // Co-located markers that include afisha open the venue sheet (events and
  // places at that point together); places alone keep the place chooser.
  function homeRouteChoice(mapEl, markers, anchor, fallback) {
    const layer = mapEl.__kmEventLayer;
    const events = [];
    markers.forEach(marker => {
      if (marker && marker.__kmEvents) events.push(marker);
      else if (marker && marker.__kmAttached) events.push(marker.__kmAttached);
    });
    if (layer && events.length) {
      layer.openVenue(events, markers.filter(marker => marker && !marker.__kmEvents), anchor);
      return;
    }
    fallback(markers);
  }

  function mountGoogleMap(sharedState) {
    if (!window.google || !window.google.maps || !sharedState) return false;

    const { mapEl, mapNoteEl, places, detailsLabel, ageLabels } = sharedState;
    if (mapEl.dataset.mapInitialized === "1") return true;

    mapEl.dataset.mapInitialized = "1";

    const countryView = window.KidsMapCountryView;
    const mapOptions = {
      center: countryView.center,
      zoom: countryView.zoom,
      mapTypeControl: false,
      streetViewControl: false,
      fullscreenControl: false,
      gestureHandling: "cooperative",
      cameraControl: false,
      zoomControl: true,
      zoomControlOptions: {position: google.maps.ControlPosition.RIGHT_TOP},
      tilt: 0, heading: 0,
    };
    if (SCRIPT_CONFIG.googleMapsMapId) mapOptions.mapId = SCRIPT_CONFIG.googleMapsMapId;
    if (window.KidsMapPins) window.KidsMapPins.applyMapDefaults(mapOptions, SCRIPT_CONFIG.googleMapsMapId);
    const map = new google.maps.Map(mapEl, mapOptions);
    mapEl.__kidsMapGoogle = map; // home_map_fx.js: one-finger panning in full screen
    announceHomeMap(mapEl, {engine: "google", map: map, mapId: SCRIPT_CONFIG.googleMapsMapId});
    const tilesListener = map.addListener("tilesloaded", () => {
      tilesListener.remove();
      if (mapEl.dataset.googleAuthFailed !== "1") showLiveMap(mapEl);
    });
    let initialFitDone = false;
    function fitInitialCountryView() {
      if (initialFitDone || !mapEl.clientWidth || !mapEl.clientHeight) return;
      initialFitDone = true;
      map.fitBounds(countryView.bounds, countryView.padding);
    }
    fitInitialCountryView();
    const infoWindow = new google.maps.InfoWindow();
    // Only the visitor's own pan/zoom re-orders the list; camera moves made by
    // the page (fit, card reveal, popup auto-pan) do not.
    let visitorMovedMap = false;
    map.addListener("dragstart", () => { visitorMovedMap = true; });
    mapEl.addEventListener("wheel", () => { visitorMovedMap = true; }, {passive:true});
    mapEl.addEventListener("touchstart", event => { if (event.touches.length > 1) visitorMovedMap = true; }, {passive:true});
    mapEl.addEventListener("click", event => { if (event.target.closest?.(".gmnoprint button, button.gm-control-active")) visitorMovedMap = true; });
    map.addListener("idle", () => {
      if (!visitorMovedMap) return;
      visitorMovedMap = false;
      const bounds = map.getBounds?.();
      if (!bounds) return;
      homeExplorer?.setViewArea?.({contains:(lat, lng) => Number.isFinite(lat) && Number.isFinite(lng) && bounds.contains({lat, lng})});
    });
    mapEl.addEventListener("kidsmap:home-map-visible", () => {
      google.maps.event?.trigger?.(map, "resize");
      fitInitialCountryView();
    });

    const motion = window.KidsMapGoogleMotion.create(map);
    const choice = window.KidsMapGoogleMotion.chooser(mapEl, openPlace);
    let selectedMarker = null;
    let syncPending = false;
    function closePlace() {
      infoWindow.close();
      motion.select(null);
      selectedMarker = null;
    }
    function openPlace(place, marker) {
      loadHomeMapPhoneStyles();
      homeExplorer?.selectPoint(place);
      motion.cancel();
      choice.close(false);
      selectedMarker = marker;
      motion.select(marker);
      if (window.KidsMapPins) {
        window.KidsMapPins.markVisited(place);
        marker.getElement?.()?.querySelector('.km-pin')?.classList.add('is-visited');
      }
      const reducedMotion = window.KidsMapGoogleMotion.reduced();
      infoWindow.setOptions({maxWidth: Math.min(320, mapEl.clientWidth - 32), disableAutoPan: reducedMotion});
      infoWindow.setContent(renderPopupContent(place, detailsLabel, ageLabels));
      infoWindow.open({anchor: marker, map: map, shouldFocus: false});
      if (google.maps?.event?.addListenerOnce) {
        google.maps.event.addListenerOnce(infoWindow, 'domready', () => {
          const iwD = mapEl.querySelector('.gm-style-iw-d');
          if (!iwD || selectedMarker !== marker) return;
          iwD.scrollTop = 0;
          if (reducedMotion) {
            // Frame the popup and pin together without Google's animated auto-pan.
            const projection = map.getProjection();
            if (!projection) return;
            const point = projection.fromLatLngToPoint(marker.getPosition());
            const pinHeight = marker.getElement()?.offsetHeight || 0;
            point.y -= (iwD.offsetHeight + pinHeight) / (2 * 2 ** map.getZoom());
            map.moveCamera({center: projection.fromPointToLatLng(point)});
          }
        });
      }
    }
    infoWindow.addListener('closeclick', () => { const marker = selectedMarker; motion.select(null); selectedMarker = null; marker?.getElement?.().focus(); });
    map.addListener('click', () => { closePlace(); choice.close(false); });
    map.addListener('zoom_changed', () => { closePlace(); choice.close(false); });
    mapEl.addEventListener('keydown', event => {
      if (event.key === 'Escape' && selectedMarker) {
        const marker = selectedMarker; closePlace(); marker.getElement?.().focus();
      }
    });
    const previousClusterKeys = new Set();

    // ── Cluster Group ────────────────────────────────────────────────────────
    let markerCluster = null;
    if (window.markerClusterer && window.markerClusterer.MarkerClusterer && !window.markerClusterer.dummy) {
      var clusterAlgorithm = (window.markerClusterer.SuperClusterAlgorithm)
        // Keep a single nearby pin out of the visual footprint of a cluster.
        // 72 px keeps a count badge off neighbouring pins while letting nearby
        // places show as pins one zoom level earlier.
        ? new window.markerClusterer.SuperClusterAlgorithm({ maxZoom: 18, radius: 72 })
        : undefined;
      markerCluster = new window.markerClusterer.MarkerClusterer({
        map: map,
        markers: [],
        algorithm: clusterAlgorithm,
        renderer: {
          render: function (cluster, stats, mapInstance) {
            const position = cluster.position;
            const visual = window.KidsMapPins ? window.KidsMapPins.cluster(cluster.markers) : null;
            const count = visual ? visual.total : cluster.count;
            const size = visual ? visual.size : 54;
            const svg = buildGoogleClusterSvg(count);
            const key = cluster.markers.map(m => m.__kidsMapPointKey || m.__kidsMapPlace?.id || m.__kidsMapPlace?.url).sort().join('|');
            const skipEntrance = previousClusterKeys.has(key);
            previousClusterKeys.add(key);
            return window.kidsMapCreateGoogleMarker({
              position: position,
              title: window.KidsMapGoogleMotion.clusterTitle(count),
              publicVisual: true, ownerMap: map, skipEntrance: skipEntrance,
              visual: visual && visual.element, visualKind: "cluster",
              icon: {
                url: "data:image/svg+xml;charset=UTF-8," + encodeURIComponent(svg),
                scaledSize: new google.maps.Size(size, size),
                anchor: new google.maps.Point(size / 2, size / 2),
              },
              zIndex: 1000000 + count,
              mapId: SCRIPT_CONFIG.googleMapsMapId,
            });
          }
        },
        onClusterClick: function (event, cluster) {
          closePlace(); choice.close(false);
          motion.expand(cluster, markers => homeRouteChoice(mapEl, markers, cluster.marker, list => choice.show(list, cluster.marker)));
        },
      });
    }

    // ── Build markers ───────────────────────────────────────────────────────
    const markerItems = [];

    function markerKey(place) {
      return String(place.key || place.url || place.id || (place.lat + "," + place.lng));
    }

    function rebuildMarkers(points) {
      // Keep markers whose point is unchanged: no flicker, no re-entrance.
      const previous = new Map(markerItems.map(item => [item.key, item]));
      markerItems.length = 0;
    points.forEach(function (place) {
      if (!hasValidCoordinates(place)) return;
      const key = markerKey(place);
      const signature = JSON.stringify(place);
      const kept = previous.get(key);
      if (kept && kept.signature === signature) {
        previous.delete(key);
        markerItems.push(kept);
        return;
      }
      const position = {lat: place.lat, lng: place.lng};
      const marker = window.kidsMapCreateGoogleMarker({
        position: position,
        title: place.name || "",
        icon: buildGoogleMarkerIcon(place),
        visual: window.KidsMapPins ? window.KidsMapPins.placePin(place) : null,
        publicVisual: true, ownerMap: map,
        mapId: SCRIPT_CONFIG.googleMapsMapId,
      });

      marker.__kidsMapPlace = place;
      marker.__kidsMapPointKey = place.key;
      marker.addListener("click", function () {
        if (marker.__kmAttached && mapEl.__kmEventLayer) {
          closePlace(); motion.cancel(); choice.close(false);
          mapEl.__kmEventLayer.openVenue([marker.__kmAttached], [marker]);
          return;
        }
        const peers = markerItems.filter(item => visibleMarkers.has(item.marker) && item.position.lat === place.lat && item.position.lng === place.lng).map(item => item.marker);
        if (peers.length > 1 || (Array.isArray(place.members) && place.members.length > 1)) {
          closePlace();
          motion.cancel();
          choice.show(peers.length > 1 ? peers : [marker], marker);
        } else {
          openPlace(place, marker);
        }
      });

      markerItems.push({
        key: key,
        signature: signature,
        marker: marker,
        place: place,
        position: position,
      });
    });
      previous.forEach(item => item.marker.setMap(null));
    }
    rebuildMarkers(places);
    sharedState.applyPage = points => { closePlace(); motion.cancel(); choice.close(false); rebuildMarkers(points); _doSync(); };
    mapEl.addEventListener("kidsmap:layers-change", () => { if (mapEl.dataset.kmPlaces === "off") closePlace(); syncVisibleMarkers(); });
    mapEl.addEventListener("kidsmap:events-ready", () => syncVisibleMarkers());

    // ── Core sync ───────────────────────────────────────────────────────────
    function syncVisibleMarkers() {
      if (syncPending) return;
      syncPending = true;
      window.setTimeout(function () {
        syncPending = false;
        _doSync();
      }, 0);
    }

    const updateMembership = markerCluster ? window.KidsMapGoogleMotion.membership(markerCluster) : null;
    let visibleMarkers = new Set();
    function _doSync() {
      const filters = getFilterState();
      const placesHidden = mapEl.dataset.kmPlaces === "off";
      const placeMarkers = placesHidden ? [] : markerItems.map(item => item.marker);
      mapEl.__kmPlaceMarkerList = placeMarkers;
      const activeMarkers = placeMarkers.concat(homeEventMarkers(mapEl, placeMarkers));
      const next = new Set(activeMarkers);
      if (selectedMarker && !next.has(selectedMarker)) closePlace();
      if (updateMembership) updateMembership(activeMarkers);
      else {
        visibleMarkers.forEach(marker => { if (!next.has(marker)) marker.setMap(null); });
        next.forEach(marker => { if (!visibleMarkers.has(marker)) marker.setMap(map); });
      }
      visibleMarkers = next;
      setMapNote(mapNoteEl, mapEl.dataset.emptyLabel || '', sharedState.awaitingPlaces || placesHidden || activeMarkers.length > 0);
      updateLiveCount(businessCount(markerItems.map(item => item.place)));
    }
    function syncVisibleMarkersFromFilter() {
      updateFromServer();
    }
    const updateFromServer = homePaging ? () => homePaging.replace() : serverFilterUpdater(points => {
      homeExplorer?.setPoints(points);
      rebuildMarkers(points);
      _doSync();
      if (pendingFocusPlaceId && points.length) {
        const target = pendingFocusPlaceId;
        pendingFocusPlaceId = null;
        activeMapFocusHandler(target);
      }
    }, () => { closePlace(); motion.cancel(); choice.close(false); }, () => {
      setMapNote(mapNoteEl, SCRIPT_CONFIG.unavailableLabel, false);
    });

    const filterForm = document.querySelector('[data-home-map-filter-form]');
    if (filterForm) filterForm.addEventListener('input', () => { closePlace(); motion.cancel(); choice.close(false); });
    bindFilterListeners(syncVisibleMarkersFromFilter);
    syncVisibleMarkers();

    function focusGooglePlace(placeId, generation) {
      const request = generation === undefined ? ++homeSelectionGeneration : generation;
      const item = markerItems.find(function (m) {
        return (placeId && pointMembers(m.place).some(member => String(member.id) === String(placeId))) ||
               (m.place.url && m.place.url === placeId) ||
               (m.place.name && m.place.name === placeId);
      });
      if (!item) return;

      if (!visibleMarkers.has(item.marker)) {
        item.marker.setMap(map);
      }
      const reveal = function () {
        if (request !== homeSelectionGeneration || !markerItems.includes(item)) return;
        openPlace(item.place, item.marker);
      };
      const center = map.getCenter?.();
      const alreadyVisible = center && center.lat() === item.place.lat && center.lng() === item.place.lng && map.getZoom() >= 18 && item.marker.getElement?.()?.isConnected;
      if (alreadyVisible) reveal();
      else {
        // Clusterer renders on idle; listen before moving the camera.
        if (google.maps.event?.addListenerOnce) google.maps.event.addListenerOnce(map, "idle", reveal);
        map.setCenter({lat:item.place.lat,lng:item.place.lng});
        map.setZoom(18);
        if (!google.maps.event?.addListenerOnce) reveal();
      }
    }

    activeMapFocusHandler = focusGooglePlace;
    if (pendingFocusPlaceId && !sharedState.awaitingPlaces) {
      const targetId = pendingFocusPlaceId;
      const generation = homeSelectionGeneration;
      pendingFocusPlaceId = null;
      window.setTimeout(function () {
        if (generation === homeSelectionGeneration) focusGooglePlace(targetId, generation);
      }, 0);
    }

    return true;
  }

  // ── Coordinate helpers ──────────────────────────────────────────────────────

  function hasValidCoordinates(place) {
    if (!place) return false;
    const lat = place.lat, lng = place.lng;
    if (!Number.isFinite(lat) || !Number.isFinite(lng)) return false;
    if (Math.abs(lat) < 0.001 && Math.abs(lng) < 0.001) return false; // null-island
    if (lat < -90 || lat > 90 || lng < -180 || lng > 180) return false;
    return true;
  }

  function hasActiveFilters(filters) {
    return !!(filters.query || filters.category || filters.district || filters.metro || filters.age || filters.age_from || filters.age_to);
  }

  // Baku bounding box — used to choose fitBounds maxZoom
  var BAKU_LAT_MIN = 40.28, BAKU_LAT_MAX = 40.55;
  var BAKU_LNG_MIN = 49.65, BAKU_LNG_MAX = 50.15;

  function allInBaku(items) {
    return items.every(function (item) {
      return item.place.lat >= BAKU_LAT_MIN && item.place.lat <= BAKU_LAT_MAX &&
        item.place.lng >= BAKU_LNG_MIN && item.place.lng <= BAKU_LNG_MAX;
    });
  }

  // ── Leaflet map ─────────────────────────────────────────────────────────────

  function loadHomeMapTile(tile, url, done) {
    const controller = new AbortController();
    let objectUrl = null;
    let cancelled = false;
    let finished = false;
    const timeout = window.setTimeout(() => controller.abort(), 15000);
    function release() {
      if (objectUrl) URL.revokeObjectURL(objectUrl);
      objectUrl = null;
    }
    function finish(error) {
      if (cancelled || finished) return;
      finished = true;
      window.clearTimeout(timeout);
      release();
      done(error, tile);
    }
    tile.onload = () => finish(null);
    tile.onerror = () => finish(new Error("Map tile image unavailable"));
    // An <img> can display an error image even with HTTP 403. Check the status
    // before giving Leaflet an image. Keep browser caching and identify the real
    // origin without exposing the current page path/query to the tile provider.
    fetch(url, {
      referrerPolicy: "strict-origin-when-cross-origin",
      credentials: "omit",
      signal: controller.signal,
    }).then(response => {
      if (!response.ok) throw new Error("Map tile HTTP " + response.status);
      return response.blob();
    }).then(blob => {
      if (cancelled) return;
      objectUrl = URL.createObjectURL(blob);
      tile.src = objectUrl;
    }).catch(finish);
    return function cancel() {
      cancelled = true;
      window.clearTimeout(timeout);
      controller.abort();
      tile.onload = null;
      tile.onerror = null;
      release();
    };
  }

  function createHomeBasemapLayer() {
    const CheckedTileLayer = L.TileLayer.extend({
      createTile: function (coords, done) {
        const tile = document.createElement("img");
        tile.alt = "";
        tile.setAttribute("role", "presentation");
        tile.cancelHomeMapTile = loadHomeMapTile(tile, this.getTileUrl(coords), done);
        return tile;
      },
    });
    const layer = new CheckedTileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    });
    layer.on("tileunload", event => event.tile.cancelHomeMapTile());
    return layer;
  }

  function mountLeafletMap(sharedState) {
    if (!window.L || !window.L.markerClusterGroup || !sharedState) return false;

    const { mapEl, mapNoteEl, places } = sharedState;
    if (mapEl.dataset.mapInitialized === "1") return true;

    mapEl.dataset.mapInitialized = "1";
    mapEl.innerHTML = "";

    const countryView = window.KidsMapCountryView;
    const {south, west, north, east} = countryView.bounds;
    const countryBounds = [[south, west], [north, east]];
    const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const map = L.map(mapEl, {
      zoomAnimation: !reducedMotion, fadeAnimation: !reducedMotion, markerZoomAnimation: !reducedMotion,
      center: [countryView.center.lat, countryView.center.lng],
      zoom: countryView.zoom,
      maxZoom: 19,
      scrollWheelZoom: false,
      zoomControl: true,
    });
    function fitCountryView() {
      if (!mapEl.clientWidth || !mapEl.clientHeight) return false;
      map.fitBounds(countryBounds, {padding: [countryView.padding, countryView.padding], animate: false});
      return true;
    }
    let initialFitDone = fitCountryView();

    const basemap = createHomeBasemapLayer();
    let tilesFailed = false;
    let tileStatus = null;
    basemap.on("tileerror", function () {
      if (tilesFailed) return;
      tilesFailed = true;
      // Stop further requests after a rejected/offline tile. Marker/filter
      // interactions remain available; never replace the provider silently.
      map.removeLayer(basemap);
      if (mapEl.closest("[data-home-map-preview]")) {
        renderMapUnavailable(mapEl, mapNoteEl);
        return;
      }
      tileStatus = document.createElement("p");
      tileStatus.className = "home-map-note";
      tileStatus.dataset.homeMapTileStatus = "unavailable";
      tileStatus.setAttribute("role", "status");
      tileStatus.append(document.createTextNode(SCRIPT_CONFIG.tilesUnavailableLabel + " "));
      const link = document.createElement("a");
      link.href = mapEl.dataset.catalogUrl || "/catalog/";
      link.textContent = mapEl.dataset.catalogLabel || "Open catalog";
      tileStatus.append(link);
      mapEl.insertAdjacentElement("beforebegin", tileStatus);
    });
    map.on("unload", () => tileStatus?.remove());
    basemap.on("load", () => {
      if (!tilesFailed) showLiveMap(mapEl);
    });
    basemap.addTo(map);
    mapEl.addEventListener("kidsmap:home-map-visible", () => {
      map.invalidateSize({pan:false});
      if (!initialFitDone) initialFitDone = fitCountryView();
    });

    // ── Cluster group ───────────────────────────────────────────────────────
    const markerClusterGroup = L.markerClusterGroup({
      animate: !reducedMotion,
      showCoverageOnHover: false,
      // Let MarkerCluster handle click: zoom → then spiderfy if needed
      zoomToBoundsOnClick: false,
      spiderfyOnMaxZoom: true,
      maxClusterRadius: function (zoom) {
        if (zoom >= 15) return 30;
        if (zoom >= 13) return 55;
        if (zoom >= 11) return 70;
        return 90;
      },

      iconCreateFunction: function (cluster) {
        const children = cluster.getAllChildMarkers();
        if (window.KidsMapPins && children.some(marker => marker.__kmEvents)) {
          // Mixed or afisha-only cluster: same visual as on Google maps.
          const visual = window.KidsMapPins.cluster(children);
          return L.divIcon({
            className: "km-cluster-host",
            html: visual.element,
            iconSize: [visual.size, visual.size],
            iconAnchor: [visual.size / 2, visual.size / 2],
          });
        }
        const count = cluster.getChildCount();
        return L.divIcon({
          className: "kidsmap-map-cluster",
          html: "<span class=\"kidsmap-map-cluster__count\">" + count + "</span>",
          iconSize: [54, 54],
          iconAnchor: [27, 27],
        });
      }
    });
    map.addLayer(markerClusterGroup);
    mapEl.addEventListener("kidsmap:layers-change", () => { map.closePopup(); syncVisibleMarkers(); });
    mapEl.addEventListener("kidsmap:events-ready", () => {
      if (!mapEl.__kmPlaceMarkerList) return;
      // Append to the existing layer so an open place popup stays in place.
      const markers = homeEventMarkers(mapEl, mapEl.__kmPlaceMarkerList);
      if (markers.length) markerClusterGroup.addLayers(markers);
      markerClusterGroup.refreshClusters();
    });
    announceHomeMap(mapEl, {engine: "leaflet", map: map});

    function handleHomeClusterClick(event) {
      userInteracted = true;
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

      if (allSameCoords && childMarkers.some(marker => marker.__kmEvents)) {
        homeRouteChoice(mapEl, childMarkers, null, () => {});
        return;
      }
      if (allSameCoords && childMarkers.length > 0) {
        map.setView(childMarkers[0].getLatLng(), 18, { animate: !reducedMotion });
        event.layer.spiderfy();
      } else {
        map.fitBounds(event.layer.getBounds(), {
          padding: [40, 40],
          animate: !reducedMotion,
          duration: 0.45
        });
      }
    }

    markerClusterGroup.on("clusterclick", handleHomeClusterClick);

    // ── Interaction tracking ────────────────────────────────────────────────
    // userInteracted: true after any user gesture — prevents auto fitBounds
    var userInteracted = false;
    // syncPending: collapses rapid successive sync calls into one
    var syncPending = false;
    let fitTimer;

    map.on("zoomstart movestart", function (e) {
      if (e.originalEvent) userInteracted = true;
    });
    map.on("dragstart boxzoomstart", () => { userInteracted = true; });
    mapEl.addEventListener("click", event => {
      if (event.target.closest?.(".leaflet-control-zoom a")) userInteracted = true;
    }, true);
    mapEl.addEventListener("touchstart", event => {
      if (event.touches.length > 1) userInteracted = true;
    }, {passive: true});
    mapEl.addEventListener("keydown", event => {
      if (event.target === mapEl && ["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "+", "-", "="].includes(event.key)) {
        userInteracted = true;
      }
    });

    // ── Build markers ───────────────────────────────────────────────────────
    const markerItems = [];
    let openPopupMemberId = null;

    function rebuildMarkers(points) {
      markerItems.forEach(item => setHomeLeafletMarkerSelected(item.marker, false));
      markerClusterGroup.clearLayers();
      markerItems.length = 0;
    points.forEach(function (place) {
      if (!hasValidCoordinates(place)) return;

      const position = [place.lat, place.lng];
      const markerLabel = (mapEl.dataset.markerLabel || "{name}").replace("{name}", place.name || "");
      const marker = L.marker(position, {
        icon: L.divIcon({
          html: buildDynamicMarkerSvg(place),
          className: "custom-leaflet-marker",
          iconSize: [38, 48],
          iconAnchor: [19, 48],
          popupAnchor: [0, -42],
        }),
        title: place.name || "",
        alt: markerLabel,
      });

      let popupSelected = false;
      marker.on("add", function () {
        window.requestAnimationFrame(function () {
          var el = marker.getElement();
          if (!el) return;
          el.setAttribute("role", "button");
          el.setAttribute("aria-label", markerLabel);
          el.setAttribute("title", markerLabel);
          setHomeLeafletMarkerSelected(marker, popupSelected);
        });
      });

      marker.on("click", function () { homeExplorer?.selectPoint(place); });
      marker.on("popupopen", function () {
        loadHomeMapPhoneStyles();
        popupSelected = true;
        setHomeLeafletMarkerSelected(marker, true);
        homeExplorer?.selectPoint(place);
        openPopupMemberId = homeExplorer?.getSelectedMemberId?.() ?? pointMembers(place)[0]?.id ?? null;
      });
      marker.on("popupclose", function () {
        popupSelected = false;
        setHomeLeafletMarkerSelected(marker, false);
        if (pointMembers(place).some(member => String(member.id) === String(openPopupMemberId))) openPopupMemberId = null;
      });
      marker.bindPopup(renderPopupContent(place, mapEl.dataset.detailsLabel || "Details", {
        range: mapEl.dataset.ageRangeLabel || "{from}–{to}",
        from: mapEl.dataset.ageFromLabel || "{from}+",
        to: mapEl.dataset.ageToLabel || "0–{to}",
      }), homeLeafletPopupOptions(mapEl));
      marker.__kidsMapPlace = place; // cluster ring colours (kidsmap_map_pins.js)
      markerItems.push({ marker: marker, place: place, position: position });
    });

    }
    rebuildMarkers(places);
    sharedState.applyPage = (points, meta = {}) => {
      // Preserve an open popup when extending results, but never across a
      // fresh filter query or after the user explicitly closed the popup.
      const retainedId = meta.bounds || meta.append ? openPopupMemberId : null;
      map.closePopup();
      if (!meta.bounds && !meta.append) homeExplorer?.clearSelection?.();
      rebuildMarkers(points);
      _doSync({preserveCamera: !!(meta.bounds || meta.append)});
      if (retainedId === null) return;
      const item = markerItems.find(item => pointMembers(item.place).some(member => String(member.id) === String(retainedId)));
      if (!item) { homeExplorer?.clearSelection?.(); return; }
      const generation = homeSelectionGeneration;
      revealHomeLeafletMarker(markerClusterGroup, map, item,
        () => generation === homeSelectionGeneration && markerItems.includes(item),
        () => {
          homeExplorer?.selectMember?.(retainedId, false);
          // Restoring an edge marker must still fit the window inside the map.
          item.marker.openPopup();
        });
    };

    // ── Core sync ───────────────────────────────────────────────────────────
    function syncVisibleMarkers() {
      if (syncPending) return;
      syncPending = true;
      window.setTimeout(function () {
        syncPending = false;
        _doSync({preserveCamera: true});
      }, 0);
    }

    function _doSync({preserveCamera = false} = {}) {
      window.clearTimeout(fitTimer);
      const filters = getFilterState();
      const layersToAdd = [];
      const visibleItems = [];

      map.closePopup();

      // Atomic clear + add (no chunkedLoading → no race condition)
      markerClusterGroup.clearLayers();

      if (mapEl.dataset.kmPlaces !== "off") markerItems.forEach(function (item) {
        if (!hasValidCoordinates(item.place)) return;
        layersToAdd.push(item.marker);
        visibleItems.push(item);
      });
      mapEl.__kmPlaceMarkerList = visibleItems.map(item => item.marker);
      homeEventMarkers(mapEl, mapEl.__kmPlaceMarkerList).forEach(marker => layersToAdd.push(marker));

      if (layersToAdd.length) {
        markerClusterGroup.addLayers(layersToAdd);
        markerClusterGroup.refreshClusters();
      }

      markerClusterGroup.off("clusterclick", handleHomeClusterClick);
      markerClusterGroup.on("clusterclick", handleHomeClusterClick);

      // No results
      updateLiveCount(businessCount(visibleItems.map(item => item.place)));
      if (!visibleItems.length && mapEl.dataset.kmPlaces === "off") {
        setMapNote(mapNoteEl, mapEl.dataset.emptyLabel || "", true);
        return;
      }
      if (!visibleItems.length) {
        if (!userInteracted && !preserveCamera) fitCountryView();
        setMapNote(mapNoteEl, mapEl.dataset.emptyLabel || "", sharedState.awaitingPlaces);
        return;
      }

      setMapNote(mapNoteEl, mapEl.dataset.emptyLabel || "", true);

      // Don't override zoom after user has manually navigated
      if (userInteracted || preserveCamera || !mapEl.clientWidth || !mapEl.clientHeight) return;

      map.invalidateSize({ pan: false });

      if (!hasActiveFilters(filters)) {
        fitCountryView();
        return;
      }

      // Single filtered result
      if (visibleItems.length === 1) {
        map.setView(visibleItems[0].position, 15, { animate: !reducedMotion });
        return;
      }

      // Multiple filtered results → fitBounds
      var bounds = L.latLngBounds([]);
      visibleItems.forEach(function (item) { bounds.extend(item.position); });
      if (!bounds.isValid()) return;

      var maxZoom = allInBaku(visibleItems) ? 13 : 14;

      fitTimer = window.setTimeout(function () {
        if (userInteracted || !bounds.isValid()) return;
        map.fitBounds(bounds, {
          paddingTopLeft: [48, 48],
          paddingBottomRight: [48, 48],
          maxZoom: maxZoom,
          minZoom: 9,
          animate: !reducedMotion,
        });
      }, 80);
    }

    const updateFromServer = homePaging ? () => homePaging.replace() : serverFilterUpdater(points => {
      homeExplorer?.setPoints(points);
      rebuildMarkers(points);
      _doSync();
      if (pendingFocusPlaceId && points.length) {
        const target = pendingFocusPlaceId;
        pendingFocusPlaceId = null;
        activeMapFocusHandler(target);
      }
    }, () => map.closePopup(), () => {
      setMapNote(mapNoteEl, SCRIPT_CONFIG.unavailableLabel, false);
    });

    bindFilterListeners(updateFromServer);
    const filterForm = document.querySelector('[data-home-map-filter-form]');
    if (filterForm) filterForm.addEventListener('input', () => map.closePopup());

    // Initial load — single deferred call, no double-sync
    window.setTimeout(function () {
      map.invalidateSize({ pan: false });
      _doSync({preserveCamera: true});
    }, 0);

    // Resize: only fix tile seams, never refits bounds
    if (typeof window.ResizeObserver === "function") {
      new window.ResizeObserver(function () {
        map.invalidateSize({ pan: false });
      }).observe(mapEl);
    }

    function focusLeafletPlace(placeId, generation) {
      const request = generation === undefined ? ++homeSelectionGeneration : generation;
      const item = markerItems.find(function (m) {
        return (placeId && pointMembers(m.place).some(member => String(member.id) === String(placeId))) ||
               (m.place.url && m.place.url === placeId) ||
               (m.place.name && m.place.name === placeId);
      });
      if (!item) return;

      userInteracted = true;

      if (!markerClusterGroup.hasLayer(item.marker)) {
        markerClusterGroup.addLayer(item.marker);
      }

      revealHomeLeafletMarker(markerClusterGroup, map, item,
        () => request === homeSelectionGeneration && markerItems.includes(item),
        () => { homeExplorer?.selectPoint(item.place); item.marker.openPopup(); });
    }

    activeMapFocusHandler = focusLeafletPlace;
    if (pendingFocusPlaceId && !sharedState.awaitingPlaces) {
      const targetId = pendingFocusPlaceId;
      const generation = homeSelectionGeneration;
      pendingFocusPlaceId = null;
      window.setTimeout(function () {
        if (generation === homeSelectionGeneration) focusLeafletPlace(targetId, generation);
      }, 0);
    }

    return true;
  }


  function homeLeafletPopupOptions(mapEl) {
    const width = mapEl.clientWidth || 320, height = mapEl.clientHeight || 430;
    const maxWidth = Math.max(1, Math.min(280, width - 32));
    mapEl.style.setProperty("--home-map-popup-width", maxWidth + "px");
    return {
      maxWidth, minWidth: Math.min(180, maxWidth),
      // Reserve room for the pin anchor, popup tip, close button and map edges.
      // A taller popup can auto-pan its own marker outside the server viewport.
      maxHeight: Math.max(1, Math.min(420, height - 120)),
      autoPanPadding: [16, 16],
    };
  }

  function revealHomeLeafletMarker(group, map, item, isCurrent, open) {
    const reveal = function () { if (isCurrent()) open(); };
    if (typeof group.zoomToShowLayer === "function") group.zoomToShowLayer(item.marker, reveal);
    else {
      map.setView([item.place.lat, item.place.lng], 16, {animate: !window.matchMedia("(prefers-reduced-motion: reduce)").matches});
      reveal();
    }
  }

  function setHomeLeafletMarkerSelected(marker, selected) {
    const element = marker.getElement?.();
    if (!element) return;
    element.classList.toggle("is-home-map-selected", !!selected);
    element.setAttribute("aria-expanded", selected ? "true" : "false");
  }

  function safeHomeMapUrl(value, image) {
    if (!value) return "";
    try {
      const url = new URL(String(value), window.location.href);
      if (!["http:", "https:"].includes(url.protocol) || url.username || url.password) return "";
      if (!image && url.origin !== window.location.origin) return "";
      return url.href;
    } catch (_error) { return ""; }
  }

  const CATEGORY_THEMES = {
    sport: { ink: "#136f38", swatch: "#dfeddb", svg: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="8"/><path d="m12 8 4 3-2 5h-4l-2-5ZM12 4v4M4 9l4 2m-2 7 4-2m8 2-4-2m6-7-4 2"/></svg>' },
    art: { ink: "#9a4c17", swatch: "#fae8d2", svg: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="8"/><circle cx="8" cy="10" r=".7"/><circle cx="12" cy="7" r=".7"/><circle cx="16" cy="10" r=".7"/><path d="M18 16c-5-5-6 2-8 3"/></svg>' },
    chess: { ink: "#65528b", swatch: "#eee9f7", svg: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 4v5l3 3v4h6v-4l3-3V4h-4v3h-4V4Z"/><path d="M7 20h10M8 16h8v4H8Z"/></svg>' },
    music: { ink: "#8c3d64", swatch: "#fae6f0", svg: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/></svg>' },
    edu: { ink: "#2a5a78", swatch: "#e1eef7", svg: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 19.5v-15A2.5 2.5 0 0 1 6.5 2H20v20H6.5a2.5 2.5 0 0 1 0-5H20"/></svg>' },
    tech: { ink: "#2b5a5b", swatch: "#daf0f0", svg: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="2" y="3" width="20" height="14" rx="2" ry="2"/><line x1="8" y1="21" x2="16" y2="21"/><line x1="12" y1="17" x2="12" y2="21"/></svg>' },
    camp: { ink: "#935c1f", swatch: "#f8ebd9", svg: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M19 21 10 4 1 21"/><path d="M1 21h22"/><path d="m14 21-4-8-4 8"/></svg>' },
    default: { ink: "#136f38", swatch: "#edf5e9", svg: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="10" r="3"/><path d="M12 2a8 8 0 0 0-8 8c0 5.25 8 12 8 12s8-6.75 8-12a8 8 0 0 0-8-8z"/></svg>' }
  };

  function getCategoryTheme(name) {
    if (!name) return CATEGORY_THEMES.default;
    const n = String(name).toLowerCase();
    if (n.includes("sport") || n.includes("idman") || n.includes("спорт") || n.includes("fit")) return CATEGORY_THEMES.sport;
    if (n.includes("art") || n.includes("yarad") || n.includes("творч") || n.includes("rəsm") || n.includes("рисун")) return CATEGORY_THEMES.art;
    if (n.includes("şahmat") || n.includes("chess") || n.includes("шахмат")) return CATEGORY_THEMES.chess;
    if (n.includes("mus") || n.includes("musiqi") || n.includes("музык")) return CATEGORY_THEMES.music;
    if (n.includes("təhsil") || n.includes("edu") || n.includes("образов") || n.includes("məktəb") || n.includes("kurs") || n.includes("dərslər")) return CATEGORY_THEMES.edu;
    if (n.includes("tech") || n.includes("it") || n.includes("kod") || n.includes("robot") || n.includes("proqr")) return CATEGORY_THEMES.tech;
    if (n.includes("düşərgə") || n.includes("camp") || n.includes("лагер")) return CATEGORY_THEMES.camp;
    return CATEGORY_THEMES.default;
  }

  function initHomeMapGuideMotion(wrap) {
    if (!wrap || wrap.dataset.guideMotionReady) return;
    wrap.dataset.guideMotionReady = "1";
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)");
    const classes = ["is-guide-entering", "is-guide-greeting", "is-reacting"];
    function stop() { wrap.classList.remove(...classes); }
    function play(name) {
      if (reduced.matches || document.hidden) return;
      stop();
      void wrap.offsetWidth;
      wrap.classList.add(name);
    }
    wrap.addEventListener("animationend", stop);
    wrap.addEventListener("pointerenter", event => {
      if (event.pointerType !== "touch") play("is-guide-greeting");
    });
    document.addEventListener("visibilitychange", () => { if (document.hidden) stop(); });
    reduced.addEventListener("change", stop);
    if (!reduced.matches && typeof IntersectionObserver === "function") {
      let seen = false;
      const observer = new IntersectionObserver(entries => {
        if (!seen && entries.some(entry => entry.isIntersecting)) {
          seen = true;
          observer.disconnect();
          play("is-guide-entering");
        }
      }, {threshold: 0.4});
      observer.observe(wrap);
    }
  }

  function createHomeMapExplorer(sharedState, focusPlace, activateMap) {
    const root = document.querySelector("[data-home-map-explorer]");
    const list = root?.querySelector("[data-home-map-list]");
    if (!root || !list) return null;
    const status = root.querySelector("[data-home-explorer-status]");
    const empty = root.querySelector("[data-home-explorer-empty]");
    const guide = root.querySelector("[data-home-map-guide-text]");
    const guideTitle = root.querySelector("[data-home-map-guide-title]");
    const guideWrap = root.querySelector("[data-home-map-guide]");
    const guideToggle = root.querySelector("[data-home-map-assistant-toggle]");
    initHomeMapGuideMotion(guideWrap);
    if (guideWrap) {
      guideWrap.addEventListener("click", () => {
        if (guideWrap.classList.contains("is-minimized")) {
          guideWrap.classList.remove("is-minimized");
          if (guideToggle) guideToggle.setAttribute("aria-expanded", "true");
          return;
        }
        if (selected) focusPlace(selected.member.id);
      });
    }
    if (guideToggle && guideWrap) {
      guideToggle.addEventListener("click", (e) => {
        e.stopPropagation();
        guideWrap.classList.toggle("is-minimized");
        const minimized = guideWrap.classList.contains("is-minimized");
        guideToggle.setAttribute("aria-expanded", String(!minimized));
      });
    }
    const listPanel = root.querySelector("[data-home-explorer-list]");
    const mapPanel = root.querySelector("[data-home-explorer-map]");
    const resultStatus = root.querySelector("#home-map-result-status");
    const tabs = Array.from(root.querySelectorAll("[data-home-explorer-tab]"));
    const mobile = window.matchMedia("(max-width: 767px)");
    let view = "map", selected = null, records = [], currentStatus = sharedState.awaitingPlaces ? "loading" : "ready";
    let visibleLimit = 10, currentPoints = [], allMembers = [];
    // Visible map area after the visitor pans or zooms: its places go first
    // in the list (nothing is hidden; paging and filters stay server-side).
    let viewArea = null;
    const inArea = item => !!viewArea && viewArea.contains(Number(item.point.lat), Number(item.point.lng));
    function copy(name, fallback) { return root.dataset[name] || fallback; }
    function selectionText(name) { return copy("selectedLabel", "{name}").replace("{name}", name); }
    function updateGuide() {
      if (!guide) return;
      const wrap = guideWrap || guide.closest("[data-home-map-guide]");
      const nextTitle = selected ? copy("selectedTitle", "") : copy("guideTitle", "");
      const nextText = selected ? selectionText(selected.member.name || "") : copy("guideLabel", "");
      if (guideTitle && nextTitle && guideTitle.textContent !== nextTitle) {
        guideTitle.textContent = nextTitle;
      }
      if (wrap) {
        wrap.classList.toggle("has-selection", !!selected);
      }
      if (guide.textContent !== nextText) {
        guide.textContent = nextText;
        if (wrap && wrap.classList && typeof wrap.classList.add === "function") {
          wrap.classList.remove("is-reacting");
          if (typeof wrap.offsetWidth === "number") void wrap.offsetWidth;
          wrap.classList.add("is-reacting");
        }
      }
    }
    function setStatus(next) {
      if (next === "loading" && currentStatus !== "loading") homeSelectionGeneration++;
      currentStatus = next;
      records.forEach(record => { record.button.disabled = next === "loading"; });
      root.dataset.explorerStatus = next;
      if (listPanel) listPanel.setAttribute("aria-busy", String(next === "loading"));
      if (status) {
        status.textContent = next === "loading" ? copy("loadingLabel", "…") : next === "error" ? copy("errorLabel", "") : records.length ? "" : copy("emptyLabel", "");
        status.hidden = !status.textContent;
      }
      if (empty) empty.hidden = next === "loading" || next === "error" || records.length > 0;
    }
    function setView(next, focus, activate = false) {
      view = next;
      root.dataset.explorerView = view;
      tabs.forEach(tab => {
        const active = tab.dataset.homeExplorerTab === view;
        tab.setAttribute("aria-selected", String(active));
        tab.tabIndex = active ? 0 : -1;
      });
      if (listPanel) listPanel.hidden = mobile.matches && view !== "list";
      if (mapPanel) mapPanel.hidden = mobile.matches && view !== "map";
      if (focus) tabs.find(tab => tab.dataset.homeExplorerTab === view)?.focus({preventScroll:true});
      if (view === "map") {
        if (activate) activateMap?.();
        sharedState.mapEl.dispatchEvent(new Event("kidsmap:home-map-visible"));
      }
    }
    tabs.forEach((tab, index) => {
      tab.addEventListener("click", () => {
        setView(tab.dataset.homeExplorerTab, false, true);
      });
      tab.addEventListener("keydown", event => {
        if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
        event.preventDefault();
        const next = event.key === "Home" ? 0 : event.key === "End" ? tabs.length - 1 : (index + (event.key === "ArrowRight" ? 1 : -1) + tabs.length) % tabs.length;
        setView(tabs[next].dataset.homeExplorerTab, true, true);
      });
    });
    mobile.addEventListener("change", () => setView(view, false));
    function updateSelection() {
      records.forEach(record => {
        const active = selected === record;
        record.button.setAttribute("aria-pressed", String(active));
        record.row.classList.toggle("is-selected", active);
      });
      updateGuide();
    }
    function selectMember(id, reveal) {
      let record = records.find(item => String(item.member.id) === String(id));
      if (!record) {
        const index = allMembers.findIndex(item => String(item.member.id) === String(id));
        if (index >= 0) {
          visibleLimit = Math.max(visibleLimit, Math.ceil((index + 1) / 10) * 10);
          setPoints(currentPoints);
          record = records.find(item => String(item.member.id) === String(id));
        }
      }
      if (!record) return false;
      selected = record; updateSelection();
      if (reveal) {
        if (mobile.matches) setView("map", true);
        focusPlace(record.member.id);
      } else if (listPanel && !listPanel.hidden) {
        const itemBox = record.row.getBoundingClientRect(), listBox = list.getBoundingClientRect();
        if (itemBox.top < listBox.top) list.scrollTop -= listBox.top - itemBox.top;
        else if (itemBox.bottom > listBox.bottom) list.scrollTop += itemBox.bottom - listBox.bottom;
      }
      return true;
    }
    function text(className, value, parent, tag) {
      if (!value) return;
      const element = document.createElement(tag || "span");
      element.className = className; element.textContent = value; parent.append(element);
    }
    function setPoints(points, reset = false) {
      currentPoints = points;
      if (reset) visibleLimit = 10;
      const selectedId = selected?.member.id;
      const activeId = document.activeElement?.dataset.homeMapMemberId;
      const scrollTop = list.scrollTop;
      selected = null; records = []; list.replaceChildren();
      const seen = new Set();
      // Shared venues group map pins, but must not group older list entries
      // ahead of newer businesses at a different venue.
      allMembers = points.filter(hasValidCoordinates)
        .flatMap(point => pointMembers(point).map(member => ({point, member})))
        .sort((a, b) => (viewArea ? Number(inArea(b)) - Number(inArea(a)) : 0) || (Date.parse(b.member.publication_date) || 0) - (Date.parse(a.member.publication_date) || 0) || Number(b.member.id) - Number(a.member.id));
      allMembers.slice(0, visibleLimit).forEach(({point, member}) => {
        if (member.id === null || member.id === undefined || seen.has(String(member.id))) return;
        seen.add(String(member.id));
        const row = document.createElement("li"); row.className = "home-explorer-card";
        const button = document.createElement("button"); button.type = "button"; button.className = "home-explorer-select";
        button.dataset.homeMapMemberId = String(member.id);
        button.setAttribute("aria-pressed", "false");
        button.setAttribute("aria-label", copy("selectLabel", "{name}").replace("{name}", member.name || ""));
        const imageUrl = safeHomeMapUrl(member.image_url, true);
        if (imageUrl) {
          const image = document.createElement("img"); image.className = "home-explorer-thumb";
          image.src = imageUrl; image.alt = ""; image.loading = "lazy"; image.decoding = "async"; image.width = 56; image.height = 56;
          image.addEventListener("error", () => {
            const fallbackSym = document.createElement("span"); fallbackSym.className = "home-explorer-symbol"; fallbackSym.setAttribute("aria-hidden", "true");
            const theme = getCategoryTheme(member.category); fallbackSym.style.setProperty("--swatch", theme.swatch); fallbackSym.style.setProperty("--ink", theme.ink); fallbackSym.innerHTML = theme.svg;
            image.replaceWith(fallbackSym);
          }, {once:true});
          button.append(image);
        } else {
          const symbol = document.createElement("span"); symbol.className = "home-explorer-symbol"; symbol.setAttribute("aria-hidden", "true");
          const theme = getCategoryTheme(member.category); symbol.style.setProperty("--swatch", theme.swatch); symbol.style.setProperty("--ink", theme.ink); symbol.innerHTML = theme.svg;
          button.append(symbol);
        }
        const body = document.createElement("span"); body.className = "home-explorer-card-copy";
        const title = document.createElement("strong"); title.className = "home-explorer-name"; title.textContent = member.name || "";
        if (member.content_language) title.lang = member.content_language;
        body.append(title);
        const metaParts = [member.category, member.age].filter(Boolean);
        if (metaParts.length) text("home-explorer-meta", metaParts.join(" · "), body);
        if (member.age_note) text("home-explorer-meta", member.age_note, body);
        text("home-explorer-location", member.location || member.district_label || member.address, body);
        if (!member.age && Array.isArray(member.matched_offers)) {
          member.matched_offers.forEach(offer => {
            if (!Array.isArray(offer.groups)) return;
            offer.groups.forEach(group => {
              if (group.age) text("home-explorer-matched-group", [offer.name, group.name, group.age].filter(Boolean).join(" · "), body);
            });
          });
        }
        text("home-explorer-price", member.price, body);
        if (member.translation_fallback) text("home-explorer-fallback", member.translation_label || "AZ", body);
        button.append(body); row.append(button);
        const url = safeHomeMapUrl(member.url, false);
        if (url) { const link = document.createElement("a"); link.className = "home-explorer-details"; link.href = url; link.textContent = copy("detailsLabel", "Details"); row.append(link); }
        const record = {member, point, row, button}; records.push(record); list.append(row);
        button.addEventListener("click", () => selectMember(member.id, true));
        if (String(member.id) === String(selectedId)) selected = record;
      });
      list.scrollTop = scrollTop;
      updateSelection(); setStatus(currentStatus);
      if (resultStatus && !sharedState.awaitingPlaces) {
        const count = businessCount(points);
        const areaCount = viewArea ? new Set(allMembers.filter(inArea).map(item => String(item.member.id))).size : null;
        const tmpl = areaCount !== null && resultStatus.dataset.areaTemplate
          ? resultStatus.dataset.areaTemplate.replace("{area}", String(areaCount))
          : (resultStatus.dataset.statusTemplate || "Показано {count} мест на карте. Выберите метку или карточку.");
        resultStatus.textContent = tmpl.replace("{count}", String(count));
      }
      if (activeId !== undefined) records.find(record => String(record.member.id) === activeId)?.button.focus({preventScroll:true});
    }
    function selectPoint(point) {
      const members = pointMembers(point);
      const id = members.some(member => String(member.id) === String(selected?.member.id)) ? selected.member.id : members[0]?.id;
      selectMember(id, false);
    }
    const pagination = root.querySelector('[data-map-pagination="home"]');
    if (pagination && typeof MutationObserver === "function") {
      new MutationObserver(() => {
        const busy = pagination.getAttribute("aria-busy") === "true";
        const failed = pagination.querySelector("[data-map-status]")?.textContent === pagination.dataset.errorLabel;
        setStatus(busy ? "loading" : failed ? "error" : "ready");
      }).observe(pagination, {attributes:true,attributeFilter:["aria-busy"],childList:true,subtree:true,characterData:true});
    }
    setView(view, false); setPoints(sharedState.places);
    function setViewArea(area) {
      viewArea = area;
      list.scrollTop = 0;
      setPoints(currentPoints);
    }
    return {setPoints, selectPoint, selectMember, setStatus, setViewArea,
      showMore:() => { if (visibleLimit < allMembers.length) { visibleLimit += 10; setPoints(currentPoints); } },
      getSelectedMemberId:() => selected?.member.id ?? null,
      get awaitingPlaces() { return sharedState.awaitingPlaces; },
      clearSelection:() => { selected = null; updateSelection(); },
      showMap:() => setView("map", false, true)};
  }

  function startMapBootstrap() {

    const mapSection = document.getElementById("home-map-section");
    const mapEl = document.getElementById("home-map");
    const mapNoteEl = document.getElementById("home-map-note");
    if (!mapSection || !mapEl || mapEl.dataset.mapBootstrapStarted === "1") return;

    mapEl.dataset.mapBootstrapStarted = "1";

    const sharedState = buildSharedState(mapEl, mapNoteEl);
    if (!sharedState) return;
    const deferred = sharedState.awaitingPlaces;
    homeExplorer = createHomeMapExplorer(sharedState, placeId => requestFocusPlace(placeId, {scroll:false}), loadAndMount);
    // Search, filters and explicit pagination own the homepage result set.
    // Camera movement (including card reveal and popup auto-pan) never filters it.
    const pagingControl = document.querySelector('[data-map-pagination="home"]');
    if (pagingControl && window.KidsMapPaging) {
      const metadata = JSON.parse(document.getElementById('home-map-page')?.textContent || '{}');
      homePaging = window.KidsMapPaging.create({
        control:pagingControl, initial:{...metadata,points:sharedState.places},
        getParams: () => {
          if (!deferred) return currentHomeMapParams();
          const params = new URLSearchParams(currentHomeMapParams());
          params.set("map_order", "newest");
          params.set("compact", "icons");
          return params;
        },
        getPoints: payload => restorePlaceIcons(payload.points, payload.icons),
        onChange: (points, meta) => {
          sharedState.awaitingPlaces = false;
          sharedState.places = points;
          homeExplorer?.setPoints(points, !meta.append);
          sharedState.applyPage?.(points, meta);
          updateLiveCount(meta.count);
          if (pendingFocusPlaceId && points.length && activeMapFocusHandler) {
            const target = pendingFocusPlaceId;
            pendingFocusPlaceId = null;
            activeMapFocusHandler(target);
          }
        },
      });
      const list = document.querySelector('[data-home-map-list]');
      list?.addEventListener('scroll', () => {
        if (list.scrollHeight - list.scrollTop - list.clientHeight < 100) homeExplorer?.showMore();
      }, {passive:true});
    }

    // Hero search controls must work even while the map stays below the fold.
    const earlyFilterUpdate = homePaging ? () => homePaging.replace() : serverFilterUpdater(points => {
      sharedState.places = points;
      homeExplorer?.setPoints(points);
      updateLiveCount(businessCount(points));
      sharedState.applyPage?.(points, { count: businessCount(points) });
    }, () => {}, () => {});
    bindFilterListeners(earlyFilterUpdate);

    let overlayStylesReady;
    let mapStylesReady;
    function loadOverlayStyles() {
      if (!overlayStylesReady && SCRIPT_CONFIG.overlayCss) {
        overlayStylesReady = loadStylesheet(SCRIPT_CONFIG.overlayCss, "", document.getElementById("home-map-base-styles"))
          .then(() => true, () => false)
          .then(loaded => mapSection.dispatchEvent(new CustomEvent("kidsmap:home-map-overlay-ready", {detail: loaded})));
      }
      return overlayStylesReady;
    }

    async function tryMount() {
      if (mapStylesReady) await mapStylesReady;
      if (!mountGoogleMap(sharedState) && !mountLeafletMap(sharedState)) {
        throw new Error("Home map provider could not initialize");
      }
    }

    const preview = mapEl.closest("[data-home-map-preview]");
    const loading = preview?.querySelector("[data-home-map-loading]");

    function setPreviewLoadStage(stage) {
      if (!preview || preview.classList.contains("is-live") || preview.dataset.mapUnavailable) return;
      preview.dataset.kmLoadStage = stage;
      preview.dispatchEvent(new CustomEvent("kidsmap:map-load-stage", {detail: {stage: stage}}));
    }

    function loadLeafletProvider() {
      const leafletCss = SCRIPT_CONFIG.leafletCss || mapEl.dataset.homeMapLeafletCss;
      const leafletCssIntegrity = SCRIPT_CONFIG.leafletCssIntegrity || mapEl.dataset.homeMapLeafletCssIntegrity;
      const leafletJs = SCRIPT_CONFIG.leafletJs || mapEl.dataset.homeMapLeafletJs;
      const leafletJsIntegrity = SCRIPT_CONFIG.leafletJsIntegrity || mapEl.dataset.homeMapLeafletJsIntegrity;
      const clusterCss = "https://unpkg.com/leaflet.markercluster@1.5.3/dist/MarkerCluster.css";
      const clusterDefaultCss = "https://unpkg.com/leaflet.markercluster@1.5.3/dist/MarkerCluster.Default.css";
      const clusterJs = "https://unpkg.com/leaflet.markercluster@1.5.3/dist/leaflet.markercluster.js";

      if (!leafletCss || !leafletJs) return Promise.reject(new Error("Missing Leaflet assets"));

      return Promise.all([
        loadStylesheet(leafletCss, leafletCssIntegrity),
        loadStylesheet(clusterCss),
        loadStylesheet(clusterDefaultCss),
      ])
        .then(function () {
          return loadScript(leafletJs, { integrity: leafletJsIntegrity });
        })
        .then(function () {
          setPreviewLoadStage("cluster");
          return loadScript(clusterJs);
        })
        .then(tryMount);
    }

    function loadGoogleProvider() {
      const clusterJsHref = "https://unpkg.com/@googlemaps/markerclusterer/dist/index.min.js";

      const previousAuthFailure = window.gm_authFailure;
      window.gm_authFailure = function () {
        mapEl.dataset.googleAuthFailed = "1";
        renderMapUnavailable(mapEl, mapNoteEl);
        previousAuthFailure?.();
      };

      window.kidsMapHomeMapGoogleLoaded = function () {
        setPreviewLoadStage("cluster");
        const clusterReady = window.markerClusterer ? Promise.resolve() : loadScript(clusterJsHref);
        return clusterReady.then(tryMount, tryMount).catch(reportMapFailure);
      };

      if (window.google && window.google.maps && window.google.maps.Map) {
        return window.kidsMapHomeMapGoogleLoaded();
      }
      return loadScript(SCRIPT_CONFIG.googleMapsSrc, { referrerPolicy: "strict-origin" });
    }

    let loadStarted = false;
    let mapObserver = null;

    function reportMapFailure() {
      renderMapUnavailable(mapEl, mapNoteEl);
    }

    function loadAndMount() {
      if (mapEl.dataset.mapInitialized === "1" || loadStarted) return;
      loadStarted = true;
      mapObserver?.disconnect();
      setPreviewLoadStage("sdk");
      if (SCRIPT_CONFIG.loaderSrc && preview) {
        const loaderStyles = SCRIPT_CONFIG.loaderCss ? loadStylesheet(SCRIPT_CONFIG.loaderCss) : Promise.resolve();
        loaderStyles.then(() => {
          if (!preview.classList.contains("is-live") && !preview.dataset.mapUnavailable) {
            return loadScript(SCRIPT_CONFIG.loaderSrc);
          }
        }).catch(() => {});
      }

      loadHomeMapPhoneStyles();
      const {providerCss} = SCRIPT_CONFIG;
      mapStylesReady = Promise.all([
        loadOverlayStyles(),
        providerCss && loadStylesheet(providerCss, "", document.getElementById("home-map-provider-styles")).catch(() => {}),
      ]);

      if (loading) {
        window.setTimeout(function () {
          if (!preview.classList.contains("is-live") && !preview.dataset.mapUnavailable) {
            loading.textContent = loading.dataset.homeMapLoading;
          }
        }, 200);
      }
      const loadProvider = SCRIPT_CONFIG.googleMapsSrc ? loadGoogleProvider : loadLeafletProvider;
      loadProvider().catch(reportMapFailure);
    }

    loadMapProvider = loadAndMount;
    if (deferred) homePaging?.replace();
    // Watch the map frame, since the section heading can already be visible
    // beneath the hero. The mobile map tab can explicitly reveal a hidden frame.
    mapEl.addEventListener("kidsmap:home-map-visible", loadAndMount);
    mapSection.addEventListener("pointerdown", loadAndMount, {once: true, passive: true});
    for (const element of mapSection.querySelectorAll(".home-explorer-tabs, .home-explorer-workspace")) {
      element.addEventListener("focusin", loadOverlayStyles, {once: true});
      if (element.contains(document.activeElement)) loadOverlayStyles();
    }
    if (typeof IntersectionObserver !== "function") {
      loadAndMount();
      return;
    }
    const visiblePortion = 0.25;
    mapObserver = new IntersectionObserver(entries => {
      if (entries.some(entry => entry.intersectionRatio >= visiblePortion)) loadAndMount();
    }, {threshold: visiblePortion});
    mapObserver.observe(mapEl.closest("[data-home-map-preview]") || mapEl);
  }

  startMapBootstrap();
})();
