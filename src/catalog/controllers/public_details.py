"""Public approved Organization and concrete Place Activity pages."""
from django.conf import settings
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_safe
from catalog.models import Organization, Activity, PlaceReview, ActivityReview
from catalog.services.content_quality import published_place_queryset, public_review_queryset
from catalog.services.public_presentation import present, prepare_cards, translated
from catalog.services.tracking import track_subject_view
from catalog.services.seo import build_public_entity_seo_payload
from catalog.services.responsive_images import responsive_image
from catalog.services.organization_state import social_links


def _language(request):
    return getattr(request, 'LANGUAGE_CODE', 'az')


@require_safe
def organization_detail(request, public_id=None, slug=None):
    from catalog.services.features import require_organizations_section_enabled
    from catalog.services.organization_state import is_public, public_path
    require_organizations_section_enabled()
    if slug is not None:
        entity = get_object_or_404(Organization, slug=slug)
    else:
        entity = get_object_or_404(Organization, public_id=public_id)
        if entity.slug and is_public(entity):
            # The UUID address stays valid forever; the readable one is canonical.
            target = public_path(entity)
            if request.META.get('QUERY_STRING'):
                target += '?' + request.META['QUERY_STRING']
            return redirect(target, permanent=True)
    lang = _language(request)
    if not is_public(entity):
        raise Http404
    request._seo_entity = entity
    context = organization_detail_context(entity, lang)
    if not context['presentation']['visible']:
        raise Http404
    track_subject_view(request=request, subject=entity)
    context.update(build_public_entity_seo_payload(
        entity, request, lang, image_url=context['hero_image_url'],
    ))
    return render(request, 'catalog/public_entity_detail.html', context)


