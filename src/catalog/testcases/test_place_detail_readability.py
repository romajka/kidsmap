from django.test import TestCase
from django.utils.translation import override

from catalog.services.place_schedule import WEEKDAY_ORDER, sync_place_schedule
from catalog.testcases.utils import create_ready_place


class PlaceDetailReadabilityTests(TestCase):
    def test_free_place_without_tariffs_shows_price_in_pricing_section(self):
        place = create_ready_place(with_pricing_plan=False, price_mode="free")
        with override("ru"):
            response = self.client.get(place.get_absolute_url())

        self.assertContains(response, '<p class="detail-pricing-price">Бесплатно</p>', html=True)

    def test_round_the_clock_schedule_lists_all_seven_days(self):
        place = create_ready_place(schedule_mode="always_open", with_schedule_days=False)
        with override("ru"):
            response = self.client.get(place.get_absolute_url())

        self.assertContains(response, '<span class="detail-week__time">24 часа</span>', count=7, html=True)
        self.assertContains(response, 'href="#schedule"')

    def test_regular_schedule_with_all_days_open_around_the_clock_lists_the_week(self):
        place = create_ready_place(with_schedule_days=False)
        sync_place_schedule(place, [
            {"weekday": weekday, "is_closed": False, "is_24_hours": True, "intervals": []}
            for weekday in WEEKDAY_ORDER
        ])

        with override("ru"):
            response = self.client.get(place.get_absolute_url())

        self.assertContains(response, '<span class="detail-week__time">24 часа</span>', count=7, html=True)
