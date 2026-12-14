"""Featured links use the same publication and session rules as the article."""
from django import template
from django.db.models import Q

from catalog.models import GuideCollection
from catalog.parent_guide_hub import collection_card
from catalog.services.event_queries import query_public_events
from catalog.services.guide_urls import guide_language

register = template.Library()


@register.simple_tag
def featured_collection(*, events_only=False):
    guides = GuideCollection.objects.filter(is_published=True, featured=True).select_related('folder')
    if events_only:
        sessions = query_public_events().order_by().values('pk')
        guides = guides.filter(Q(blocks__event_id__in=sessions) | Q(blocks__events__in=sessions))
    guide = guides.order_by('-updated_at', 'pk').first()
    return collection_card(guide, guide_language()) if guide else None
