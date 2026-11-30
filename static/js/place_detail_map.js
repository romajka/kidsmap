window.kidsMapInitDetailMap = function () {
  const mapEl = document.getElementById('detail-map');
  if (!mapEl) return;
  const latStr = mapEl.getAttribute('data-lat') || '';
  const lngStr = mapEl.getAttribute('data-lng') || '';
  const lat = parseFloat(latStr.replace(',', '.'));
  const lng = parseFloat(lngStr.replace(',', '.'));
  if (isNaN(lat) || isNaN(lng)) return;

  const colorText = mapEl.getAttribute('data-category-color-text') || '#087443';
  const placeName = mapEl.getAttribute('data-place-name') || '';
  const mapOpenUrl = mapEl.getAttribute('data-map-open-url') || '';
  const position = { lat: lat, lng: lng };

  const mapId = (mapEl.getAttribute('data-google-map-id') || '').trim();
  const maps = window.google.maps;
  const mapOptions = {
    center: position,
    zoom: 15,
    mapTypeControl: false,
    streetViewControl: false,
    fullscreenControl: false,
    gestureHandling: "cooperative",
    clickableIcons: false,
  };
  if (mapId) mapOptions.mapId = mapId;
  if (window.KidsMapPins) window.KidsMapPins.applyMapDefaults(mapOptions, mapId);
  const map = new maps.Map(mapEl, mapOptions);

  const svg = '<svg xmlns="http://www.w3.org/2000/svg" width="38" height="48" viewBox="0 0 38 48" fill="none">' +
    '<path d="M19 47C13.5 39 3 31 3 18C3 8.5 10 1 19 1C28 1 35 8.5 35 18C35 31 24.5 39 19 47Z" fill="' + colorText + '" stroke="white" stroke-width="2.2"/>' +
    '<circle cx="19" cy="18" r="11" fill="white" />' +
    '<circle cx="19" cy="18" r="5" fill="' + colorText + '" />' +
    '</svg>';

  const iconSource = document.getElementById('detail-map-icon-svg');
  const pins = window.KidsMapPins;
  const visual = pins ? pins.placePin({
    name: placeName,
    category_color_text: colorText,
    category_color_bg: mapEl.getAttribute('data-category-color-bg') || '',
    category_icon_svg: iconSource ? iconSource.innerHTML.trim() : '',
  }) : null;
  const size = pins ? pins.PIN : {width: 38, height: 48, anchorX: 19, anchorY: 48};
  const marker = window.kidsMapCreateGoogleMarker({
    position: position,
    map: map,
    title: placeName,
    cursor: mapOpenUrl ? 'pointer' : 'default',
    mapId: mapId,
    visual: visual,
    publicVisual: Boolean(visual),
    ownerMap: map,
    icon: {
      url: "data:image/svg+xml;charset=UTF-8," + encodeURIComponent(svg),
      scaledSize: new maps.Size(size.width, size.height),
      anchor: new maps.Point(size.anchorX, size.anchorY),
    }
  });
  // The only pin on this map: show it selected, with its name.
  if (visual && marker.setSelected) marker.setSelected(true);

  if (mapOpenUrl) {
    marker.addListener('click', function() {
      window.location.assign(mapOpenUrl);
    });
  }
};
