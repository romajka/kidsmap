"""Editorial covers for links to public KidsMap sections and collections."""

from django.templatetags.static import static

from catalog.services.public_urls import build_public_absolute_uri


SITE_COVER = 'img/home/share-family-map'
SITE_COVER_ALT = {
    'az': 'Uşaqlar valideynləri ilə Bakı xəritəsində ailəvi gəzinti marşrutu seçirlər.',
    'ru': 'Дети с родителями выбирают маршрут для семейной прогулки на карте Баку.',
    'en': 'Children and their parents use a map of Baku to plan a family outing.',
}
EVENT_COVER_ALT = {
    'az': 'KidsMap. Uşaqlar üçün afişa. Bakıda açıq havada ailəvi tədbirin illüstrasiyası.',
    'ru': 'KidsMap. Афиша для детей. Иллюстрация семейного события под открытым небом в Баку.',
    'en': 'KidsMap. Kids’ events. Illustration of an outdoor family event in Baku.',
}
TOPIC_COVER_ALT = {
    'catalog': {
        'az': 'Ailə Bakıda uşaq dərnəklərini xəritədə araşdırır.',
        'ru': 'Семья изучает карту детских кружков и секций в Баку.',
        'en': 'A family explores a map of children’s clubs and activities in Baku.',
    },
    'guides': {
        'az': 'Valideyn və uşaq parklar və muzeylər haqqında bələdçiyə baxırlar.',
        'ru': 'Мама и ребёнок листают путеводитель по паркам и музеям.',
        'en': 'A parent and child browse an illustrated guide to parks and museums.',
    },
    'organizations': {
        'az': 'Valideyn və uşaq tədris və yaradıcılıq mərkəzlərinin yerləşdiyi məhəllədə gəzirlər.',
        'ru': 'Мама и ребёнок идут по кварталу с учебными и творческими центрами.',
        'en': 'A parent and child walk through a neighborhood of learning and arts centers.',
    },
    'specialists': {
        'az': 'Müəllimlər və valideyn uşağa dərs tapşırığını yerinə yetirməyə kömək edirlər.',
        'ru': 'Педагоги и мама помогают ребёнку выполнить задание.',
        'en': 'Teachers and a parent help a child with a learning activity.',
    },
    'courses': {
        'az': 'Uşaqlar müəllimin köməyi ilə dərsdə təcrübə aparırlar.',
        'ru': 'Дети проводят опыт на занятии с преподавателем.',
        'en': 'Children work on a classroom experiment with a teacher.',
    },
    'art': {
        'az': 'Uşaqlar yaradıcılıq dərnəyində rəsm çəkir və gil qab düzəldirlər.',
        'ru': 'Дети рисуют и лепят из глины в творческой мастерской.',
        'en': 'Children paint and shape clay in an art workshop.',
    },
    'tech': {
        'az': 'Uşaqlar noutbukda kiçik robotu proqramlaşdırırlar.',
        'ru': 'Дети программируют небольшого робота на ноутбуке.',
        'en': 'Children use a laptop to program a small robot.',
    },
    'sport': {
        'az': 'Uşaqlar məşqçi ilə açıq havada idman məşqinə hazırlaşırlar.',
        'ru': 'Дети разминаются с тренером на открытой спортивной площадке.',
        'en': 'Children warm up with a coach on an outdoor sports field.',
    },
    'judo': {
        'az': 'Uşaqlar cüdo məşqindən əvvəl bir-birinə təzim edirlər.',
        'ru': 'Дети кланяются друг другу перед тренировкой по дзюдо.',
        'en': 'Children bow to one another before a judo lesson.',
    },
    'online': {
        'az': 'Uşaq evdən repetitorla onlayn dərs keçir.',
        'ru': 'Ребёнок занимается с репетитором онлайн из дома.',
        'en': 'A child takes an online tutoring lesson at home.',
    },
    'support': {
        'az': 'Uşaq valideyninin yanında mütəxəssislə şəkilli kartlara baxır.',
        'ru': 'Ребёнок рассматривает карточки со специалистом, рядом сидит мама.',
        'en': 'A child looks at picture cards with a specialist while a parent sits nearby.',
    },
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


def build_event_share_image(request):
    language = share_language(request)
    if language not in EVENT_COVER_ALT:
        language = 'az'
    return build_webp_share_image(request, f'img/events/share-{language}', EVENT_COVER_ALT[language])


def build_editorial_share_image(request, match, guide_image):
    route = getattr(match, 'url_name', '')
    language = share_language(request)
    if route in SITE_SHARE_ROUTES:
        return build_webp_share_image(request, SITE_COVER, SITE_COVER_ALT.get(language, SITE_COVER_ALT['az']))
    if route == 'event_suggest':
        return build_event_share_image(request)
    if route == 'parent_guide' and guide_image:
        slug = match.kwargs['slug']
        if slug in GUIDE_SHARE_SLUGS:
            return build_webp_share_image(request, f'img/share/guide-{slug}', guide_image['caption'])
        return {**guide_image, 'alt': guide_image['caption'], 'type': 'image/webp'}

    if route == 'seo_landing':
        topic = CATALOG_LANDING_TOPICS.get(match.kwargs['seo_slug'], 'catalog')
    elif route == 'specialist_collection':
        topic = SPECIALIST_COLLECTION_TOPICS.get(match.kwargs['collection_slug'], 'specialists')
    else:
        topic = SECTION_TOPICS.get(route)
    if not topic:
        return {}
    alt = TOPIC_COVER_ALT[topic]
    return build_webp_share_image(request, f'img/share/{topic}', alt.get(language, alt['az']))
