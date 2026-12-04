"""Image metadata for supported public pages."""

from django import template

from catalog.services.public_urls import build_public_absolute_uri
from catalog.services.seo import _serialize_json_ld
from catalog.services.share_images import (
    SITE_COVER,
    build_editorial_share_image,
    build_webp_share_image,
    share_language,
    site_cover_alt,
)

register = template.Library()

PUBLIC_IMAGE_ROUTES = frozenset({
    'seo_landing', 'home', 'place_list', 'place_new', 'place_detail', 'parent_guide',
    'organization_list', 'organization_detail', 'organization_detail_slug', 'activity_detail',
    'specialist_list', 'specialist_detail', 'events_landing', 'event_collection', 'event_detail',
})


def _page_image(context, route, language):
    guide = context.get('guide_image')
    if guide:
        return guide['url'], guide['caption']
    if 'seo_image_url' in context:
        presentation = context.get('presentation') or {}
        return context['seo_image_url'], context.get('seo_image_alt') or presentation.get('name') or context.get('seo_title', '')
    if route == 'seo_landing':
        for card in context.get('seo_featured_places') or []:
            if card.get('image_url'):
                return card['image_url'], card.get('name', '')
    if route == 'organization_list':
        for card in context.get('cards') or []:
            for photo in card.get('photos') or []:
                if photo.get('url'):
                    return photo['url'], photo.get('name', '')
    if route == 'specialist_list':
        for specialist in context.get('specialists') or []:
            if getattr(specialist, 'has_valid_photo', False) and specialist.photo:
                return specialist.photo.url, specialist.name
    if route in {'place_list', 'place_new'}:
        for place in context.get('places') or []:
            card = getattr(place, '_card_presentation', {})
            if card.get('visible') and card.get('image_url'):
                return card['image_url'], card.get('name', '')
    if route in {'events_landing', 'event_collection', 'place_list', 'place_new'}:
        for event in context.get('events') or []:
            if event.photo:
                return event.photo.url, event.name_i18n(language)
    return '', ''


@register.simple_tag(takes_context=True)
def public_image_preview(context):
    request = context.get('request')
    route = getattr(getattr(request, 'resolver_match', None), 'url_name', '')
    if route not in PUBLIC_IMAGE_ROUTES:
        return {}
    language = share_language(request)
    if route == 'home':
        alt = site_cover_alt(language)
        image = build_webp_share_image(request, SITE_COVER, alt)
    else:
        url, alt = _page_image(context, route, language)
        if not url:
            return {}
        image = {
            'url': build_public_absolute_uri(request, url),
            'alt': str(alt or context.get('seo_title') or 'KidsMap'),
        }
    url, alt = image['url'], image['alt']
    canonical = context.get('canonical_url') or build_public_absolute_uri(request, request.path)
    webpage = {
        '@context': 'https://schema.org', '@type': 'WebPage',
        '@id': canonical, 'url': canonical,
        'name': str(context.get('seo_title') or alt), 'inLanguage': language,
        'primaryImageOfPage': {'@type': 'ImageObject', 'url': url, 'caption': alt},
    }
    return {**image, 'schema_json': _serialize_json_ld(webpage)}


@register.simple_tag(takes_context=True)
def public_share_image(context, page_image):
    """Section covers describe the link independently of its result cards."""
    if context.get('suppress_share_image'):
        return {}
    request = context.get('request')
    match = getattr(request, 'resolver_match', None)
    image = (
        context.get('social_share_image')
        or build_editorial_share_image(request, match, context.get('guide_image'))
        or page_image
    )
    if not image:
        return {}
    og_images = [image]
    if jpeg_url := image.get('jpeg_url'):
        og_images.append({**image, 'url': jpeg_url, 'type': 'image/jpeg'})
        if getattr(match, 'url_name', '') == 'organization_list' and share_language(request) == 'ru':
            og_images.reverse()
    return {**image, 'og_images': og_images}
