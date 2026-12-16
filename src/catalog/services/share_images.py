"""Editorial covers for links to public KidsMap sections and collections."""

from mimetypes import guess_type
from urllib.parse import urlsplit

from django.templatetags.static import static
from django.utils.translation import override, pgettext_lazy

from catalog.services.public_urls import build_public_absolute_uri


SITE_COVER = 'img/home/share-family-map'
SITE_COVER_ALT = pgettext_lazy(
    "KidsMap home share image",
    "Дети с родителями выбирают маршрут для семейной прогулки на карте Баку.",
)
EVENT_COVER_ALT = pgettext_lazy(
    "Afisha share image",
    "KidsMap. Афиша для детей. Иллюстрация семейного события под открытым небом в Баку.",
)
TOPIC_COVER_ALT = {
    "catalog": pgettext_lazy("KidsMap section share image", "Семья изучает карту детских кружков и секций в Баку."),
    "guides": pgettext_lazy("KidsMap section share image", "Мама и ребёнок листают путеводитель по паркам и музеям."),
    "organizations": pgettext_lazy(
        "KidsMap section share image", "Мама и ребёнок идут по кварталу с учебными и творческими центрами.",
    ),
    "specialists": pgettext_lazy("KidsMap section share image", "Педагоги и мама помогают ребёнку выполнить задание."),
    "courses": pgettext_lazy("KidsMap section share image", "Дети проводят опыт на занятии с преподавателем."),
    "art": pgettext_lazy("KidsMap section share image", "Дети рисуют и лепят из глины в творческой мастерской."),
    "tech": pgettext_lazy("KidsMap section share image", "Дети программируют небольшого робота на ноутбуке."),
    "sport": pgettext_lazy(
        "KidsMap section share image", "Дети разминаются с тренером на открытой спортивной площадке.",
    ),
    "judo": pgettext_lazy("KidsMap section share image", "Дети кланяются друг другу перед тренировкой по дзюдо."),
    "online": pgettext_lazy("KidsMap section share image", "Ребёнок занимается с репетитором онлайн из дома."),
    "support": pgettext_lazy(
        "KidsMap section share image", "Ребёнок рассматривает карточки со специалистом, рядом сидит мама.",
    ),
}

SITE_SHARE_ROUTES = frozenset({
    'about', 'faq_page', 'contacts', 'add_place', 'site_reviews', 'place_reviews',
})
SECTION_TOPICS = {
    'place_list': 'catalog',
    'place_new': 'catalog',
    'parent_guide_index': 'guides',
    'organization_list': 'organizations',
    'specialist_list': 'specialists',
}
CATALOG_LANDING_TOPICS = {
    'kursy-dlya-detey-v-baku': 'courses',
    'sportivnye-sekcii-v-baku': 'sport',
    'dzudo-dlya-detey-v-baku': 'judo',
    'tvorcheskie-kruzhki-v-baku': 'art',
    'programmirovanie-dlya-detey-baku': 'tech',
}
SPECIALIST_COLLECTION_TOPICS = {
    'school-prep-baku': 'courses',
    'primary-school-teachers-baku': 'courses',
    'online-tutors': 'online',
    'speech-therapists-baku': 'support',
    'child-psychologists-baku': 'support',
}
GUIDE_SHARE_SLUGS = frozenset({'baku-with-kids', 'museums', 'parks', 'play-centers', 'sport'})


def build_webp_share_image(request, asset, alt):
    return {
        'url': build_public_absolute_uri(request, static(f'{asset}.webp')),
        'jpeg_url': build_public_absolute_uri(request, static(f'{asset}.jpg')),
        'alt': alt,
        'type': 'image/webp',
        'width': 1200,
        'height': 630,
    }


def share_language(request):
    return (getattr(request, 'LANGUAGE_CODE', '') or 'az').split('-', 1)[0]


def _cover_alt(message, language):
    with override(language if language in ('az', 'ru', 'en') else 'az'):
        return str(message)


def site_cover_alt(language):
    return _cover_alt(SITE_COVER_ALT, language)


def build_event_share_image(request):
    language = share_language(request)
    if language not in ('az', 'ru', 'en'):
        language = 'az'
    return build_webp_share_image(request, f'img/events/share-{language}', _cover_alt(EVENT_COVER_ALT, language))


def build_editorial_share_image(request, match, guide_image):
    route = getattr(match, 'url_name', '')
    language = share_language(request)
    if route in SITE_SHARE_ROUTES:
        return build_webp_share_image(request, SITE_COVER, site_cover_alt(language))
    if route == 'event_suggest':
        return build_event_share_image(request)
    if route == 'parent_guide' and guide_image:
        slug = match.kwargs['slug']
        if slug in GUIDE_SHARE_SLUGS and not guide_image.get('custom_cover'):
            return build_webp_share_image(request, f'img/share/guide-{slug}', guide_image['caption'])
        media_type = guide_image.get('type') or guess_type(urlsplit(guide_image['url']).path)[0]
        return {**guide_image, 'alt': guide_image['caption'], 'type': media_type}

    if route == 'seo_landing':
        topic = CATALOG_LANDING_TOPICS.get(match.kwargs['seo_slug'], 'catalog')
    elif route == 'specialist_collection':
        topic = SPECIALIST_COLLECTION_TOPICS.get(match.kwargs['collection_slug'], 'specialists')
    else:
        topic = SECTION_TOPICS.get(route)
    if not topic:
        return {}
    alt = _cover_alt(TOPIC_COVER_ALT[topic], language)
    return build_webp_share_image(request, f'img/share/{topic}', alt)