def organization_detail_context(entity, lang, *, preview_media=None):
    data = present(entity, lang)
    places = published_place_queryset(entity.places.all()) if entity.pk else None
    if places is None:
        branch_objects = []
    elif preview_media is not None:
        from catalog.services.organization_state import current_branch_q
        branch_objects = prepare_cards(places.filter(current_branch_q()), lang)
    else:
        branch_objects = [place for place in prepare_cards(places, lang)
                          if place._card_organization_id == entity.pk]
    branches = []
    districts_map = {}
    activities_map = {}
    for place in branch_objects:
        branch = place._card_presentation
        branch_activities = place._card_activities
        
        district_key = place.district or ''
        district_label = place.district_i18n(lang) if district_key else ''
        if district_key:
            if district_key not in districts_map:
                districts_map[district_key] = {'key': district_key, 'label': district_label, 'count': 0}
            districts_map[district_key]['count'] += 1

        act_names = []
        for a in branch_activities:
            name = a.get('name')
            if name:
                act_names.append(name)
                activities_map[name] = activities_map.get(name, 0) + 1

        branch.update(
            age=place.age_display,
            address=translated(place, 'address', lang)[0],
            district=district_key,
            district_label=district_label,
            activities=branch_activities,
            activities_list=act_names,
            pk=place.pk,
            lat=place.lat,
            lng=place.lng,
        )
        branches.append(branch)

    districts_filter = sorted(districts_map.values(), key=lambda d: d['label'])
    activities_filter = sorted([{'name': k, 'count': v} for k, v in activities_map.items()], key=lambda a: a['name'])
    programs = [present(p, lang) for p in entity.programs.filter(
        status='published', approved_at__isnull=False, archived_at__isnull=True,
    )] if entity.pk else []
    branch_presentations = {p.pk: p._card_presentation for p in branch_objects}
    activity_presentations = {a['id']: a for p in branch_objects for a in p._card_activities}
    feed = []
    for review in public_review_queryset(PlaceReview.objects.filter(place_id__in=branch_presentations)).order_by('-created_at')[:30]:
        target = branch_presentations[review.place_id]
        feed.append({'target_name':target['name'], 'target_url':target['url']+'#reviews', 'text':review.text, 'rating':review.rating})
    for review in public_review_queryset(ActivityReview.objects.filter(activity__place_id__in=[p.pk for p in branch_objects],
            activity__status='published', activity__archived_at__isnull=True)).order_by('-created_at')[:30]:
        target = activity_presentations.get(review.activity_id)
        if target and target['visible']:
            feed.append({'target_name':target['name'], 'target_url':target['url']+'#reviews', 'text':review.text, 'rating':review.rating})
    # Top directions summary for compact hero block
    top_directions = [a['name'] for a in activities_filter[:4] if a.get('name')]
    # Suitable photo: entity photo or first published branch photo
    media = preview_media if preview_media is not None else {
        name: responsive_image(getattr(entity, name))['src']
        for name in ('logo', 'cover_photo')
    }
    hero_image_url = media['cover_photo'] or data.get('image_url') or next(
        (branch['image_url'] for branch in branches if branch.get('image_url')), '',
    )

    from catalog.services.features import is_specialists_section_enabled, is_events_section_enabled
    from django.utils import timezone

    if preview_media is not None:
        from catalog.models import SiteSettings
        site = SiteSettings.objects.first() or SiteSettings()
        specialists_enabled = site.specialists_section_enabled
        events_enabled = site.events_section_enabled
    else:
        specialists_enabled = is_specialists_section_enabled()
        events_enabled = is_events_section_enabled()

    org_specialists = []
    if specialists_enabled and entity.pk:
        from catalog.models.specialist_domain import SpecialistEmployment
        active_employments = (
            entity.specialist_employments.filter(
                status=SpecialistEmployment.ACTIVE,
                person_confirmed_at__isnull=False,
                organization_confirmed_at__isnull=False,
                specialist__status='published',
                specialist__is_active=True,
            )
            .select_related('specialist', 'specialist__verified_person_user')
            .prefetch_related('specialist__specializations', 'specialist__practice_locations__place')
            .order_by('specialist__name')
        )
        today = timezone.localdate()
        for emp in active_employments:
            if emp.end_date and emp.end_date < today:
                continue
            spec = emp.specialist
            live_consent = bool(
                spec.verified_person_user_id and spec.person_verified_at
                and spec.verified_person_user.is_active
                and entity.owner_id and entity.owner.is_active
                and emp.person_user_id == spec.verified_person_user_id
                and emp.person_confirmed_by_id == spec.verified_person_user_id
                and emp.organization_owner_id == entity.owner_id
                and emp.organization_confirmed_by_id == entity.owner_id
                and emp.organization_ownership_version == entity.ownership_version
            )
            if not live_consent:
                continue
            specs_labels = [s.name_i18n(lang) for s in spec.specializations.all()[:2]]
            spec_branches = [loc.place.name_i18n(lang) for loc in spec.practice_locations.all()
                if loc.is_active and loc.place_id in branch_presentations]
            org_specialists.append({
                'specialist': spec,
                'name': spec.name,
                'role': emp.role,
                'url': spec.get_absolute_url(),
                'photo': responsive_image(spec.photo, portrait=True)['preview'] or None,
                'specializations': specs_labels,
                'branches': spec_branches,
                'temporal_state': 'future' if emp.start_date > today else 'current',
                'start_date': emp.start_date,
            })

    org_events = []
    if events_enabled and entity.pk:
        events_qs = (
            entity.organized_events.filter(
                status='published',
                deleted_at__isnull=True,
                occurrence_state__in=('scheduled', 'rescheduled'),
                end_datetime__gte=timezone.now(),
            )
            .order_by('start_datetime')[:6]
        )
        for ev in events_qs:
            venue = ev.public_venue(lang)
            venue_name = venue.get('label') or venue.get('address') or ''
            org_events.append({
                'event': ev,
                'name': ev.name_i18n(lang),
                'url': ev.get_absolute_url(),
                'start_datetime': ev.start_datetime,
                'end_datetime': ev.end_datetime,
                'price': ev.price_display,
                'age': ev.age_public_label,
                'venue_name': venue_name,
                'photo': responsive_image(ev.photo)['preview'] or None,
            })

    return {
        'entity':entity,
        'presentation':data,
        'branches':branches,
        'branches_count':len(branches),
        'districts_filter':districts_filter,
        'activities_filter':activities_filter,
        'top_directions':top_directions,
        'hero_image_url':hero_image_url,
        'org_logo_url': media['logo'],
        'org_cover_url': media['cover_photo'],
        'org_social': social_links(entity),
        'org_address': entity.address,
        'organization_google_maps_key': settings.GOOGLE_MAPS_API_KEY.strip(),
        'org_map_points': [{'id': b['pk'], 'name': b['name'], 'url': b['url'], 'address': b.get('address') or '',
                            'lat': b['lat'], 'lng': b['lng'], 'image': b.get('image_url') or ''}
                           for b in branches if b.get('lat') is not None and b.get('lng') is not None],
        'org_rating': {'avg': round(sum(r['rating'] for r in feed if r.get('rating')) / max(1, sum(1 for r in feed if r.get('rating'))), 1),
                       'count': sum(1 for r in feed if r.get('rating'))},
        'org_directions': activities_filter[:10],
        'districts_count': len(districts_filter),
        'org_specialists':org_specialists,
        'org_events':org_events,
        'specialists_section_enabled':specialists_enabled,
        'events_section_enabled':events_enabled,
        'programs':programs,
        'review_feed':feed,
    }


@require_safe
def activity_detail(request, pk):
    entity = get_object_or_404(Activity.objects.select_related('place__category','place__organization','program__organization'), pk=pk)
    data = present(entity, _language(request))
    if not data['visible']:
        raise Http404
    request._seo_entity = entity
    feed = [{'target_name':data['name'], 'target_url':data['url']+'#reviews', 'text':review.text, 'rating':review.rating}
        for review in public_review_queryset(ActivityReview.objects.filter(activity=entity)).order_by('-created_at')[:30]]
    track_subject_view(request=request, subject=entity)
    return render(request,'catalog/public_entity_detail.html',{
        'entity':entity,'presentation':data,'place':entity.place,'place_presentation':present(entity.place,_language(request)),
        'review_feed':feed, **build_public_entity_seo_payload(entity, request, _language(request))})
