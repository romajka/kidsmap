"""The reserved guide route has one editor record across all three languages."""
from django.db.models import Q
from django.http import Http404
from django.templatetags.static import static
from django.utils import timezone
from django.utils.text import Truncator

from catalog.models import GuideCollection
from catalog.parent_guide_family import FAMILY_COPY
from catalog.services.guide_urls import BUILTIN_SLUGS
from catalog.services.public_cache import cached

KEY = 'play-centers'
SLUG = BUILTIN_SLUGS[KEY]['az']


def play_venues(queryset):
    return queryset.filter(
        Q(district__iexact='baku') | Q(district__startswith='baku_'),
        is_temporary=False, category_id='FUN', category__is_active=True, category__deleted_at=None,
        subcategory__category_id='FUN', subcategory__code='kids-play-centers',
        subcategory__is_active=True, subcategory__deleted_at=None,
    )


def available():
    return cached('play-guide-visible', [], lambda: GuideCollection.objects.filter(
        slug_az=SLUG, is_published=True).exists())


def _apply_section(copy, key, title, text):
    if key in ('places', 'planning', 'topics'):
        copy[key + '_title'], copy[key + '_intro'] = title, text
    elif key == 'source':
        copy['source_title'], copy['source_text'] = title, text
    elif key == 'centres':
        copy['topics'][0].update(title=title, text=text)
    elif key in ('checklist', 'planning-0', 'planning-1'):
        intro, *items = [s.strip() for s in text.splitlines() if s.strip()] or ['']
        if key == 'checklist':
            copy.update(checklist_title=title, checklist_intro=intro, checklist=items)
        else:
            copy['planning'][int(key[-1])].update(title=title, text=intro, bullets=items)


def play_guide_definition(definition, language, *, preview=None):
    """Never patch the process-wide built-in translation with an editor's data."""
    obj = preview or GuideCollection.objects.filter(slug_az=SLUG, is_published=True).first()
    if not obj or not obj.is_play_guide:
        raise Http404
    copy = definition['translations'][language].copy()
    for key in ('topics', 'planning'):
        copy[key] = [item.copy() for item in copy[key]]
    intro = getattr(obj, 'intro_' + language)
    title = getattr(obj, 'title_' + language)
    family = FAMILY_COPY[language]
    copy.update({key: family[key] for key in ('age_label', 'age_unit', 'age_unknown', 'price_label')})
    copy.update(title=title, lead=intro, seo_title=getattr(obj, 'seo_title_' + language) or title,
                meta_description=getattr(obj, 'seo_description_' + language) or Truncator(intro).chars(158))
    questions, notes, labels = [], {}, {}
    for block in obj.blocks.all():
        label, text = getattr(block, 'title_' + language), getattr(block, 'text_' + language)
        if block.fixed_section:
            _apply_section(copy, block.section_key, label, text)
        elif block.place_id:
            notes[block.place_id] = text
            labels[block.place_id] = label
        elif not block.event_id and (label or text):
            key = block.section_key.removeprefix('faq-') if block.section_key else f'item-{block.pk}'
            questions.append({'key': key, 'question': label, 'answer': text})
    copy.update(faq=questions, venue_labels=labels, venue_notes=notes)
    # Installations migrated before the catalogue is loaded retain the original
    # editorial defaults until the editor explicitly chooses venues.
    ids = list(notes) if notes or preview else definition['featured_ids']
    cover = {}
    if obj.cover:
        cover = {'hero_url': obj.cover.url, 'hero_alt': title, 'custom_cover': True}
    elif obj.art != KEY:
        cover = {'hero_url': static(f'img/guides/{obj.art}-hero.webp'),
                 'hero_small_url': static(f'img/guides/{obj.art}-hero-small.webp'),
                 'hero_alt': title, 'custom_cover': True}
    copy.update(cover)
    # A venue removed by an editor should not linger in the catalogue callout.
    examples = {'centres': (ids[0], 'FUN')} if notes else definition.get('topic_example_ids', {})
    return {**definition, 'translations': {language: copy}, 'featured_ids': ids, 'topic_example_ids': examples,
            'updated': timezone.localdate(obj.updated_at).isoformat()}
