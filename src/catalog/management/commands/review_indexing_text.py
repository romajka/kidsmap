import json

from django.core.management.base import BaseCommand

from catalog.models import Place
from catalog.services.content_quality import public_place_queryset
from catalog.services.indexing_text import review_texts
from catalog.services.place_editorial import split_public_text
from catalog.services.place_urls import place_path_for_language
from catalog.services.public_languages import available_languages
from catalog.services.public_presentation import translated


def public_descriptions():
    for place in public_place_queryset(Place.objects.all()).order_by('pk').iterator():
        for language in available_languages(place):
            text, _ = translated(place, "description", language)
            body, _ = split_public_text(text)
            yield place_path_for_language(place, language), language, body


class Command(BaseCommand):
    help = "Read-only review of public place descriptions. Output contains only counts and public paths."

    def handle(self, **options):
        self.stdout.write(json.dumps(review_texts(public_descriptions()), ensure_ascii=False, indent=2))
