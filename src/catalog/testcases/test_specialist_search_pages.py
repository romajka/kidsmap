from django.test import TestCase, override_settings

from catalog.models import Region, SiteSettings, Specialist, SpecialistPracticeLocation, SpecialistSpecialization


@override_settings(PUBLIC_BASE_URL="https://kidsmap.az")
class SpecialistSearchPagesTests(TestCase):
    english_path = "/ru/specialists/collections/english-teachers-baku/"
    online_path = "/ru/specialists/collections/online-tutors/"

    @classmethod
    def setUpTestData(cls):
        settings = SiteSettings.get_solo()
        settings.specialists_section_enabled = True
        settings.save()
        cls.baku, _ = Region.objects.get_or_create(key="baku", defaults={"name_ru": "Баку"})
        cls.english, _ = SpecialistSpecialization.objects.get_or_create(
            code="english_teacher", defaults={"name_ru": "Английский язык"}
        )
        cls.math, _ = SpecialistSpecialization.objects.get_or_create(
            code="math_tutor", defaults={"name_ru": "Математика"}
        )

    def make_profile(self, slug, *, subject=None, local=True, published=True):
        profile = Specialist.objects.create(
            name=slug,
            slug=slug,
            consultation_format=Specialist.FORMAT_OFFLINE if local else Specialist.FORMAT_ONLINE,
            status=Specialist.STATUS_PUBLISHED if published else Specialist.STATUS_DRAFT,
            is_active=True,
        )
        profile.specializations.add(subject or self.english)
        if local:
            SpecialistPracticeLocation.objects.create(specialist=profile, region=self.baku, address="Учебный адрес")
        return profile

    def test_localized_directory_title_and_placement_link(self):
        for prefix, heading in (
            ("/ru", "в Баку"),
            ("", "Bakıda"),
            ("/en", "in Baku"),
        ):
            response = self.client.get(f"{prefix}/specialists/")
            self.assertContains(response, heading)
            self.assertContains(response, f'href="{prefix}/for-specialists/"')

    def test_placement_page_describes_the_profile_offer_and_is_linked_from_home(self):
        self.make_profile("example-teacher")
        response = self.client.get("/ru/for-specialists/")
        self.assertContains(response, "Разместите анкету педагога")
        self.assertContains(response, 'href="/ru/specialists/example-teacher/"')
        self.assertContains(self.client.get("/ru/"), 'href="/ru/for-specialists/"')

    def test_collection_uses_subject_and_local_format_on_all_languages(self):
        for number in range(3):
            self.make_profile(f"local-english-{number}")
        self.make_profile("remote-english", local=False)
        self.make_profile("local-math", subject=self.math)
        self.make_profile("draft-english", published=False)

        for prefix, title in (
            ("/ru", "Преподаватели английского языка в Баку"),
            ("", "Bakıda ingilis dili müəllimləri"),
            ("/en", "English tutors in Baku"),
        ):
            path = f"{prefix}/specialists/collections/english-teachers-baku/"
            response = self.client.get(path)
            self.assertContains(response, title)
            self.assertContains(response, "local-english-2")
            self.assertNotContains(response, "remote-english")
            self.assertNotContains(response, "local-math")
            self.assertNotContains(response, "draft-english")
            self.assertContains(response, f'rel="canonical" href="https://kidsmap.az{path}"')
            self.assertContains(response, 'name="robots" content="index,follow')
            self.assertContains(response, f'href="{prefix}/specialists/"')

        sitemap = self.client.get("/sitemap.xml")
        self.assertContains(sitemap, f"<loc>https://kidsmap.az{self.english_path}</loc>")
        self.assertContains(self.client.get("/ru/specialists/"), f'href="{self.english_path}"')

    def test_thin_collections_stay_out_of_the_index(self):
        self.make_profile("only-local-english")
        self.assertContains(self.client.get(self.english_path), 'name="robots" content="noindex,follow"')
        self.assertNotContains(self.client.get("/sitemap.xml"), f"<loc>https://kidsmap.az{self.english_path}</loc>")
        self.assertEqual(self.client.get("/ru/specialists/collections/unknown/").status_code, 404)

    def test_online_collection_uses_real_online_format(self):
        self.make_profile("offline-teacher")
        self.make_profile("online-teacher", local=False)
        response = self.client.get(self.online_path)
        self.assertContains(response, "Репетиторы онлайн")
        self.assertContains(response, "online-teacher")
        self.assertNotContains(response, "offline-teacher")

    def test_page_two_is_linked_and_uses_its_own_canonical(self):
        for number in range(13):
            self.make_profile(f"local-english-{number:02}")
        self.assertContains(self.client.get(self.english_path), f'href="{self.english_path}?page=2"')
        response = self.client.get(self.english_path, {"page": 2})
        self.assertContains(response, f'rel="canonical" href="https://kidsmap.az{self.english_path}?page=2"')
        self.assertContains(response, 'name="robots" content="index,follow')
        self.assertEqual(self.client.get(self.english_path, {"page": 3}).status_code, 404)

    def test_filter_combinations_remain_noindex(self):
        response = self.client.get("/ru/specialists/", {"region": "baku", "specialization": "tutor"})
        self.assertContains(response, 'name="robots" content="noindex,follow"')
        for number in range(3):
            self.make_profile(f"local-english-{number}")
        response = self.client.get(self.english_path, {"subject": "math_tutor"})
        self.assertRedirects(response, self.english_path, status_code=301, fetch_redirect_response=False)
