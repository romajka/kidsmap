"""Compare screenshot pixels and render a red overlay for changed areas."""
from PIL import Image, ImageChops


RGB_ROUNDING_TOLERANCE = 2


def pixel_difference(expected, actual):
    size = tuple(map(max, zip(expected.size, actual.size, strict=True)))
    layers = []
    masks = []
    for image in (expected, actual):
        layer = Image.new('RGB', size)
        layer.paste(image.convert('RGB'))
        layers.append(layer)
        mask = Image.new('L', size)
        mask.paste(255, (0, 0, *image.size))
        masks.append(mask)
    red, green, blue = ImageChops.difference(*layers).split()
    pixels = ImageChops.lighter(ImageChops.lighter(red, green), blue)
    pixels = pixels.point(lambda value: 255 if value > RGB_ROUNDING_TOLERANCE else 0)
    pixels = ImageChops.lighter(pixels, ImageChops.difference(*masks))
    changed = size[0] * size[1] - pixels.histogram()[0]
    overlay = Image.composite(Image.new('RGB', size, '#fa2559'), layers[1],
                              pixels)
    return changed, overlay


def exceeds_tolerance(changed, total):
    return changed * 1000 > total
