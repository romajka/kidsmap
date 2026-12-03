(function () {
  // Rounded outward from the administrative GeoJSON, including Nakhchivan.
  const bounds = Object.freeze({south: 38.39, west: 44.75, north: 41.92, east: 50.85});
  const center = Object.freeze({
    lat: (bounds.south + bounds.north) / 2,
    lng: (bounds.west + bounds.east) / 2,
  });

  window.KidsMapCountryView = Object.freeze({bounds, center, zoom: 6, padding: 24});
})();
