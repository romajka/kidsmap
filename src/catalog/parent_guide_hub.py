"""The public shelf combines built-in parent guides and editor-created collections."""
from datetime import date

from django.templatetags.static import static
from django.urls import reverse
from django.utils import timezone
from django.utils.text import Truncator
from django.utils.translation import npgettext, override, pgettext, pgettext_lazy

from catalog.parent_guide_content import GUIDE_PAGES

# Order is the order on the hub.
RUBRICS = (
    {
        'key': 'outings',
        'icon': 'explore',
        'title': pgettext_lazy('Parent guide rubric', 'Куда пойти'),
        'text': pgettext_lazy(
            'Parent guide rubric',
            'Идеи для семейного дня: прогулки, игры и новые впечатления.',
        ),
    },
    {
        'key': 'sport',
        'icon': 'sports_soccer',
        'title': pgettext_lazy('Parent guide rubric', 'Спорт и секции'),
        'text': pgettext_lazy(
            'Parent guide rubric',
            'Как выбрать вид спорта и первую тренировку для ребёнка.',
        ),
    },
    {
        'key': 'age',
        'icon': 'child_care',
        'title': pgettext_lazy('Parent guide rubric', 'По возрасту'),
        'text': pgettext_lazy('Parent guide rubric', 'Советы под возраст ребёнка.'),
    },
    {
        'key': 'museums-parks',
        'icon': 'park',
        'title': pgettext_lazy('Parent guide rubric', 'Музеи и парки'),
        'text': pgettext_lazy(
            'Parent guide rubric',
            'Прогулки на свежем воздухе и музеи, интересные детям.',
        ),
    },
)
GUIDE_RUBRICS = {
    'baku-with-kids': 'outings',
    'play-centers': 'outings',
    'sport': 'sport',
    'museums': 'museums-parks',
    'parks': 'museums-parks',
}
DEFAULT_RUBRIC = 'outings'
RELATED_LIMIT = 4

# AZ slugs are immutable after publication. Display text and URLs always come from the localized row.
TOPIC_COLLECTIONS = {
    'sport': ('usaqlar-ucun-uzguculuk', 'batut-lazertaq-kartinq'),
    'parks': ('pulsuz-parklar', 'heyvanlar-ve-quslar'),
    'museums': ('pulsuz-muzeyler', 'iceriseher'),
    'play-centers': ('usaqlar-ucun-ticaret-merkezleri', 'yagisli-gunde-usaqla'),
    'baku-with-kids': ('ilk-tamasa', 'yeni-il'),
}
COLLECTION_TOPICS = {key: topic for topic, keys in TOPIC_COLLECTIONS.items() for key in keys}


def hub_copy(language):
    with override(_language(language)):
        section = pgettext('Parent guide hub', 'Подборки')
        return {
            'eyebrow': section,
            'crumb': section,
            'title': section,
            'all': pgettext('Parent guide hub', 'Все темы'),
            'open': pgettext('Parent guide hub', 'Открыть подборку'),
            'more': pgettext('Parent guide hub', 'Ещё идеи'),
            'list': pgettext('Parent guide hub', 'Списком'),
            'grid': pgettext('Parent guide hub', 'Карточками'),
            'view': pgettext('Parent guide hub', 'Вид подборок'),
            'seo_title': pgettext('Parent guide hub', 'Подборки для родителей — куда сходить с детьми в Баку'),
            'meta_description': pgettext(
                'Parent guide hub',
                'Гиды KidsMap для родителей в Баку: куда сходить с ребёнком, парки, музеи, игровые '
                'центры и спортивные секции. Практичные советы и места.',
            ),
            'lead': pgettext(
                'Parent guide hub',
                'Короткие практичные гиды: куда пойти с ребёнком, как выбрать секцию, где погулять и '
                'что посмотреть. Каждый гид ведёт к местам в каталоге.',
            ),
            'rubrics_label': pgettext('Parent guide hub', 'Темы'),
            'updated': pgettext('Parent guide hub', 'Обновлено'),
            'read': pgettext('Parent guide hub', 'Читать'),
            'related_title': pgettext('Parent guide hub', 'Читайте также'),
            'all_guides': pgettext('Parent guide hub', 'Все подборки'),
            'catalog_title': pgettext('Parent guide hub', 'Все места в каталоге'),
            'catalog_text': pgettext(
                'Parent guide hub',
                'Кружки, секции, парки и центры — с фильтрами по району и возрасту.',
            ),
        }


def _language(language):
    code = str(language or 'az').split('-', 1)[0]
    return code if code in {'az', 'ru', 'en'} else 'az'


def guides_word(count, language):
    with override(_language(language)):
        label = npgettext('Parent guide count', '%(count)s подборка', '%(count)s подборок', count)
    return label % {'count': count}


def guide_card(slug, language):
    definition = GUIDE_PAGES[slug]
    copy = definition['translations'].get(language)
    if copy is None:
        return None
    with override(language):
        url = reverse('parent_guide', kwargs={'slug': slug})
    image = definition.get('hero_image_small') or definition['hero_image']
    return {
        'slug': slug,
        'url': url,
        'title': copy['title'],
        'eyebrow': copy.get('eyebrow', ''),
        'lead': Truncator(copy.get('lead', '')).chars(150, truncate='…'),
        'image': static(image), 'large_image': static(definition['hero_image']),
        'art': 'family' if slug == 'baku-with-kids' else slug,
        'image_alt': copy.get('hero_alt', ''),
        'updated': date.fromisoformat(definition['updated']),
        'rubric': GUIDE_RUBRICS.get(slug, DEFAULT_RUBRIC),
    }


