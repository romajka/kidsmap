"""Specialist directory, specialist pages and owner specialist editing."""

from django.conf import settings
from django.contrib import messages
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _
from django.utils.translation import override, pgettext
from django.views.decorators.http import require_POST
from ..forms import OwnerSpecialistForm
from ..models import Specialist
from ..services.owner_specialist_use_cases import save_owner_specialist_profile
from ..services.features import require_specialists_section_enabled
from ..services.specialist_collections import (
    MIN_INDEXABLE_SPECIALISTS,
    SPECIALIST_COLLECTIONS,
    filter_specialist_direction,
    filter_specialist_subject,
    public_specialists,
    specialist_directory_copy,
)
from .common import _engagement_login_required_response, _redirect_to_login
from .public import _review_submission_response


def serve_specialist_document(request, document_id):
    require_specialists_section_enabled()
    from catalog.models import SpecialistDocument
    from django.http import FileResponse, Http404

    doc = get_object_or_404(SpecialistDocument, pk=document_id)
    from catalog.services.specialist_documents import can_download_document
    if not can_download_document(request.user, doc):
        raise Http404(_("Документ не найден или доступ ограничен."))
    # Legacy public files require an explicitly verified operational transition.
    from catalog.private_storage import is_private_document_file
    if not is_private_document_file(doc.file):
        raise Http404()
    try:
        response = FileResponse(doc.file.open('rb'), as_attachment=True, filename='document.bin',
                                content_type='application/octet-stream')
    except (OSError, ValueError):
        raise Http404() from None
    response['Cache-Control'] = 'private, no-store'
    response['X-Content-Type-Options'] = 'nosniff'
    response['Content-Security-Policy'] = "sandbox; default-src 'none'"
    return response

