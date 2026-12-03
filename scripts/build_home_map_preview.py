"""Render the offline homepage map from KidsMap's administrative GeoJSON."""

import json
import math
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter
from PIL.ImageColor import getrgb

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "src/catalog/data/azerbaijan_administrative.geojson"
OUTPUT = ROOT / "static/img/azerbaijan-map-preview.webp"
SIZE = (720, 540)
SUPERSAMPLING = 2
PADDING = 32


def mercator(lng, lat):
    return lng, math.degrees(math.asinh(math.tan(math.radians(lat))))


def main():
    features = json.loads(SOURCE.read_text(encoding="utf-8"))["features"]
    polygons = []
    for feature in features:
        geometry = feature["geometry"]
        coordinates = geometry["coordinates"]
        if geometry["type"] == "Polygon":
            polygons.append(coordinates)
        elif geometry["type"] == "MultiPolygon":
            polygons.extend(coordinates)
        else:
            raise ValueError(f"Unsupported geometry: {geometry['type']}")

    projected = [
        [[mercator(lng, lat) for lng, lat in ring] for ring in polygon]
        for polygon in polygons
    ]
    xs, ys = zip(*(point for polygon in projected for ring in polygon for point in ring), strict=True)
    west, east = min(xs), max(xs)
    south, north = min(ys), max(ys)
    width, height = SIZE
    scale = SUPERSAMPLING * min(
        (width - 2 * PADDING) / (east - west),
        (height - 2 * PADDING) / (north - south),
    )
    canvas = (width * SUPERSAMPLING, height * SUPERSAMPLING)
    center_x, center_y = (west + east) / 2, (south + north) / 2

    land = Image.new("L", canvas)
    district_lines = Image.new("L", canvas)
    borders = ImageDraw.Draw(district_lines)
    for polygon in projected:
        rings = [
            [
                (canvas[0] / 2 + scale * (x - center_x), canvas[1] / 2 - scale * (y - center_y))
                for x, y in ring
            ]
            for ring in polygon
        ]
        district = Image.new("L", canvas)
        mask = ImageDraw.Draw(district)
        mask.polygon(rings[0], fill=255)
        for hole in rings[1:]:
            mask.polygon(hole, fill=0)
        land = ImageChops.lighter(land, district)
        for ring in rings:
            borders.line(ring, fill=255, width=SUPERSAMPLING)

    background, ground = "#f3f9f2", "#cde7c5"  # core.css turf tints
    outline, district_line = "#608464", "#90b48c"
    image = Image.new("RGB", canvas, background)
    image.paste(outline, mask=land.filter(ImageFilter.MaxFilter(5)))
    image.paste(ground, mask=land)
    image.paste(district_line, mask=ImageChops.multiply(land, district_lines))

    palette = Image.new("P", (1, 1))
    palette.putpalette([channel for color in (outline, district_line, ground, background) for channel in getrgb(color)])
    preview = image.resize(SIZE, Image.Resampling.LANCZOS).quantize(palette=palette, dither=Image.Dither.NONE)
    preview.convert("RGB").save(OUTPUT, "WEBP", lossless=True, quality=100, method=6)


if __name__ == "__main__":
    main()
