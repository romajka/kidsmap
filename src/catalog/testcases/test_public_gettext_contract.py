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
