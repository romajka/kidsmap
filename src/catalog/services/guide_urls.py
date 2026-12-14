"""Localized collection links. Existing editorial content keeps stable internal keys."""
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.urls.converters import SlugConverter
from django.utils.functional import lazy
from django.utils.translation import get_language, override

SEGMENTS = {'az': 'secmeler', 'ru': 'podborki', 'en': 'collections'}
BUILTIN_SLUGS = {
    'baku-with-kids': {'az': 'usaqla-bakida', 'ru': 'baku-s-detmi', 'en': 'baku-with-kids'},
    'sport': {'az': 'idman', 'ru': 'sport', 'en': 'sport'},
    'museums': {'az': 'muzeyler', 'ru': 'muzei', 'en': 'museums'},
    'parks': {'az': 'parklar', 'ru': 'parki', 'en': 'parks'},
    'play-centers': {'az': 'oyun-merkezleri', 'ru': 'igrovye-centry', 'en': 'play-centers'},
}
RESERVED_GUIDE_SLUGS = frozenset(
    {'preview', *BUILTIN_SLUGS} | {slug for row in BUILTIN_SLUGS.values() for slug in row.values()}
)


def validate_guide_slug(value):
    if value.lower() in RESERVED_GUIDE_SLUGS:
        raise ValidationError('Этот адрес уже используется. Выберите другой.', code='reserved_guide_slug')


def guide_language():
    lang = (get_language() or 'az').split('-', 1)[0]
    return lang if lang in SEGMENTS else 'az'


def _route(suffix):
    return f'{SEGMENTS[guide_language()]}/{suffix}'


guide_route = lazy(_route, str)


class GuideSlugConverter(SlugConverter):
    """Map only built-ins. The active-language database slug passes through unchanged."""

    def to_python(self, value):
        if value in RESERVED_GUIDE_SLUGS:
            language = guide_language()
            for key, slugs in BUILTIN_SLUGS.items():
                if value == slugs[language]:
                    return key
            raise ValueError  # Do not serve another language's URL as a duplicate.
        return value

    def to_url(self, value):
        if value in BUILTIN_SLUGS:
            return BUILTIN_SLUGS[value][guide_language()]
        return value


def guide_paths(guide=None):
    """Hub (None), built-in (key) or a single already-loaded GuideCollection."""
    paths = {}
    for lang in SEGMENTS:
        with override(lang):
            if guide is None:
                paths[lang] = reverse('parent_guide_index')
            else:
                slug = guide if isinstance(guide, str) else getattr(guide, f'slug_{lang}')
                if slug:
                    paths[lang] = reverse('parent_guide', kwargs={'slug': slug})
    return paths
