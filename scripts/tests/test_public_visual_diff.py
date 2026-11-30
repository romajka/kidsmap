import unittest

from PIL import Image

from scripts.e2e.public_visual.compare import exceeds_tolerance, pixel_difference


class PublicVisualDiffTests(unittest.TestCase):
    def test_one_changed_pixel_is_within_budget_and_two_exceed_it(self):
        expected = Image.new('RGB', (100, 10), 'white')
        actual = expected.copy()
        actual.putpixel((0, 0), (252, 255, 255))
        self.assertEqual(pixel_difference(expected, actual)[0], 1)
        self.assertFalse(exceeds_tolerance(1, 1000))
        actual.putpixel((1, 0), (255, 255, 0))
        self.assertEqual(pixel_difference(expected, actual)[0], 2)
        self.assertTrue(exceeds_tolerance(2, 1000))

    def test_ignores_two_rgb_levels_of_raster_rounding(self):
        expected = Image.new('RGB', (2, 1), 'white')
        actual = expected.copy()
        actual.putpixel((0, 0), (253, 254, 255))
        actual.putpixel((1, 0), (252, 255, 255))
        self.assertEqual(pixel_difference(expected, actual)[0], 1)

    def test_image_growth_is_always_reported_as_difference(self):
        expected = Image.new('RGB', (20, 10), 'white')
        actual = Image.new('RGB', (20, 11), 'white')
        changed, diff = pixel_difference(expected, actual)
        self.assertEqual(changed, 20)
        self.assertEqual(diff.size, actual.size)
