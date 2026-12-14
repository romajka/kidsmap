from django.test import SimpleTestCase
from django.utils.translation import npgettext, override, pgettext


class PublicGettextContractTests(SimpleTestCase):
    def test_russian_contexts_resolve_before_the_azerbaijani_fallback(self):
        with override("ru"):
            for context, message in (
                ("Site header", "Русский"),
                ("Site footer", "Гиды для родителей"),
                ("Home page", "Карта детских мест Азербайджана"),
                ("Place catalog", "КАТАЛОГ КРУЖКОВ И СЕКЦИЙ"),
                ("FAQ vote acknowledgement", "Спасибо за ваш отзыв!"),
            ):
                with self.subTest(context=context):
                    self.assertEqual(pgettext(context, message), message)

    def test_public_counters_preserve_their_visible_plural_forms(self):
        from catalog.controllers.seo_controller import SeoController
        from catalog.templatetags.catalog_i18n import favorite_count, parent_review_label

        messages = (
            ("SEO landing result count", "Найдена %(count)s карточка", "Найдено %(count)s карточек"),
            ("Place favorite count", "Сохранил %(count)s пользователь", "Сохранили %(count)s пользователей"),
            ("Homepage parent review count", "отзыв родителей", "отзывов родителей"),
        )
        for language, rows in (
            ("az", (
                (0, "0 məkan tapıldı", "0 istifadəçi saxlayıb", "valideyn rəyi"),
                (1, "1 məkan tapıldı", "1 istifadəçi saxlayıb", "valideyn rəyi"),
                (21, "21 məkan tapıldı", "21 istifadəçi saxlayıb", "valideyn rəyi"),
            )),
            ("en", (
                (0, "0 listings found", "Saved by 0 users", "parent reviews"),
                (1, "1 listing found", "Saved by 1 user", "parent review"),
                (2, "2 listings found", "Saved by 2 users", "parent reviews"),
                (21, "21 listings found", "Saved by 21 users", "parent reviews"),
            )),
            ("ru", (
                (0, "Найдено 0 карточек", "Сохранили 0 пользователей", "отзывов родителей"),
                (1, "Найдена 1 карточка", "Сохранил 1 пользователь", "отзыв родителей"),
                (2, "Найдено 2 карточки", "Сохранили 2 пользователя", "отзыва родителей"),
                (11, "Найдено 11 карточек", "Сохранили 11 пользователей", "отзывов родителей"),
                (21, "Найдена 21 карточка", "Сохранил 21 пользователь", "отзыв родителей"),
                (22, "Найдено 22 карточки", "Сохранили 22 пользователя", "отзыва родителей"),
                (114, "Найдено 114 карточек", "Сохранили 114 пользователей", "отзывов родителей"),
            )),
        ):
            for count, *expected in rows:
                with self.subTest(language=language, count=count), override(language):
                    translated = [npgettext(*message, count) % {"count": count} for message in messages]
                    self.assertEqual(translated, expected)
                    self.assertEqual(favorite_count(str(count)), expected[1])
                    self.assertEqual(parent_review_label(count), expected[2])
                with override("az" if language != "az" else "en"):
                    self.assertEqual(
                        SeoController._matching_count_label(language_code=language, count=count), expected[0],
                    )
        with override("fr"):
            self.assertEqual(favorite_count("invalid"), "Сохранили 0 пользователей")
            self.assertEqual(parent_review_label(None), "отзывов родителей")
            self.assertEqual(SeoController._matching_count_label(language_code="fr", count=2), "Найдено 2 карточки")

    def test_parent_guide_count_preserves_its_plural_forms(self):
        from catalog.parent_guide_hub import guides_word

        for language, count, expected in (
            ("az", 1, "1 seçmə"),
            ("az", 3, "3 seçmə"),
            ("en", 1, "1 collection"),
            ("en", 3, "3 collections"),
            ("ru", 1, "1 подборка"),
            ("ru", 3, "3 подборки"),
            ("ru", 11, "11 подборок"),
            ("ru", 21, "21 подборка"),
            ("ru", 24, "24 подборки"),
        ):
            with self.subTest(language=language, count=count):
                self.assertEqual(guides_word(count, language), expected)

    def test_place_catalog_filter_context_preserves_language_specific_prefixes(self):
        for language, expected in (
            ("az", "Bakı"),
            ("ru", "Регион / район: Bakı"),
            ("en", "District: Bakı"),
        ):
            with self.subTest(language=language), override(language):
                message = pgettext("Place catalog filter chip", "Регион / район: %(value)s")
                self.assertEqual(message % {"value": "Bakı"}, expected)

    def test_place_catalog_event_count_preserves_its_plural_forms(self):
        for language, count, expected in (
            ("az", 0, "0 tədbir tapıldı"),
            ("en", 1, "1 event found"),
            ("en", 2, "2 events found"),
            ("ru", 1, "Найдено 1 мероприятие"),
            ("ru", 2, "Найдено 2 мероприятия"),
            ("ru", 11, "Найдено 11 мероприятий"),
            ("ru", 21, "Найдено 21 мероприятие"),
        ):
            with self.subTest(language=language, count=count), override(language):
                message = npgettext(
                    "Place catalog result count",
                    "Найдено %(count)s мероприятие",
                    "Найдено %(count)s мероприятий",
                    count,
                )
                self.assertEqual(message % {"count": count}, expected)


