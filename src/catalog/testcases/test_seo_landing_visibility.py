from django.test import TestCase

from catalog.models import Activity, CatalogContentSettings, OfferingGroup, Place
from catalog.services.seo_landing_visibility import (
    build_seo_landing_visibility,
    seo_landing_place_queryset,
)
from catalog.testcases.utils import create_quality_place


class SeoLandingIndexabilityTests(TestCase):
    weak_slug = "threshold-page"
    strong_slug = "strong-page"

    def setUp(self):
        content_settings = CatalogContentSettings.get_solo()
        content_settings.seo_pages_json = {
            language: {
                self.weak_slug: self._page(
                    title={
                        "az": "Hədd səhifəsi",
                        "ru": "Страница порога",
                        "en": "Threshold page",
                    }[language],
                    catalog_query="?category=EDU",
                ),
                self.strong_slug: self._page(
                    title={
                        "az": "Güclü seçim",
                        "ru": "Сильная подборка",
                        "en": "Strong collection",
                    }[language],
                    catalog_query="?category=ART",
                ),
            }
            for language in ("az", "ru", "en")
        }
        content_settings.save(update_fields=["seo_pages_json", "updated_at"])
        self.content_settings = content_settings

    @staticmethod
    def _page(*, title, catalog_query):
        return {
            "title": title,
            "meta_description": f"{title}: verified KidsMap listings.",
            "intro": f"{title}: current catalog results.",
            "benefits": ["Current public listings"],
            "catalog_query": catalog_query,
            "faq": [["How are listings selected?", "By the real catalog filter."]],
        }

    @staticmethod
    def _landing_paths(slug):
        return (
            f"/catalog/{slug}/",
            f"/ru/catalog/{slug}/",
            f"/en/catalog/{slug}/",
        )

    def _create_places(self, count, *, category):
        for index in range(count):
            create_quality_place(
                name=f"Quality {category} place {index}",
                name_az=f"Keyfiyyətli {category} məkanı {index}",
                category=category,
            )

    def test_zero_cards_keeps_all_languages_available_but_noindex(self):
        expected_count_labels = (
            "0 məkan tapıldı",
            "Найдено 0 карточек",
            "0 listings found",
        )

        for path, count_label in zip(
            self._landing_paths(self.weak_slug), expected_count_labels
        ):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertContains(
                    response,
                    '<meta name="robots" content="noindex,follow" />',
                    html=False,
                )
                self.assertNotContains(response, '<meta name="googlebot"')
                self.assertContains(response, count_label)
                self.assertContains(
                    response,
                    f'<link rel="alternate" hreflang="az" href="http://testserver/catalog/{self.weak_slug}/" />',
                    html=False,
                )
                self.assertContains(
                    response,
                    f'<link rel="alternate" hreflang="ru" href="http://testserver/ru/catalog/{self.weak_slug}/" />',
                    html=False,
                )
                self.assertContains(
                    response,
                    f'<link rel="alternate" hreflang="en" href="http://testserver/en/catalog/{self.weak_slug}/" />',
                    html=False,
                )

        sitemap = self.client.get("/sitemap.xml")
        self.assertNotContains(sitemap, f"/catalog/{self.weak_slug}/")

    def test_four_cards_stays_noindex_and_is_hidden_from_useful_collections(self):
        self._create_places(4, category="EDU")
        self._create_places(5, category="ART")

        weak_response = self.client.get(f"/ru/catalog/{self.weak_slug}/")
        strong_response = self.client.get(f"/ru/catalog/{self.strong_slug}/")
        sitemap = self.client.get("/sitemap.xml")

        self.assertContains(weak_response, "Найдено 4 карточки")
        self.assertContains(
            weak_response,
            '<meta name="robots" content="noindex,follow" />',
            html=False,
        )
        self.assertContains(weak_response, "Сильная подборка")
        self.assertNotContains(strong_response, "Страница порога")
        self.assertNotContains(sitemap, f"/catalog/{self.weak_slug}/")
        self.assertContains(sitemap, f"/catalog/{self.strong_slug}/")

    def test_five_cards_automatically_indexes_all_languages_and_returns_to_sitemap(self):
        self._create_places(5, category="EDU")
        create_quality_place(
            name="Excluded draft place",
            name_az="Dərc olunmamış məkan",
            category="EDU",
            status=Place.STATUS_DRAFT,
        )

        for path in self._landing_paths(self.weak_slug):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertContains(
                    response,
                    '<meta name="robots" content="index,follow,max-image-preview:large,max-snippet:-1,max-video-preview:-1" />',
                    html=False,
                )
                self.assertContains(
                    response,
                    f'<link rel="alternate" hreflang="x-default" href="http://testserver/catalog/{self.weak_slug}/" />',
                    html=False,
                )

        ru_response = self.client.get(f"/ru/catalog/{self.weak_slug}/")
        self.assertContains(ru_response, "Найдено 5 карточек")

        sitemap = self.client.get("/sitemap.xml")
        for path in self._landing_paths(self.weak_slug):
            self.assertContains(sitemap, path)

        filtered_catalog = self.client.get("/ru/catalog/", {"category": "EDU"})
        self.assertContains(filtered_catalog, '<meta name="robots" content="noindex,follow" />', html=False)

    def test_published_groups_set_category_threshold_in_catalog_landing_and_sitemap(self):
        self._create_places(4, category="EDU")
        self._create_places(4, category="ART")
        mixed = create_quality_place(name_az="Mixed lessons", category="EDU")
        activity = Activity.objects.create(
            place=mixed, status="published", name_az="Painting", program_snapshot={"category_id": "ART"}
        )
        for name in ("Monday", "Friday"):
            OfferingGroup.objects.create(activity=activity, name_az=name, age_from=4, age_to=10)

        self.assertEqual(seo_landing_place_queryset("?category=EDU").count(), 4)
        self.assertEqual(seo_landing_place_queryset("?category=ART").count(), 5)
        with self.assertNumQueries(2):
            visibility = build_seo_landing_visibility(self.content_settings)
        for language in ("az", "ru", "en"):
            pages = visibility.pages(language)
            self.assertEqual(pages[self.weak_slug]["matching_count"], 4)
            self.assertEqual(pages[self.strong_slug]["matching_count"], 5)
        self.assertEqual(visibility.indexable_slugs, {self.strong_slug})
        sitemap = self.client.get("/sitemap.xml")
        for path in self._landing_paths(self.weak_slug):
            self.assertNotContains(sitemap, path)
            self.assertContains(self.client.get(path), 'name="robots" content="noindex,follow"')
        for path in self._landing_paths(self.strong_slug):
            self.assertContains(sitemap, path)
            self.assertContains(self.client.get(path), 'name="robots" content="index,follow,')

    def test_category_and_district_counts_follow_group_and_venue_visibility(self):
        from django.utils import timezone

        from catalog.services.catalog_aggregate_scope import catalog_aggregate_scope
        from catalog.services.seo_landing_visibility import _matching_counts

        queries = {"?category=ART&district=baku", "?category=EDU&district=baku", "?district=baku"}
        for district, status in (("baku_yasamal", Place.STATUS_DRAFT), ("ganja", Place.STATUS_PUBLISHED)):
            place = create_quality_place(
                category="ART", district=district, status=status,
                address=f"{district} fixture address", lat=None, lng=None,
            )
            self.assertEqual(place.district, district)
            activity = Activity.objects.create(place=place, status="published", name_az="Art", category_id="ART")
            OfferingGroup.objects.create(activity=activity, name_az="Morning")

        place = create_quality_place(category="EDU", district="baku_yasamal")
        activity = Activity.objects.create(place=place, status="published", name_az="Art", category_id="ART")
        group = OfferingGroup.objects.create(activity=activity, name_az="Morning")
        for stage in ("published", "group_archived", "activity_archived"):
            with self.subTest(stage=stage):
                if stage == "group_archived":
                    group.archived_at = timezone.now()
                    group.save(update_fields=["archived_at"])
                if stage == "activity_archived":
                    activity.archived_at = timezone.now()
                    activity.save(update_fields=["archived_at"])
                expected = {query: seo_landing_place_queryset(query).count() for query in queries}
                self.assertEqual(expected["?category=ART&district=baku"], int(stage == "published"))
                self.assertEqual(expected["?category=EDU&district=baku"], int(stage == "activity_archived"))
                self.assertEqual(expected["?district=baku"], 1)
                self.assertEqual(_matching_counts(queries), expected)
                with catalog_aggregate_scope():
                    self.assertEqual(_matching_counts(queries), expected)

    def test_text_search_includes_place_and_group_names_once_per_public_place(self):
        from catalog.services.catalog_search import matching_groups
        from catalog.services.filtering import PlaceListFilters
        from catalog.services.seo_landing_visibility import _matching_counts

        filters = PlaceListFilters(query="Orchid")
        venue = create_quality_place(name_az="Orchid club", district="baku_yasamal")
        other = create_quality_place(name_az="Dance club", district="baku_yasamal")
        for place, name in ((venue, "Morning"), (other, "Orchid")):
            activity = Activity.objects.create(place=place, status="published", name_az="Dance", category_id="ART")
            for day in ("Monday", "Friday"):
                OfferingGroup.objects.create(activity=activity, name_az=f"{name} {day}")
        draft = Activity.objects.create(place=other, name_az="SecretOrchid", status="draft")
        OfferingGroup.objects.create(activity=draft, name_az="SecretOrchid")
        self.assertEqual(matching_groups(filters).filter(activity__place__in=[venue, other]).count(), 4)
        names = matching_groups(filters, include_place_text=False)
        self.assertEqual(list(names.values_list("activity__place_id", flat=True)), [other.pk, other.pk])

        queries = {
            "?q=Orchid": 2, "?q=Orchid&district=baku": 2, "?q=Orchid&district=ganja": 0,
            "?q=SecretOrchid": 0, "?q=Orchid&category=ART": 2, "?category=ART": 2,
        }
        actual = {q: seo_landing_place_queryset(q).count() for q in queries}
        self.assertEqual(actual, queries)
        with self.assertNumQueries(2):
            self.assertEqual(_matching_counts(set(queries)), actual)

    def test_current_landing_filters_are_counted_in_one_database_query(self):
        # One feature-flag lookup from public_place_queryset plus one aggregate
        # for every SEO landing configured in all three languages.
        with self.assertNumQueries(2):
            visibility = build_seo_landing_visibility(self.content_settings)

        self.assertEqual(visibility.pages("az")[self.weak_slug]["matching_count"], 0)
