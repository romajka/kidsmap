"""The /parents/ hub: every parent guide, grouped by rubric, plus guide-to-guide links.

Structure for search engines and people alike:
Home → /parents/ (this hub) → /parents/<slug>/ (a guide) → /catalog/… and the afisha.
Rubrics without guides are not shown; a new guide only needs a GUIDE_RUBRICS entry.
"""
from datetime import date

from django.templatetags.static import static
from django.urls import reverse
from django.utils.text import Truncator
from django.utils.translation import override, pgettext, pgettext_lazy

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


def hub_copy(language):
    with override(_language(language)):
        section = pgettext('Parent guide hub', 'Родителям')
        return {
            'eyebrow': section,
            'crumb': section,
            'title': pgettext('Parent guide hub', 'Гиды для родителей в Баку'),
            'seo_title': pgettext('Parent guide hub', 'Гиды для родителей: куда пойти с ребёнком в Баку'),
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
            'related_title': pgettext('Parent guide hub', 'Ещё гиды по теме'),
            'all_guides': pgettext('Parent guide hub', 'Все гиды'),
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
    if language == 'ru':
        from catalog.services.event_afisha import ru_plural
        return f'{count} ' + ru_plural(count, 'гид', 'гида', 'гидов')
    if language == 'en':
        return f'{count} guide' + ('' if count == 1 else 's')
    return f'{count} bələdçi'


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
        'image': static(image),
        'image_alt': copy.get('hero_alt', ''),
        'updated': date.fromisoformat(definition['updated']),
        'rubric': GUIDE_RUBRICS.get(slug, DEFAULT_RUBRIC),
    }


def all_cards(language):
    language = _language(language)
    cards = [guide_card(slug, language) for slug in GUIDE_PAGES]
    return [card for card in cards if card]


def rubrics(language, cards=None):
    """Rubrics that have at least one guide, each with its cards in hub order."""
    language = _language(language)
    cards = cards if cards is not None else all_cards(language)
    out = []
    with override(language):
        for rubric in RUBRICS:
            members = [card for card in cards if card['rubric'] == rubric['key']]
            if members:
                out.append({'key': rubric['key'], 'icon': rubric['icon'], 'title': str(rubric['title']),
                            'text': str(rubric['text']), 'guides': members})
    return out


def related_guides(slug, language, limit=RELATED_LIMIT):
    """The guide's own related_slug first, then the same rubric, then the freshest others."""
    language = _language(language)
    cards = [card for card in all_cards(language) if card['slug'] != slug]
    rubric = GUIDE_RUBRICS.get(slug, DEFAULT_RUBRIC)
    preferred = GUIDE_PAGES.get(slug, {}).get('related_slug')
    cards.sort(key=lambda card: (card['slug'] != preferred, card['rubric'] != rubric,
                                 -card['updated'].toordinal(), card['slug']))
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