class EditorGettextContractTests(SimpleTestCase):
    def test_moderation_labels_keep_status_and_scope_wording(self):
        for language, pending, critical in (
            ("az", "Yoxlamada", "Kritik müddət"),
            ("ru", "На проверке", "Критический срок"),
            ("en", "Pending", "Critical"),
        ):
            with self.subTest(language=language), override(language):
                self.assertEqual(pgettext("Moderation hub", "На проверке"), pending)
                self.assertEqual(pgettext("Moderation hub", "Критический срок"), critical)

    def test_volunteer_editor_resolves_interpolated_help_in_supported_locales(self):
        from catalog.services.permanent_place_rules import editor_pgettext

        message = "Обязательных пунктов осталось: {count}. Нажмите «Исправить», чтобы перейти к полю."
        for language, expected in (
            ("az", "Qalan məcburi bəndlər: 2. Sahəyə keçmək üçün «Düzəlt» seçin."),
            ("ru-RU", "Обязательных пунктов осталось: 2. Нажмите «Исправить», чтобы перейти к полю."),
            ("en", "Required items remaining: 2. Select Fix to open the field."),
            ("es", "Обязательных пунктов осталось: 2. Нажмите «Исправить», чтобы перейти к полю."),
        ):
            with self.subTest(language=language), override(language):
                self.assertEqual(editor_pgettext("Volunteer place editor", message).format(count=2), expected)

    def test_appeal_and_legacy_place_editor_copy_remains_distinct(self):
        for language, appeal_heading, select_category in (
            ("az", "Apellyasiyalarım", "Kateqoriya seçin"),
            ("ru", "Мои апелляции", "Выберите категорию"),
            ("en", "My appeals", "Select category"),
        ):
            with self.subTest(language=language), override(language):
                self.assertEqual(pgettext("Appeal inbox page", "Мои апелляции"), appeal_heading)
                self.assertEqual(
                    pgettext("Legacy place wizard", "Выберите категорию"),
                    select_category,
                )

    def test_contact_labels_and_event_price_messages_use_distinct_gettext_contexts(self):
        for language, organization, price in (
            ("az", "Məsul təşkilat", "15 AZN-dan"),
            ("ru", "Ответственная организация", "от 15 AZN"),
            ("en", "Responsible organization", "from 15 AZN"),
        ):
            with self.subTest(language=language), override(language):
                self.assertEqual(pgettext("Contact form", "Ответственная организация"), organization)
                self.assertEqual(pgettext("Event price", "от {value}").format(value="15 AZN"), price)

    def test_place_editors_localize_taxonomy_search_and_volunteer_navigation(self):
        for language, search, stay in (
            ("az", "Kateqoriya axtarın...", "Doldurmağa davam et"),
            ("ru", "Поиск категории...", "Продолжить заполнение"),
            ("en", "Search categories...", "Keep editing"),
        ):
            with self.subTest(language=language), override(language):
                self.assertEqual(pgettext("Staff taxonomy picker", "Поиск категории..."), search)
                self.assertEqual(pgettext("Volunteer editor navigation", "Продолжить заполнение"), stay)
