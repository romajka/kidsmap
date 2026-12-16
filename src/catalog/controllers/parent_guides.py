"""Useful editorial guides, independent of the number of catalog listings."""

import json
from math import cos, hypot, radians
from datetime import date
from urllib.parse import urlencode, urlsplit

from django.http import Http404
from django.db.models import Q, Subquery
from django.shortcuts import redirect, render
from django.templatetags.static import static
from django.urls import reverse
from django.utils.translation import get_language, pgettext
from django.utils.html import strip_tags
from django.utils.text import Truncator
from django.views.decorators.http import require_safe

from catalog.guide_icons import GUIDE_FOLDER_ICONS
from catalog.models import Category, Place, Subcategory
from catalog.parent_guide_content import GUIDE_PAGES
from catalog.parent_guide_family import family_situations
from catalog.services.catalog_search import matching_groups, place_audience_q
from catalog.services.content_quality import public_place_queryset
from catalog.services.filtering import PlaceListFilters
from catalog.services.locations import get_location_translation
from catalog.services.public_presentation import prepare_cards, public_url, translated
from catalog.services.play_center_guide import available as play_guide_available, play_guide_definition, play_venues
from catalog.services.public_urls import build_public_absolute_uri
from catalog.services.seo import build_branded_seo_title
from catalog.services.place_duplicates import normalize_place_name


def _json_ld(value):
    # Editorial text is data even when it includes an HTML-looking string.
    return json.dumps(value, ensure_ascii=False).translate(
        str.maketrans({'<': r'\u003c', '>': r'\u003e', '&': r'\u0026'})
    )


def _guide_venue_ids(candidates):
    """Collapse strong duplicate matches for this guide, retaining real branches.

    Names alone (or a chain's shared website) do not identify a venue. Require
    the same name/site/category and a location within 150 m; without coordinates
    require an identical nonempty address. Nothing is merged in the catalog.
    """
    ids = {}
    groups = {}
    for place in candidates:
        name = normalize_place_name(place)
        site = urlsplit(place._card_presentation['contacts']['website_url'])
        key = (name, site.netloc.casefold().removeprefix('www.'), site.path.rstrip('/'), place.category_id)
        peers = groups.setdefault(key, []) if name and site.netloc else []
        duplicate = None
        for peer in peers:
            if all(value is not None for value in (place.lat, place.lng, peer.lat, peer.lng)):
                north = (float(place.lat) - float(peer.lat)) * 111_320
                east = (float(place.lng) - float(peer.lng)) * 111_320 * cos(radians(float(place.lat)))
                same_location = hypot(north, east) <= 150
            else:
                address = ' '.join((place.address or '').casefold().split())
                same_location = bool(address) and address == ' '.join((peer.address or '').casefold().split())
            if same_location:
                duplicate = peer
                break
        ids[place.pk] = duplicate.pk if duplicate is not None else place.pk
        if duplicate is None:
            peers.append(place)
    return ids


def _group_match(filters):
    groups = matching_groups(filters).order_by().values('activity__place_id')
    return Q(pk__in=Subquery(groups))


def _family_topic_ids(public_places, topic_filters):
    """Check visibility and direct admission once per venue, not once per topic."""
    active = {key: filters for key, filters in topic_filters.items() if filters}
    if not active:
        return {}
    flags = {f'_group_{index}': _group_match(filters) for index, filters in enumerate(active.values())}
    rows = public_places.annotate(
        _direct=place_audience_q(PlaceListFilters()), **flags,
    ).order_by('-updated_at', '-pk').values_list('pk', 'category_id', 'subcategory_id', '_direct', *flags)
    ids = {key: [] for key in active}
    for pk, category, subcategory, direct, *matches in rows:
        for (key, filters), group_match in zip(active.items(), matches, strict=True):
            venue_match = direct and category == filters.category and (
                not filters.subcategory or subcategory == int(filters.subcategory)
            )
            if group_match or venue_match:
                ids[key].append(pk)
    return ids