def collection_card(obj, language, *, preview=False):
    slug = 'play-centers' if obj.is_play_guide else getattr(obj, f'slug_{language}')
    title = getattr(obj, f'title_{language}')
    if preview and not title:
        title = {'az': 'Adsız seçmə', 'ru': 'Подборка без названия', 'en': 'Untitled collection'}[language]
    intro = getattr(obj, f'intro_{language}')
    folder = getattr(obj.folder, f'title_{language}')
    with override(language):
        url = (reverse('collection_preview', kwargs={'pk': obj.pk}) if preview
               else reverse('parent_guide', kwargs={'slug': slug}))
    cover = obj.cover.url if obj.cover else None
    return {
        'slug': slug, 'url': url, 'title': title, 'intro': intro, 'eyebrow': folder,
        'lead': Truncator(intro).chars(150, truncate='…'),
        'rubric': obj.folder.key, 'folder_title': folder, 'topic': COLLECTION_TOPICS.get(obj.slug_az),
        'featured': obj.featured, 'updated': timezone.localdate(obj.updated_at),
        'art': obj.art, 'image': cover or static(f'img/guides/{obj.art}-hero-small.webp'),
        'large_image': cover or static(f'img/guides/{obj.art}-hero.webp'),
    }


def home_collections(language):
    """One query for the editor's first pick and the published guides linked from core topics."""
    from django.db.models import Q

    from catalog.models import GuideCollection

    language = _language(language)
    guides = GuideCollection.objects.filter(
        Q(featured=True) | Q(slug_az__in=COLLECTION_TOPICS), is_published=True,
    ).select_related('folder').order_by('-featured', '-updated_at', 'pk')
    featured = None
    cards = []
    for obj in guides:
        if obj.featured and featured is None:
            featured = collection_card(obj, language)
        elif obj.slug_az in COLLECTION_TOPICS:
            cards.append(collection_card(obj, language))
    return featured, cards


def featured_collection(language, *, events_only=False):
    """Select the published card before rendering the home or afisha template."""
    from catalog.models import GuideCollection

    guides = GuideCollection.objects.filter(is_published=True, featured=True).select_related('folder')
    if events_only:
        from django.db.models import Q

        from catalog.services.event_queries import query_public_events

        sessions = query_public_events().order_by().values('pk')
        guides = guides.filter(Q(blocks__event_id__in=sessions) | Q(blocks__events__in=sessions))
    guide = guides.order_by('-updated_at', 'pk').first()
    return collection_card(guide, _language(language)) if guide else None


def all_cards(language):
    from catalog.models import GuideCollection
    language = _language(language)
    saved = GuideCollection.objects.filter(is_published=True).select_related('folder').order_by(
        '-featured', '-updated_at', 'pk')
    cards = [collection_card(item, language) for item in saved]
    cards.extend(guide_card(slug, language) for slug in GUIDE_PAGES if slug != 'play-centers')
    return [card for card in cards if card]


def rubrics(language, cards=None):
    """Use the editor's order and names, retaining built-ins if a folder is absent."""
    from catalog.models import GuideFolder
    language = _language(language)
    cards = cards if cards is not None else all_cards(language)
    folders = {item.key: {'key': item.key, 'title': getattr(item, f'title_{language}'), 'icon': item.icon}
               for item in GuideFolder.objects.order_by('order', 'pk')}
    groups = []
    with override(language):
        for item in RUBRICS:
            folders.setdefault(item['key'], {**item, 'title': str(item['title'])})
    by_key = {}
    for card in cards:
        group = folders[card['rubric']]
        card.update(folder_title=group['title'], icon=group['icon'])
        by_key.setdefault(group['key'], []).append(card)
    for key, folder in folders.items():
        if key in by_key:
            groups.append({**folder, 'guides': by_key[key], 'count': guides_word(len(by_key[key]), language)})
    return groups


def related_guides(slug, language, limit=RELATED_LIMIT, *, rubric=None):
    """Keep the editor's primary recommendation, then topic matches, rubric and recency."""
    language = _language(language)
    cards = all_cards(language)
    topic = next((card.get('topic') for card in cards if card['slug'] == slug), None) or slug
    cards = [card for card in cards if card['slug'] != slug]
    rubric = rubric or GUIDE_RUBRICS.get(slug, DEFAULT_RUBRIC)
    preferred = GUIDE_PAGES.get(slug, {}).get('related_slug')
    cards.sort(key=lambda card: (
        card['slug'] != preferred, card.get('topic') != topic, card['rubric'] != rubric,
        -card['updated'].toordinal(), card['slug'],
    ))
    return cards[:limit]


def afisha_card(slug, language):
    """A matching afisha collection for a guide (or for the hub). None when events are off."""
    from catalog.services.features import is_events_section_enabled
    if not is_events_section_enabled():
        return None
    from catalog.services import event_collections as ec
    language = _language(language)
    categories = ec.category_rows()
    collection = ec.Collection(time='weekend')
    if slug == 'sport' and 'SPRT' in categories:
        collection = ec.Collection(category='SPRT')
    with override(language):
        text = pgettext(
            'Parent guide hub',
            'Спектакли, мастер-классы и праздники — что идёт в Баку в ближайшие дни.',
        )
        eyebrow = pgettext('Parent guide hub', 'Афиша')
    return {'url': collection.path(language, categories), 'title': ec.heading(collection, language, categories),
            'text': text, 'eyebrow': eyebrow}


def last_updated(cards):
    return max((card['updated'] for card in cards), default=None)