def specialist_list(request, collection_slug=None):
    require_specialists_section_enabled()
    collection = SPECIALIST_COLLECTIONS.get(collection_slug)
    if collection_slug and collection is None:
        raise Http404()
    directory_url = reverse("specialist_list")
    filter_link_base = directory_url if collection else ""
    filters = collection.params(request.GET.get("page")) if collection else request.GET

    from catalog.models import Specialist, SpecialistSpecialization, Region, District, MetroStation, SpecialistPracticeLocation
    from catalog.services.public_filter_options import build_public_specialist_filter_options
    from catalog.services.specialist_filtering import (
        apply_specialist_price_filter, get_specialist_max_price,
        normalize_specialist_price_bounds, order_by_specialist_price, specialist_format_match,
    )
    from catalog.services.specialist_formats import format_choices, profile_format_codes, public_format_label
    from django.db import models
    from django.core.paginator import InvalidPage, Paginator

    from django.db.models import Prefetch
    qs = public_specialists().prefetch_related(
        Prefetch('practice_locations', queryset=SpecialistPracticeLocation.objects.filter(is_active=True)
                 .select_related('place', 'region', 'district', 'metro')), 'specializations')

    from catalog.services.specialist_subjects import SUBJECTS, TUTOR_CODES, subject_item, profile_subjects
    from catalog.services.age_display import format_age_range
    from catalog.services.specialist_presentation import specialist_card_price

    spec_code = (filters.get("specialization") or "").strip()
    subject_code = (filters.get("subject") or "").strip()

    def with_subject(queryset):
        return filter_specialist_subject(queryset, subject_code)

    def with_direction(queryset):
        return filter_specialist_direction(queryset, spec_code)

    # The price scale follows the selected specialty; discovery below can switch it.
    specialist_price_max = get_specialist_max_price(with_direction(with_subject(qs)))

    # 1. Search Query
    q = (filters.get("q") or "").strip()
    if q:
        subject_matches = [code for code, labels in SUBJECTS.items()
                           if any(q.casefold() in label.casefold() for label in labels[:3])]
        qs = qs.filter(
            models.Q(name__icontains=q)
            | models.Q(name_alt__icontains=q)
            | models.Q(bio_ru__icontains=q)
            | models.Q(bio_az__icontains=q)
            | models.Q(bio_en__icontains=q)
            | models.Q(specializations__name__icontains=q)
            | models.Q(specializations__name_ru__icontains=q)
            | models.Q(specializations__name_az__icontains=q)
            | models.Q(specializations__name_en__icontains=q)
            | models.Q(specializations__code__in=subject_matches)
        )

    formats = tuple(dict.fromkeys(code for code in filters.getlist("format")
                                  if code in ("online", "office", "visit", "offline")))
    region_key = (filters.get("region") or "").strip()
    district_key = (filters.get("district") or "").strip()
    metro_key = (filters.get("metro") or "").strip()
    online_only = formats == ("online",)
    office_allowed = not formats or "office" in formats or "offline" in formats
    if online_only:
        region_key = district_key = ""
    if not office_allowed or (region_key and region_key != "baku"):
        metro_key = ""
    district_region = District.objects.filter(pk=district_key).values("region_id")[:1] if district_key else None
    geography = dict(region=region_key, district=district_key, district_region=district_region, metro=metro_key)

    # 5. Age (supports age_from and age_to range like catalog places, with fallback to single age)
    age = (filters.get("age") or "").strip()
    age_from = (filters.get("age_from") or "").strip()
    age_to = (filters.get("age_to") or "").strip()

    if age_from.isdigit() or age_to.isdigit():
        af_val = int(age_from) if age_from.isdigit() else 0
        at_val = int(age_to) if age_to.isdigit() else 18
        if not (af_val == 0 and at_val == 18):
            qs = qs.filter(
                (models.Q(age_from__isnull=True) | models.Q(age_from__lte=at_val))
                & (models.Q(age_to__isnull=True) | models.Q(age_to__gte=af_val))
            )
    elif age.isdigit():
        age_val = int(age)
        qs = qs.filter(
            (models.Q(age_from__isnull=True) | models.Q(age_from__lte=age_val))
            & (models.Q(age_to__isnull=True) | models.Q(age_to__gte=age_val))
        )

    # Price bounds for SQL, chips and forms.
    price_lower, price_upper = normalize_specialist_price_bounds(
        filters.get("price_from"), filters.get("price_to"),
        ceiling=specialist_price_max,
    )
    price_from = str(price_lower) if price_lower is not None else ""
    price_to = str(price_upper) if price_upper is not None else ""
    qs = apply_specialist_price_filter(qs, price_lower, price_upper)

    # 6a. Consultation Language
    consult_lang = (filters.get("language") or "").strip()
    if consult_lang in ["az", "ru", "en"]:
        qs = qs.filter(**{f"language_{consult_lang}": True})

    # 6b. Verified Specialist

    # 6c. Minimum Rating
    min_rating = (filters.get("min_rating") or "").strip()
    if min_rating:
        try:
            qs = qs.filter(rating_avg__gte=float(min_rating))
        except ValueError:
            pass

    # Quick links replace the current direction and subject, keeping all other filters.
    geo_candidates = with_direction(with_subject(qs)).order_by().values("pk")
    qs = qs.filter(specialist_format_match(formats, **geography))
    # The online branch also matches outside the requested in-person area.
    if 'online' in formats and len(formats) > 1 and any((region_key, district_key, metro_key)):
        local_formats = tuple(code for code in formats if code != 'online')
        local_match = Specialist.objects.filter(pk=models.OuterRef('pk')).filter(specialist_format_match(local_formats, **geography))
        qs = qs.annotate(online_match_only=~models.Exists(local_match))
    direction_candidates = qs
    subject_candidates = with_subject(qs)
    qs = with_direction(subject_candidates)

    # 7. Sorting
    sort = (filters.get("sort") or "new").strip()
    if sort == "rating":
        qs = qs.order_by("-rating_avg", "-rating_count", "-created_at")
    elif sort in {"price_asc", "price_desc"}:
        qs = order_by_specialist_price(
            qs, descending=sort == "price_desc", lower=price_lower, upper=price_upper,
        )
    elif sort == "experience":
        qs = qs.order_by("-experience_years", "-created_at")
    else:
        qs = qs.order_by("-created_at", "-pk")

    qs = qs.distinct()

    paginator = Paginator(qs, 12)
    page_number = filters.get("page")
    if collection:
        try:
            page_obj = paginator.page(page_number if page_number is not None else 1)
        except InvalidPage as error:
            raise Http404() from error
        request._seo_specialist_page_number = page_obj.number
        if paginator.count < MIN_INDEXABLE_SPECIALISTS:
            request._seo_robots = "noindex,follow"
    else:
        page_obj = paginator.get_page(page_number)

    active_filter_chips = []
    language = (request.LANGUAGE_CODE or "az").split("-")[0]

    specialist_query_params = filters.copy()
    specialist_query_params.pop("page", None)
    specialist_query_params.pop("format", None)
    if formats:
        specialist_query_params.setlist("format", formats)
    for key, value in (("region", region_key), ("district", district_key), ("metro", metro_key)):
        if not value:
            specialist_query_params.pop(key, None)
    for name, value in (("price_from", price_from), ("price_to", price_to)):
        specialist_query_params.pop(name, None)
        if value:
            specialist_query_params[name] = value

    def rebuild_url(*exclude_params):
        params = specialist_query_params.copy()
        for name in exclude_params:
            params.pop(name, None)
        return f"{filter_link_base}?{params.urlencode()}" if params else directory_url

    if q:
        active_filter_chips.append({
            "label": f"{_('Поиск')}: {q}",
            "remove_url": rebuild_url("q")
        })
    if spec_code:
        spec_obj = SpecialistSpecialization.objects.filter(code=spec_code).first()
        if spec_obj:
            active_filter_chips.append({
                "label": spec_obj.name_i18n(language),
                "remove_url": rebuild_url("specialization")
            })
    if subject_code:
        active_filter_chips.append({
            'label': subject_item(subject_code, language)['label'] if subject_code in SUBJECTS else subject_code,
            'remove_url': rebuild_url('subject'),
        })
    choices = dict(format_choices(language))
    legacy_offline_label = {"ru": "Очно", "az": "Əyani", "en": "In person"}[language]
    for code in formats:
        remaining = [value for value in formats if value != code]
        params = specialist_query_params.copy()
        params.pop("format", None)
        if remaining:
            params.setlist("format", remaining)
        active_filter_chips.append({
            "label": choices.get(code, legacy_offline_label),
            "remove_url": "?" + params.urlencode() if params else request.path,
        })
    if region_key:
        reg_obj = Region.objects.filter(key=region_key).first()
        if reg_obj:
            active_filter_chips.append({
                "label": reg_obj.name_i18n(language),
                "remove_url": rebuild_url("region")
            })
    if district_key:
        dist_obj = District.objects.filter(key=district_key).first()
        if dist_obj:
            active_filter_chips.append({
                "label": dist_obj.name_i18n(language),
                "remove_url": rebuild_url("district")
            })
    if metro_key:
        metro_obj = MetroStation.objects.filter(key=metro_key).first()
        if metro_obj:
            active_filter_chips.append({
                "label": metro_obj.name_i18n(language),
                "remove_url": rebuild_url("metro")
            })
    if (age_from or age_to) and not (age_from in {"", "0"} and age_to in {"", "18"}):
        if language == "az":
            age_label = f"{age_from or '0'}–{age_to or '18'} yaş"
        elif language == "en":
            age_label = f"{age_from or '0'}–{age_to or '18'} years"
        else:
            age_label = f"{age_from or '0'}–{age_to or '18'} лет"
        active_filter_chips.append({
            "label": f"{_('Возраст')}: {age_label}",
            "remove_url": rebuild_url("age_from", "age_to", "age")
        })
    elif age:
        active_filter_chips.append({
            "label": f"{_('Возраст')}: {age}",
            "remove_url": rebuild_url("age")
        })
    if price_from or price_to:
        if price_to:
            price_label = f"{price_from or '0'}–{price_to} ₼"
        elif language == "az":
            price_label = f"{price_from} ₼-dən"
        elif language == "en":
            price_label = f"from {price_from} ₼"
        else:
            price_label = f"от {price_from} ₼"
        active_filter_chips.append({
            "label": price_label,
            "remove_url": rebuild_url("price_from", "price_to")
        })
    if consult_lang:
        lang_labels = {
            "az": _("Азербайджанский"),
            "ru": _("Русский"),
            "en": _("Английский"),
        }
        active_filter_chips.append({
            "label": f"{_('Язык')}: {lang_labels.get(consult_lang, consult_lang)}",
            "remove_url": rebuild_url("language")
        })
    if min_rating:
        active_filter_chips.append({
            "label": f"{_('Рейтинг')} ≥ {min_rating}",
            "remove_url": rebuild_url("min_rating")
        })

    filter_options = build_public_specialist_filter_options(
        language_code=language, candidate_ids=direction_candidates.order_by().values("pk"),
        geo_candidate_ids=geo_candidates, formats=formats, region=region_key,
        district=district_key, district_region=district_region, metro=metro_key,
        include_collections=not request.GET,
    )

    subject_options = [dict(subject_item(s['value'], language), count=s['count'])
                       for s in filter_options.specializations if s['value'] in SUBJECTS]
    subject_options.sort(key=lambda item: list(SUBJECTS).index(item['value']))
    subject_direction = spec_code if spec_code in ('primary_teacher', 'exam_prep_tutor') else 'tutor'
    if subject_direction != 'tutor':
        # Subject links in these two sections retain their specialty. Count only
        # profiles that can actually be reached through that intersection.
        eligible_ids = with_direction(direction_candidates).order_by().values('pk')
        subject_counts = dict(Specialist.objects.filter(pk__in=eligible_ids, specializations__code__in=SUBJECTS)
                              .order_by().values_list('specializations__code')
                              .annotate(total=models.Count('pk', distinct=True)))
        for item in subject_options:
            item['count'] = subject_counts.get(item['value'], 0)
    for item in subject_options:
        params = specialist_query_params.copy()
        params['specialization'] = subject_direction
        params['subject'] = item['value']
        item['url'] = f'{filter_link_base}?{params.urlencode()}'
    available_subjects = [item for item in subject_options if item['count']]
    filter_options.specializations[:] = [s for s in filter_options.specializations
                                         if s['value'] not in SUBJECTS or s['value'] == spec_code]
    filter_options.specializations.sort(key=lambda item: item['value'] != 'tutor')

    SPECIALIST_VISUALS = {
        "speech_therapist": {"icon": "record_voice_over", "color_bg": "#ede9fe", "color_text": "#7c3aed"},
        "psychologist": {"icon": "psychology", "color_bg": "#e0f2fe", "color_text": "#0284c7"},
        "child_psychologist": {"icon": "psychology_alt", "color_bg": "#e0f2fe", "color_text": "#0284c7"},
        "sports_psychologist": {"icon": "sports_score", "color_bg": "#e0f2fe", "color_text": "#0284c7"},
        "sports_coach": {"icon": "sports_soccer", "color_bg": "#ccfbf1", "color_text": "#0f766e"},
        "personal_trainer": {"icon": "fitness_center", "color_bg": "#ccfbf1", "color_text": "#0f766e"},
        "posture_correction_specialist": {"icon": "accessibility_new", "color_bg": "#ccfbf1", "color_text": "#0f766e"},
        "physical_rehab_specialist": {"icon": "assist_walker", "color_bg": "#ccfbf1", "color_text": "#0f766e"},
        "tutor": {"icon": "school", "color_bg": "#fef3c7", "color_text": "#b45309"},
        "primary_teacher": {"icon": "history_edu", "color_bg": "#fef3c7", "color_text": "#b45309"},
        "school_prep_teacher": {"icon": "draw", "color_bg": "#fef3c7", "color_text": "#b45309"},
        "math_tutor": {"icon": "calculate", "color_bg": "#fef3c7", "color_text": "#b45309"},
        "exam_prep_tutor": {"icon": "assignment", "color_bg": "#fef3c7", "color_text": "#b45309"},
        "english_teacher": {"icon": "translate", "color_bg": "#fef3c7", "color_text": "#b45309"},
        "russian_teacher": {"icon": "translate", "color_bg": "#fef3c7", "color_text": "#b45309"},
        "azerbaijani_teacher": {"icon": "translate", "color_bg": "#fef3c7", "color_text": "#b45309"},
        "pathologist": {"icon": "extension", "color_bg": "#fae8ff", "color_text": "#a21caf"},
        "early_development_specialist": {"icon": "child_care", "color_bg": "#ffe4e6", "color_text": "#be123c"},
        "sensory_integration": {"icon": "fingerprint", "color_bg": "#fae8ff", "color_text": "#a21caf"},
        "neuropediatrician": {"icon": "neurology", "color_bg": "#e0f7fa", "color_text": "#00838f"},
        "pediatrician": {"icon": "medical_services", "color_bg": "#e0f7fa", "color_text": "#00838f"},
        "physiotherapist": {"icon": "health_and_safety", "color_bg": "#e0f7fa", "color_text": "#00838f"},
        "rehab_specialist": {"icon": "healing", "color_bg": "#e0f7fa", "color_text": "#00838f"},
        "music_teacher": {"icon": "music_note", "color_bg": "#fce7f3", "color_text": "#be185d"},
        "drawing_teacher": {"icon": "palette", "color_bg": "#fed7aa", "color_text": "#c2410c"},
        "acting_teacher": {"icon": "theater_comedy", "color_bg": "#fed7aa", "color_text": "#c2410c"},
        "programming_mentor": {"icon": "code", "color_bg": "#dbeafe", "color_text": "#1d4ed8"},
        "robotics_teacher": {"icon": "smart_toy", "color_bg": "#dbeafe", "color_text": "#1d4ed8"},
        "child_numerology": {"icon": "pin", "color_bg": "#e8f4ed", "color_text": "#256546"},
        "career_guidance_specialist": {"icon": "explore", "color_bg": "#e2e8f0", "color_text": "#475569"},
    }

    primary_school = None
    specialization_chips = []
    for spec in filter_options.specializations:
        val = spec["value"]
        count = spec['count']
        keeps_subject = val in ('primary_teacher', 'exam_prep_tutor')
        if keeps_subject and subject_code and count:
            count = subject_candidates.filter(specializations__code=val).distinct().count()
        if not count and not (val == spec_code == 'primary_teacher'):
            continue
        visual = SPECIALIST_VISUALS.get(val, {"icon": "school", "color_bg": "#f1f5f9", "color_text": "#475569"})
        chip_params = specialist_query_params.copy()
        chip_params["specialization"] = val
        if not keeps_subject:
            chip_params.pop("subject", None)
        chip_url = f"{filter_link_base}?{chip_params.urlencode()}"
        chip = {
            "value": val,
            "label": spec["label"],
            "count": count,
            "url": chip_url,
            "icon": visual["icon"],
            "color_bg": visual["color_bg"],
            "color_text": visual["color_text"],
            "is_active": (spec_code == val),
        }
        if val == 'primary_teacher':
            primary_school = chip
        if count:
            specialization_chips.append(chip)

    specialization_chips.sort(
        key=lambda c: (c["value"] != "tutor", -c["count"])
    )
    all_params = specialist_query_params.copy()
    all_params.pop('specialization', None)
    all_params.pop('subject', None)
    all_specializations_url = f"{filter_link_base}?{all_params.urlencode()}"
    tutor_params = all_params.copy()
    tutor_params['specialization'] = 'tutor'
    has_tutors = any(chip['value'] == 'tutor' for chip in specialization_chips)
    all_tutors_url = f"{filter_link_base}?{tutor_params.urlencode()}" if has_tutors else None

    # Count specialists matching the current filters
    count = paginator.count
    if language == "az":
        results_count_label = f"{count} mütəxəssis tapıldı"
    elif language == "en":
        results_count_label = f"Found {count} specialist" if count == 1 else f"Found {count} specialists"
    else:
        rem10 = count % 10
        rem100 = count % 100
        if rem10 == 1 and rem100 != 11:
            results_count_label = f"Найден {count} специалист"
        elif 2 <= rem10 <= 4 and not (12 <= rem100 <= 14):
            results_count_label = f"Найдено {count} специалиста"
        else:
            results_count_label = f"Найдено {count} специалистов"

    # Enrich specialist cards with strictly ordered and preformatted metadata
    age_unit = {"az": "yaş", "ru": "лет", "en": "yrs"}[language]
    for specialist in page_obj:
        # Check if photo exists on storage
        specialist.has_valid_photo = False
        if specialist.photo:
            try:
                if specialist.photo.storage.exists(specialist.photo.name):
                    specialist.has_valid_photo = True
            except Exception:
                specialist.has_valid_photo = False

        # 0. Initials for avatar placeholder
        name_parts = (specialist.name or "").strip().split()
        if len(name_parts) >= 2:
            specialist.card_initials = (name_parts[0][:1] + name_parts[1][:1]).upper()
        elif len(name_parts) == 1:
            specialist.card_initials = name_parts[0][:2].upper()
        else:
            specialist.card_initials = "KM"

        # 1. Specialization list
        specialist.card_subjects = profile_subjects(specialist, language)
        specialist.card_specializations = [s for s in specialist.specializations.all() if s.code not in SUBJECTS]

        age_range = format_age_range(specialist.age_from, specialist.age_to, language)
        specialist.card_age = f"{age_range} {age_unit}" if age_range else ""

        # 3. Format
        codes = profile_format_codes(specialist)
        specialist.card_format_label = public_format_label(specialist, language)
        specialist.card_format_icon = {"online": "videocam", "office": "location_on", "visit": "home"}.get(
            codes[0] if len(codes) == 1 else "", "devices"
        )
        locations = list(specialist.practice_locations.all())
        location_names = []
        if 'office' in codes:
            for loc in locations:
                if loc.district:
                    name = loc.district.name_i18n(language)
                elif loc.metro:
                    name = loc.metro.name_i18n(language)
                elif loc.place and loc.place.district:
                    name = loc.place.district_i18n(language)
                else:
                    name = loc.address or (loc.region.name_i18n(language) if loc.region else "")
                if name and name not in location_names:
                    location_names.append(name)
        specialist.card_location = ", ".join(location_names)

        specialist.card_price = specialist_card_price(
            specialist, language, locations, lower=price_lower, upper=price_upper,
        )

    if collection:
        heading, description = collection.localized(language)
        title = heading
    else:
        heading, title, description = specialist_directory_copy(language)
        if spec_code == "primary_teacher" and language in ("az", "ru", "en"):
            with override(language):
                heading = pgettext("Specialist directory", "Учителя начальных классов")

    popular_collections = [
        {"url": item.path(), "title": item.localized(language)[0]}
        for item in filter_options.collections
        if item != collection
    ]

    open_price_prefix, _amount_placeholder, open_price_suffix = pgettext(
        "Specialist directory open-ended minimum price", "от {amount}"
    ).partition("{amount}")
    context = {
        "collection": collection,
        "directory_url": directory_url,
        "directory_heading": heading,
        "directory_intro": description if collection or not request.GET else "",
        "popular_collections": popular_collections,
        "specialist_pagination_url": request.path if collection else directory_url,
        "subject_options": subject_options,
        "available_subjects": available_subjects,
        "has_other_directions": any(chip['value'] != 'tutor' for chip in specialization_chips),
        "specialist_price_max": specialist_price_max,
        "open_price_prefix": open_price_prefix,
        "open_price_suffix": open_price_suffix,
        "page_obj": page_obj,
        "specialists": page_obj,
        "selected": {
            "q": q,
            "specialization": spec_code,
            "subject": subject_code,

            "region": region_key,
            "district": district_key,
            "metro": metro_key,
            "age": age,
            "age_from": age_from,
            "age_to": age_to,
            "price_from": price_from,
            "price_to": price_to,
            "sort": sort,
            "language": consult_lang,
            "min_rating": min_rating,
        },
        "filter_options": filter_options,
        "selected_formats": formats,
        "format_choices": choices.items(),
        "legacy_offline_label": legacy_offline_label,
        "online_only": online_only,
        "office_allowed": office_allowed,
        "specialization_chips": specialization_chips,
        "all_specializations_url": all_specializations_url,
        "all_tutors_url": all_tutors_url,
        "active_filter_chips": active_filter_chips,
        "specialist_query_without_page": "" if collection else specialist_query_params.urlencode(),
        "reset_filters_url": directory_url,
        "results_count_label": results_count_label,
        "directory_has_profiles": bool(count) or public_specialists().exists(),
        "education_alternative": not spec_code or spec_code in TUTOR_CODES or spec_code == "school_prep_teacher",
        "primary_school": primary_school,
        "language": language,
        "seo_title": f"{title} | KidsMap",
        "meta_description": description,
        "specialist_breadcrumb_items": [
            {"name": str(_("Главная")), "url": reverse("home") if language == "az" else f"/{language}/"},
            {"name": str(_("Педагоги и специалисты")), "url": directory_url if spec_code else None},
        ] + ([{"name": heading if collection else next(
            (s["label"] for s in filter_options.specializations if s["value"] == spec_code), spec_code
        ), "url": None}] if spec_code else []),
    }
    return render(request, "catalog/specialist_list.html", context)

