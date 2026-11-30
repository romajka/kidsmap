from django.test import SimpleTestCase
from django.utils.translation import override, pgettext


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
