"""Render editor-created collections using the same public links as the built-in guides."""
from django.http import Http404
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils.cache import patch_cache_control
from django.utils.text import Truncator
from django.views.decorators.http import require_safe

from catalog import parent_guide_hub as hub
from catalog.models import GuideCollection
from catalog.services.guide_urls import guide_language, guide_paths
from catalog.services.public_urls import build_public_absolute_uri
from catalog.services.seo import build_branded_seo_title
from catalog.services.staff_roles import is_volunteer

from .parent_guides import _json_ld


def collection_public(request, slug):
    language = guide_language()
    obj = get_object_or_404(
        GuideCollection.objects.select_related('folder'), is_published=True,
        **{f'slug_{language}': slug},
    )
    request._seo_localized_paths = guide_paths(obj)
    return _render(request, obj, language, preview=False)


@require_safe
def collection_preview(request, pk):
    user = request.user
    if not (user.is_active and user.is_staff and not is_volunteer(user)
            and user.has_perm('catalog.change_guidecollection')):
        raise Http404
    obj = get_object_or_404(GuideCollection.objects.select_related('folder'), pk=pk)
    if obj.is_play_guide:
        from .parent_guides import render_guide
        response = render_guide(request, 'play-centers', preview=obj)
    else:
        response = _render(request, obj, guide_language(), preview=True)
    response['X-Robots-Tag'] = 'noindex, nofollow, noarchive'
    patch_cache_control(response, private=True, no_store=True, max_age=0)
    return response


def _render(request, obj, language, *, preview):
    from catalog.services.collection_blocks import collection_detail_context

    guide = hub.collection_card(obj, language, preview=preview)
    guide['small_image'] = guide['image']
    guide['image'] = guide['large_image']
    guide['meta_description'] = getattr(obj, 'seo_description_' + language) or Truncator(guide['intro']).chars(158)
    copy = hub.hub_copy(language)
    canonical = build_public_absolute_uri(request, request.path)
    image = build_public_absolute_uri(request, guide['image'])
    home = build_public_absolute_uri(request, reverse('home'))
    article = {
        '@context': 'https://schema.org', '@type': 'Article',
        'headline': guide['title'], 'description': guide['meta_description'],
        'image': image, 'mainEntityOfPage': canonical, 'inLanguage': language,
        'dateModified': obj.updated_at.isoformat(),
        'author': {'@type': 'Organization', 'name': 'KidsMap', 'url': home},
        'publisher': {'@type': 'Organization', 'name': 'KidsMap', 'url': home},
    }
    if obj.published_at:
        article['datePublished'] = obj.published_at.isoformat()
    crumbs = {
        '@context': 'https://schema.org', '@type': 'BreadcrumbList',
        'itemListElement': [
            {'@type': 'ListItem', 'position': 1, 'name': 'KidsMap', 'item': home},
            {'@type': 'ListItem', 'position': 2, 'name': copy['title'],
             'item': build_public_absolute_uri(request, reverse('parent_guide_index'))},
            {'@type': 'ListItem', 'position': 3, 'name': guide['title'], 'item': canonical},
        ],
    }
    details = collection_detail_context(obj, language)
    # Leave three distinct recommendations below the contextual play-centre link.
    related = hub.related_guides(guide['slug'], language, limit=4, rubric=guide['rubric'])
    if details['has_play_center']:
        related = [item for item in related if item['slug'] != 'play-centers']
    context = {
        'guide': guide, 'language': language, 'is_preview': preview, 'hub': copy,
        'guide_slug': guide['slug'], 'og_image': image,
        'guide_image': {'url': image, 'caption': guide['title']},
        'seo_title': build_branded_seo_title(getattr(obj, 'seo_title_' + language) or guide['title'], limit=None),
        'meta_description': guide['meta_description'],
        'collection_json': '' if preview else _json_ld(article),
        'breadcrumbs_json': '' if preview else _json_ld(crumbs),
        'related_guides': related[:3],
        **details,
    }
    if preview:
        context['robots_content'] = 'noindex, nofollow'
    return render(request, 'pages/collection_detail.html', context)