def specialist_detail(request, slug):
    require_specialists_section_enabled()

    from catalog.models import Specialist, SpecialistReview, SpecialistPracticeLocation
    from catalog.services.public_urls import build_public_absolute_uri
    from django.db.models import Prefetch

    specialist = get_object_or_404(
        Specialist.objects.select_related("place_move").prefetch_related(
            "specializations",
            Prefetch('practice_locations', queryset=SpecialistPracticeLocation.objects.filter(is_active=True)
                     .select_related('place', 'region', 'district', 'metro')),
            "documents",
        ),
        slug=slug,
        status=Specialist.STATUS_PUBLISHED,
        is_active=True
    )

    from catalog.services.content_quality import public_review_queryset
    reviews = public_review_queryset(specialist.reviews.all()).order_by("-created_at")
    from catalog.services.public_review_replies import attach_public_review_replies
    reviews = attach_public_review_replies(reviews, kind="specialist", user=request.user)
    reviews_count = len(reviews)
    if specialist.rating_count != reviews_count:
        specialist.refresh_rating_stats()

    from catalog.services.specialist_documents import documents_for_current_person, is_person
    visible_documents = documents_for_current_person(specialist).filter(
        document_type__in=["diploma", "certificate"],
        status="approved",
        is_published=True, opted_in_by_id=specialist.verified_person_user_id,
        opted_in_at__isnull=False, opted_in_by__is_active=True,
    )
    if not specialist.verified_person_user_id or not specialist.person_verified_at:
        visible_documents = visible_documents.none()

    language = (request.LANGUAGE_CODE or "az").split("-")[0]

    seo_title = f"{specialist.name} — {', '.join(spec.name_i18n(language) for spec in specialist.specializations.all())}"
    meta_description = f"{specialist.name_alt or specialist.name}: {specialist.bio_i18n(language)[:150]}"

    has_coords = any(loc.lat is not None and loc.lng is not None for loc in specialist.practice_locations.all())

    from catalog.services.responsive_images import responsive_image
    photo_url = responsive_image(specialist.photo, portrait=True)["src"]
    context = {
        "specialist": specialist,
        "reviews": reviews,
        "visible_documents": visible_documents,
        "specialist_display_name": specialist.name,
        "specialist_alternate_name": specialist.name_alt,
        "language": language,
        "seo_title": seo_title,
        "seo_image_url": build_public_absolute_uri(request, photo_url),
        "meta_description": meta_description,
        "has_coords": has_coords,
        "google_maps_api_key": settings.GOOGLE_MAPS_API_KEY,
    }
    from catalog.services.specialist_presentation import public_profile_context
    context.update(public_profile_context(specialist))
    move = getattr(specialist, 'place_move', None)
    if move:
        from django.db.models import prefetch_related_objects
        from catalog.services.place_schedule import build_schedule_summary, serialize_place_schedule
        from catalog.services.seo import moved_specialist_seo

        locations = context['specialist_active_practice_locations']
        prefetch_related_objects(locations, 'schedule_days__intervals')
        for location in locations:
            location.structured_hours = build_schedule_summary(serialize_place_schedule(location), language)
        context.update(moved_specialist_seo(
            request, specialist, move.localized_seo.get(language, {}), language, context['seo_image_url'],
        ))
    context['can_manage_specialist'] = is_person(request.user, specialist)
    context['claim_workspace_url'] = reverse('specialist_workspace_claims', args=[specialist.pk])
    return render(request, "catalog/specialist_detail.html", context)