def _topic_examples(choices, public_places, language):
    """Resolve reviewed venues against current public Baku inventory in one query."""
    ids = [place_id for place_id, _ in choices.values()]
    matches = PlaceListFilters(district='baku').apply(
        public_places.filter(pk__in=ids, category__is_active=True)
    )
    places = {place.pk: place for place in matches}
    examples = {}
    for topic_key, (place_id, reviewed_category) in choices.items():
        place = places.get(place_id)
        if place is not None and place.category_id == reviewed_category:
            name, name_language = translated(place, 'name', language)
            examples[topic_key] = {
                'name': name, 'name_language': name_language, 'url': public_url(place, language),
            }
    return examples


def _park_directory(candidates, language, guide):
    """All distinct public parks, with prices from the shared card presenter."""
    groups = {}
    for place in candidates:
        card = place._card_presentation
        botanical = place.subcategory and place.subcategory.code == 'botanical-gardens'
        key = 'botanical-gardens' if botanical else (place.district or 'baku')
        if key not in groups:
            params = {'category': 'parks-playgrounds', 'district': 'baku' if botanical else key}
            if botanical:
                params['subcategory'] = place.subcategory_id
            groups[key] = {
                'key': key,
                'label': guide['botanical_label'] if botanical else (
                    get_location_translation(key, language) or guide['citywide_label']),
                'url': reverse('place_list') + '?' + urlencode(params),
                'places': [],
            }
        groups[key]['places'].append({
            'id': place.pk, 'name': card['name'], 'name_language': card['name_language'],
            'url': card['url'], 'address': place.address_i18n(language),
            # Garden addresses remain useful even while their editorial district
            # descriptions and structured district fields are being reconciled.
            'description': '' if botanical else Truncator(strip_tags(card['description'])).chars(220),
            'description_language': card['description_language'], 'prices': card['prices'],
        })
    result = sorted(groups.values(), key=lambda group: (group['key'] == 'botanical-gardens', group['label']))
    for group in result:
        group['places'].sort(key=lambda place: place['name'].casefold())
    return result


DEFAULT_PARENT_GUIDE_SLUG = 'baku-with-kids'


@require_safe
def parent_guide_index(request):
    """Localized collections, grouped by theme."""
    from catalog import parent_guide_hub as hub

    language = (get_language() or 'az').split('-', 1)[0]
    copy = hub.hub_copy(language)
    cards = hub.all_cards(language)
    if not cards:
        raise Http404
    rubric_list = hub.rubrics(language, cards)
    spotlight = next((card for card in cards if card.get('featured')), cards[0])
    cards = [spotlight, *(c for c in cards if c is not spotlight)]
    canonical = build_public_absolute_uri(request, reverse('parent_guide_index'))
    home_url = build_public_absolute_uri(request, reverse('home'))
    item_list = {
        '@type': 'ItemList',
        'numberOfItems': len(cards),
        'itemListElement': [
            {'@type': 'ListItem', 'position': index, 'url': build_public_absolute_uri(request, card['url']),
             'name': card['title']}
            for index, card in enumerate(cards, start=1)
        ],
    }
    collection = {
        '@context': 'https://schema.org', '@type': 'CollectionPage',
        '@id': canonical, 'url': canonical, 'name': copy['title'],
        'description': copy['meta_description'], 'inLanguage': language,
        'isPartOf': {'@type': 'WebSite', 'name': 'KidsMap', 'url': home_url},
        'mainEntity': item_list,
    }
    breadcrumbs = {
        '@context': 'https://schema.org', '@type': 'BreadcrumbList',
        'itemListElement': [
            {'@type': 'ListItem', 'position': 1, 'name': 'KidsMap', 'item': home_url},
            {'@type': 'ListItem', 'position': 2, 'name': copy['crumb'], 'item': canonical},
        ],
    }
    return render(request, 'pages/parent_guide_index.html', {
        'hub': copy, 'hub_rubrics': rubric_list, 'hub_guides': cards,
        # An editor can choose a Material Symbol outside the built-in folder set.
        'use_guide_icons': all(rubric['icon'] in GUIDE_FOLDER_ICONS for rubric in rubric_list),
        'spotlight': spotlight, 'hub_count_label': hub.guides_word(len(cards), language),
        'hub_rubric_count': len(rubric_list),
        'hub_updated': hub.last_updated(cards),
        'hub_afisha': hub.afisha_card(None, language),
        'hub_collection_json': _json_ld(collection), 'hub_breadcrumbs_json': _json_ld(breadcrumbs),
        'seo_title': build_branded_seo_title(copy['seo_title'], limit=None),
        'language': language,
    })


