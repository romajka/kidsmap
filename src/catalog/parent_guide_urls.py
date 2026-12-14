from django.http import Http404, HttpResponsePermanentRedirect
from django.urls import path, register_converter, reverse
from django.views.decorators.http import require_safe

from .controllers.parent_guides import parent_guide, parent_guide_index
from .services.guide_urls import BUILTIN_SLUGS, GuideSlugConverter, guide_route


@require_safe
def legacy_guide(request, slug=None):
    if slug is None:
        return HttpResponsePermanentRedirect(reverse('parent_guide_index'))
    if slug not in BUILTIN_SLUGS:
        raise Http404
    return HttpResponsePermanentRedirect(reverse('parent_guide', kwargs={'slug': slug}))


register_converter(GuideSlugConverter, 'guide_slug')
urlpatterns = [
    path(guide_route(''), parent_guide_index, name='parent_guide_index'),
    path(guide_route('<guide_slug:slug>/'), parent_guide, name='parent_guide'),
    path('parents/', legacy_guide, name='legacy_parent_guide'),
    path('parents/<slug:slug>/', legacy_guide, name='legacy_parent_guide'),
]