@require_POST
def add_specialist_review(request, pk):
    require_specialists_section_enabled()

    from catalog.models import Specialist, SpecialistReview
    from catalog.services.review_moderation import moderate_review_content
    from django.contrib import messages

    specialist = get_object_or_404(Specialist, pk=pk, status=Specialist.STATUS_PUBLISHED, is_active=True)

    if not request.user.is_authenticated:
        return _engagement_login_required_response(request, f"{specialist.get_absolute_url()}#reviews")

    rating_raw = (request.POST.get("rating") or "").strip()
    review_text = (request.POST.get("text") or "").strip()

    if not rating_raw:
        return _review_submission_response(request, ok=False, message=_("Выберите оценку от 1 до 5, чтобы отправить отзыв."),
                                           redirect_url=f"{specialist.get_absolute_url()}#reviews")

    try:
        rating = int(rating_raw)
    except (TypeError, ValueError):
        return _review_submission_response(request, ok=False, message=_("Оценка должна быть числом от 1 до 5."),
                                           redirect_url=f"{specialist.get_absolute_url()}#reviews")

    if rating < 1 or rating > 5:
        return _review_submission_response(request, ok=False, message=_("Оценка вне диапазона. Укажите значение от 1 до 5."),
                                           redirect_url=f"{specialist.get_absolute_url()}#reviews")

    if not review_text:
        return _review_submission_response(request, ok=False, message=_("Добавьте текст отзыва, чтобы другим пользователям было полезно ваше мнение."),
                                           redirect_url=f"{specialist.get_absolute_url()}#reviews")

    if len(review_text) > 5000:
        return _review_submission_response(request, ok=False, message=_("Текст отзыва слишком длинный. Сократите его до 5000 символов."),
                                           redirect_url=f"{specialist.get_absolute_url()}#reviews")

    author_name = ""
    if request.user.is_authenticated:
        candidates = (
            request.user.get_full_name(),
            request.user.get_username(),
            getattr(request.user, "email", ""),
        )
        for value in candidates:
            value = (value or "").strip()
            if value:
                author_name = value[:80]
                break
    if not author_name:
        author_name = _("Гость")

    moderated = moderate_review_content(author_name=author_name, text=review_text)

    defaults = {
        "rating": rating,
        "text": moderated.text,
        "author_name": moderated.author_name,
        "status": SpecialistReview.STATUS_PENDING,
        'submitted_at': timezone.now(), 'moderated_at': None, 'moderated_by': None,
        "is_approved": False,
        "rejection_reason": "",
    }

    from catalog.services.review_versions import submit_review, ReviewCooldown
    try:
        review_obj, revision = submit_review(target=specialist, user=request.user,
            rating=rating, text=moderated.text, author_name=moderated.author_name,
            contains_profanity=moderated.contains_profanity, enforce_cooldown=False)
    except ReviewCooldown as exc:
        from catalog.services.place_review_submission import cooldown_payload
        response = JsonResponse({'ok': False, 'cooldown': cooldown_payload(exc.next_allowed_at)}, status=429)
        response['Retry-After'] = str(cooldown_payload(exc.next_allowed_at)['retry_after'])
        return response

    from catalog.services.moderation_sla import submission_message
    message = submission_message('review')
    if moderated.contains_profanity:
        message = f"{message} {_('Нецензурные слова были автоматически скрыты.')}"

    return _review_submission_response(request, ok=True, message=message,
                                       redirect_url=f"{specialist.get_absolute_url()}#reviews")