@require_safe
def parent_guide(request, slug):
    return render_guide(request, slug)


def render_guide(request, slug, *, preview=None):
    language = (get_language() or 'az').split('-', 1)[0]
    definition = GUIDE_PAGES.get(slug)
    if definition is None:
        from .collection_pages import collection_public
        return collection_public(request, slug)
    is_play_guide = slug == 'play-centers'
    if language not in definition['translations']:
        raise Http404
    if is_play_guide:
        definition = play_guide_definition(definition, language, preview=preview)
    guide = {
        'catalog_label': pgettext('Parent guide navigation', 'Открыть каталог'),
        'topic_link_label': pgettext('Parent guide navigation', 'Посмотреть места'),
        'suggest_label': pgettext('Parent guide navigation', 'Предложить место'),
        'empty_title': pgettext('Parent guide navigation', 'Здесь пока нет мест'),
        'empty_text': pgettext(
            'Parent guide navigation',
            'Знаете подходящее место? Предложите его, чтобы другие семьи тоже могли его найти.',
        ),
        'place_more': pgettext('Parent guide navigation', 'Подробнее о месте'),
        'availability_label': pgettext('Parent guide navigation', 'Мест в каталоге'),
        'toc_label': pgettext('Parent guide navigation', 'В этом гиде'),
        'toc_topics': pgettext('Parent guide navigation', 'Направления'),
        'toc_faq': pgettext('Parent guide navigation', 'Вопросы и ответы'),
        'updated_label': pgettext('Parent guide hub', 'Обновлено'),
        'editorial_label': pgettext('Parent guide navigation', 'Редакция KidsMap'),
        'toc_places': pgettext('Parent guide navigation', 'Места'),
        'mobile_topics_label': pgettext('Parent guide navigation', 'Выбрать'),
        'mobile_catalog_label': pgettext('Parent guide navigation', 'Каталог'),
        'mobile_faq_label': pgettext('Parent guide navigation', 'Вопросы'),
        **definition['translations'][language],
        'hero_image': definition['hero_image'],
        'hero_image_small': definition.get('hero_image_small'),
        'hero_width': definition['hero_width'],
        'hero_height': definition['hero_height'],
        'updated': date.fromisoformat(definition['updated']),
    }
    guide.setdefault('hero_url', static(guide['hero_image']))
    if not guide.get('custom_cover') and guide['hero_image_small']:
        guide['hero_small_url'] = static(guide['hero_image_small'])
    place_scope = Place.objects.all()
    public_places = public_place_queryset(place_scope)
    if is_play_guide:
        public_places = play_venues(public_places)
    family_guide = slug == 'baku-with-kids'
    topics = []
    active_categories = set(Category.active.values_list('pk', flat=True))
    subcategories = {row.code: row for row in Subcategory.active.all()}
    catalog_subcategory = subcategories.get(definition.get('catalog_subcategory'))
    if definition.get('catalog_subcategory'):
        public_places = (public_places.filter(subcategory=catalog_subcategory)
            if catalog_subcategory and catalog_subcategory.category_id == definition.get('catalog_category')
            else public_places.none())
    examples = _topic_examples(definition.get('topic_example_ids', {}), public_places, language)
    topic_filters = {}
    for topic in guide['topics']:
        params = {'category': topic['category'], 'district': 'baku'}
        available = topic['category'] in active_categories
        subcategory = subcategories.get(topic.get('subcategory'))
        if subcategory and subcategory.category_id == topic['category']:
            params['subcategory'] = subcategory.pk
        elif topic.get('subcategory'):
            available = False
        topic_filters[topic['key']] = PlaceListFilters(
            category=topic['category'], district='baku', subcategory=str(params.get('subcategory', '')),
        ) if available else None
        topics.append({
            **topic, 'example': examples.get(topic['key']),
            'url': reverse('place_list') + '?' + urlencode(params),
        })

    if family_guide:
        public_places = PlaceListFilters(district='baku').apply(public_places)
    family_ids = _family_topic_ids(public_places, topic_filters) if family_guide else {}
    for topic in topics:
        key = topic['key']
        if family_guide:
            matching_ids = family_ids.get(key, [])
            topic.update(count=len(matching_ids), place_ids=matching_ids[:6], choice_ids=sorted(matching_ids))
        else:
            filters = topic_filters[key]
            matching = filters.apply(public_places) if filters else public_places.none()
            newest_ids = matching.order_by('-updated_at', '-pk').values_list('pk', flat=True)
            topic.update(count=matching.count(), place_ids=list(newest_ids[:6]), choice_ids=[])
        if not topic['count']:
            topic['url'] = None

    categories = [category for category in definition['categories'] if category in active_categories]
    if family_guide:
        matching_categories = Q(category_id__in=categories) & place_audience_q(PlaceListFilters())
        for category in categories:
            matching_categories |= _group_match(PlaceListFilters(category=category))
    else:
        matching_categories = Q(pk__in=[])
        for category in categories:
            # The outer query already enforces public visibility and the guide's subcategory.
            ids = PlaceListFilters(category=category, district='baku').apply(place_scope).order_by().values('pk')
            matching_categories |= Q(pk__in=Subquery(ids))
    if is_play_guide:
        # Resolve catalogue duplicates within the selection, never against
        # unrelated rows the editor did not pick.
        matching_categories &= Q(pk__in=definition['featured_ids'])
    candidates = prepare_cards(public_places.filter(matching_categories).order_by('-updated_at', '-pk'), language)
    candidates = [place for place in candidates if place._card_presentation['visible']]
    venue_ids = _guide_venue_ids(sorted(candidates, key=lambda place: place.pk)
        if slug == 'baku-with-kids' else candidates)
    by_id = {place.pk: place for place in candidates if venue_ids[place.pk] == place.pk}
    for topic in topics:
        topic['place_ids'] = list(dict.fromkeys(venue_ids[pk] for pk in topic['place_ids'] if pk in venue_ids))
        topic['choice_ids'] = list(dict.fromkeys(venue_ids[pk] for pk in topic['choice_ids'] if pk in venue_ids))

    # Give each direction a turn; duplicate database rows must not displace
    # another venue, and new museums must not displace all other directions.
    selected_ids = []
    for rank in range(6):
        for topic in topics:
            if rank < len(topic['place_ids']):
                pk = topic['place_ids'][rank]
                if pk not in selected_ids and len(selected_ids) < 6:
                    selected_ids.append(pk)

    places = []
    if len(selected_ids) < 6:
        selected_ids.extend(pk for pk in by_id if pk not in selected_ids)
        selected_ids = selected_ids[:6]
    comparison = {}
    if 'featured_ids' in definition:
        # Editorial choices remain subject to current public visibility and geography.
        selected_ids = list(dict.fromkeys(venue_ids[pk] for pk in definition['featured_ids']
            if pk in venue_ids and venue_ids[pk] in by_id))
        if is_play_guide:
            from catalog.services.play_center_comparison import comparison_context

            comparison = comparison_context([by_id[pk] for pk in selected_ids], language)
            # The editor can highlight individual venues with a title or note.
            highlights = [pk for pk in selected_ids if guide['venue_notes'].get(pk)
                          or guide['venue_labels'].get(pk)]
            selected_ids = highlights or selected_ids[:6]
        else:
            selected_ids = selected_ids[:6]
    if slug == 'baku-with-kids':
        preferred_ids = list(dict.fromkeys(venue_ids[pk] for pk in definition.get('preferred_ids', ())
            if pk in venue_ids and venue_ids[pk] in by_id))
        selected_ids = preferred_ids[:6]
        for rank in range(6):
            for topic in topics:
                if rank < len(topic['choice_ids']):
                    pk = topic['choice_ids'][rank]
                    if pk not in selected_ids and len(selected_ids) < 6:
                        selected_ids.append(pk)
        selected_ids.extend(pk for pk in sorted(by_id) if pk not in selected_ids)
        selected_ids = selected_ids[:6]
        situations = family_situations(guide, topics, by_id, preferred_ids)
    else:
        situations = []
    # Answers use the same public visibility and taxonomy as the venue cards.
    # A missing price is never evidence of free admission.
    faq_selections = []
    for item in guide['faq']:
        if item.get('free_only'):
            ids = [place.pk for place in by_id.values()
                if place._card_presentation['prices']['kind'] == 'free'][:3]
        else:
            sources = [topic['place_ids'] for topic in topics if topic['key'] in item.get('topic_keys', ())]
            ids = []
            for rank in range(6):
                for source in sources:
                    if rank < len(source) and source[rank] not in ids and len(ids) < 3:
                        ids.append(source[rank])
        faq_selections.append((item, ids))
    for pk in selected_ids:
        place = by_id.get(pk)
        if place is None:
            continue
        card = place._card_presentation
        if card['visible']:
            editorial_note = guide.get('venue_notes', {}).get(pk, '')
            label = guide.get('venue_labels', {}).get(pk)
            places.append({'id': place.pk, 'name': card['name'], 'url': card['url'],
                           'image_url': card['image_url'],
                           'age_label': card['age_label'], 'age_hint': card['age_hint'],
                           'prices': card['prices'],
                           'name_language': card['name_language'],
                           'description': editorial_note or ('' if definition.get('directory') and place.subcategory
                               and place.subcategory.code == 'botanical-gardens'
                               else Truncator(strip_tags(card['description'])).chars(145)),
                           'description_language': language if editorial_note else card['description_language'],
                           'topics': [label] if label else (
                               [topic['title'] for topic in topics if pk in topic['place_ids']] or [card['category_label']]),
                           'location': '' if definition.get('directory') and place.subcategory
                               and place.subcategory.code == 'botanical-gardens'
                               else get_location_translation(place.district, language),
                           'address': place.address_i18n(language)})
    faq_items = []
    for item, ids in faq_selections:
        related = []
        for pk in ids:
            place = by_id.get(pk)
            if place is not None and place._card_presentation['visible']:
                card = place._card_presentation
                related.append({'id': pk, 'name': card['name'], 'url': card['url'],
                    'name_language': card['name_language']})
        faq_items.append({**item, 'places': related})
    topic_by_key = {topic['key']: topic for topic in topics}
    faq_keys = {item.get('key') for item in faq_items}
    quick_choices = []
    link_play = family_guide and play_guide_available()
    for item in guide.get('quick_choices', ()):
        topic = topic_by_key.get(item.get('topic'))
        url = topic['url'] if topic else (
            '#guide-faq-' + item['faq'] if item.get('faq') in faq_keys else None)
        if link_play and item.get('topic') == 'play-centers' and topic_filters.get('play-centers'):
            quick_choices.append({'key': 'play-centers',
                                  'label': GUIDE_PAGES['play-centers']['translations'][language]['entry_link'],
                                  'url': reverse('parent_guide', kwargs={'slug': 'play-centers'})})
            if url:
                quick_choices.append({'key': 'play-catalog',
                                      'label': GUIDE_PAGES['play-centers']['translations'][language]['catalog_label'],
                                      'url': url})
        elif url:
            quick_choices.append({'key': item.get('topic') or item['faq'], 'label': item['label'], 'url': url})
    catalog_url = reverse('place_list') + '?district=baku'
    if slug == 'baku-with-kids':
        catalog_url = (reverse('place_list') + '?' + urlencode({'category': 'FUN', 'district': 'baku'})
            if 'FUN' in active_categories else next((topic['url'] for topic in topics if topic['url']), '#guide-topics'))
    if definition.get('catalog_category'):
        category = definition['catalog_category']
        params = {'category': category, 'district': 'baku'}
        available = category in active_categories
        if definition.get('catalog_subcategory'):
            if catalog_subcategory and catalog_subcategory.category_id == category:
                params['subcategory'] = catalog_subcategory.pk
            else:
                available = False
        catalog_url = reverse('place_list') + '?' + urlencode(params) if available else '#guide-places'
    directory = _park_directory(by_id.values(), language, guide) if definition.get('directory') else []
    canonical = build_public_absolute_uri(request, reverse('parent_guide', kwargs={'slug': slug}))
    home_url = build_public_absolute_uri(request, reverse('home'))
    # Use the same visible artwork for search and social previews, including
    # when static storage returns a hashed filename or an absolute CDN URL.
    image = {
        '@type': 'ImageObject',
        'url': build_public_absolute_uri(request, guide['hero_url']),
        'contentUrl': build_public_absolute_uri(request, guide['hero_url']),
        'caption': guide['hero_alt'],
    }
    if not guide.get('custom_cover'):
        image.update(width=guide['hero_width'], height=guide['hero_height'])
    webpage = {
        '@context': 'https://schema.org', '@type': 'WebPage',
        '@id': canonical, 'url': canonical,
        'name': guide['title'], 'inLanguage': language,
        'primaryImageOfPage': image,
    }
    related_slug = definition.get('related_slug') or ('baku-with-kids' if slug == 'sport' else 'sport')
    article = {
        '@context': 'https://schema.org', '@type': 'Article',
        'headline': guide['title'], 'description': guide['meta_description'],
        'inLanguage': language, 'mainEntityOfPage': canonical,
        'dateModified': definition['updated'],
        'author': {'@type': 'Organization', 'name': 'KidsMap', 'url': home_url},
        'publisher': {'@type': 'Organization', 'name': 'KidsMap', 'url': home_url},
        'image': image,
    }
    if definition.get('published'):
        article['datePublished'] = date.fromisoformat(definition['published']).isoformat()
    from catalog import parent_guide_hub as hub
    hub_copy = hub.hub_copy(language)
    guide['crumb'] = hub_copy['title']
    guide_afisha = hub.afisha_card(slug, language)
    breadcrumbs = {
        '@context': 'https://schema.org', '@type': 'BreadcrumbList',
        'itemListElement': [
            {'@type': 'ListItem', 'position': 1, 'name': 'KidsMap', 'item': home_url},
            {'@type': 'ListItem', 'position': 2, 'name': hub_copy['crumb'],
             'item': build_public_absolute_uri(request, reverse('parent_guide_index'))},
            {'@type': 'ListItem', 'position': 3, 'name': guide['title'], 'item': canonical},
        ],
    }
    return render(request, 'pages/parent_guide.html', {
        'guide': guide, 'guide_slug': slug, 'guide_topics': topics, 'guide_places': places,
        'guide_related_url': reverse('parent_guide', kwargs={'slug': related_slug}),
        'guide_catalog_url': catalog_url, 'guide_add_url': reverse('add_place'),
        'guide_quick_choices': quick_choices, 'guide_faq': faq_items, 'guide_situations': situations,
        'guide_directory': directory, 'guide_has_directory': definition.get('directory', False),
        'guide_directory_count': sum(len(group['places']) for group in directory),
        'guide_parks_title': GUIDE_PAGES['parks']['translations'][language]['title']
            if 'parks' in GUIDE_PAGES else '',
        'guide_museums_title': GUIDE_PAGES['museums']['translations'][language]['title']
            if 'museums' in GUIDE_PAGES else '',
        'guide_play_centers_title': GUIDE_PAGES['play-centers']['translations'][language]['title']
            if 'play-centers' in GUIDE_PAGES else '',
        'seo_title': build_branded_seo_title(guide.get('seo_title', guide['title']), limit=None),
        **comparison,
        'is_preview': preview is not None,
        'preview_label': {'az': 'Önizləmə', 'ru': 'Предпросмотр', 'en': 'Preview'}[language] if preview else '',
        'guide_image': {**image, 'custom_cover': True} if guide.get('custom_cover') else image,
        'guide_webpage_json': '' if preview else _json_ld(webpage),
        'guide_article_json': '' if preview else _json_ld(article),
        'guide_breadcrumbs_json': '' if preview else _json_ld(breadcrumbs),
        **({'robots_content': 'noindex, nofollow'} if preview else {}),
        'hub': hub_copy, 'guide_afisha': guide_afisha,
        # One row: three neighbours plus the afisha, or four neighbours without it.
        'guide_related': hub.related_guides(slug, language, limit=3 if guide_afisha else hub.RELATED_LIMIT),
    })