def owner_specialist_create(request):
    require_specialists_section_enabled()

    if not request.user.is_authenticated:
        return _redirect_to_login(request)

    if request.method == "POST":
        form_action = (request.POST.get("form_action") or "").strip()
        draft_save_only = form_action == "save_draft"
        form = OwnerSpecialistForm(request.POST, request.FILES, draft_save_only=draft_save_only)
        result = save_owner_specialist_profile(user=request.user, form=form, draft_save_only=draft_save_only)
        if result.ok:
            messages.success(request, result.message)
            return redirect("owner_places_dashboard")
        form = result.form or form
    else:
        form = OwnerSpecialistForm()

    specializations = form.fields["specializations"].queryset.order_by("order", "name_ru")
    return render(
        request,
        "pages/owner_specialist_create.html",
        {
            "form": form,
            "specialist": None,
            "specializations": specializations,
            "meta_description": _("Добавление специалиста в каталог KidsMap."),
        },
    )

def owner_specialist_edit(request, pk):
    require_specialists_section_enabled()

    if not request.user.is_authenticated:
        return _redirect_to_login(request)

    specialist = get_object_or_404(Specialist, pk=pk, verified_person_user=request.user,
                                  verified_person_user__is_active=True, person_verified_at__isnull=False)

    if request.method == "POST":
        form_action = (request.POST.get("form_action") or "").strip()
        draft_save_only = form_action == "save_draft"
        form = OwnerSpecialistForm(
            request.POST,
            request.FILES,
            instance=specialist,
            draft_save_only=draft_save_only,
        )
        result = save_owner_specialist_profile(user=request.user, form=form, draft_save_only=draft_save_only)
        if result.ok:
            messages.success(request, result.message)
            return redirect("owner_places_dashboard")
        form = result.form or form
    else:
        form = OwnerSpecialistForm(instance=specialist)

    specializations = form.fields["specializations"].queryset.order_by("order", "name_ru")
    return render(
        request,
        "pages/owner_specialist_create.html",
        {
            "form": form,
            "specialist": specialist,
            "specializations": specializations,
            "meta_description": _("Редактирование профиля специалиста KidsMap."),
        },
    )
