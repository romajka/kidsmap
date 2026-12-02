"""Public directory: only approved networks and current published affiliations."""
from urllib.parse import urlencode

from django.core.paginator import Paginator
from django.db.models import Count, F, Q
from django.shortcuts import render
from django.utils.translation import override, pgettext
from django.views.decorators.http import require_safe

from catalog.models import Organization, Place
from catalog.services.content_quality import published_place_queryset
from catalog.services.locations import get_all_districts_flat_choices
from catalog.services.organization_state import social_links
from catalog.services.public_presentation import language_code, public_url, translated
from catalog.services.responsive_images import responsive_image


def _directory_copy(language):
    with override(language):
        return {
            "title": pgettext("Organization directory", "Организации"),
            "intro": pgettext("Organization directory", "Найдите свою сеть — выберите удобный филиал"),
            "description": pgettext(
                "Organization directory",
                "Образовательные центры, творческие студии и спортивные сети. "
                "Все опубликованные филиалы организации — на одной странице.",
            ),
            "search": pgettext("Organization directory", "Название или направление"),
            "district": pgettext("Organization directory", "Район / регион"),
            "all": pgettext("Organization directory", "Все районы"),
            "submit": pgettext("Organization directory", "Найти"),
            "results": pgettext("Organization directory", "Организаций найдено"),
            "branches": pgettext("Organization directory", "Филиалов"),
            "photos": pgettext("Organization directory", "Фотографии филиалов"),
            "empty_branches": pgettext("Organization directory", "Филиалы пока не добавлены"),
            "open": pgettext("Organization directory", "Об организации и филиалах"),
            "empty": pgettext("Organization directory", "Ничего не нашли"),
            "empty_text": pgettext("Organization directory", "Попробуйте другое название или выберите другой район."),
            "reset": pgettext("Organization directory", "Сбросить фильтры"),
            "fallback": pgettext("Organization directory", "Часть текста показана на азербайджанском."),
            "network_tag": pgettext("Organization directory", "Сеть центров"),
            "network_banner_title": pgettext("Organization directory", "Единая сеть филиалов"),
            "network_banner_sub": pgettext("Organization directory", "Один бренд — удобные локации по всему городу"),
            "view_network": pgettext("Organization directory", "Смотреть сеть и филиалы"),
        }


def confirmed_branches():
    return published_place_queryset(Place.objects.all()).filter(
        organization_relationship_kind__in=('business', 'informational'),
        organization_join_place_ownership_version=F('ownership_version'),
        organization_join_org_ownership_version=F('organization__ownership_version'),
        organization__status='published', organization__approved_at__isnull=False,
        organization__archived_at__isnull=True,
    )


@require_safe
def organization_list(request):
    from catalog.services.features import require_organizations_section_enabled
    require_organizations_section_enabled()
    lang = language_code(getattr(request, 'LANGUAGE_CODE', 'az'))
    text = _directory_copy(lang)
    query = request.GET.get('q', '').strip()[:200]
    district = request.GET.get('district', '').strip()[:100]
    districts = get_all_districts_flat_choices(lang)
    labels = dict(districts)
    organizations = Organization.objects.filter(status='published', approved_at__isnull=False, archived_at__isnull=True)
    if query:
        match = Q()
        for code in ('az', 'ru', 'en'):
            match |= Q(**{f'name_{code}__icontains': query}) | Q(**{f'description_{code}__icontains': query})
        organizations = organizations.filter(match)
    branches = confirmed_branches()
    if district:
        organizations = organizations.filter(pk__in=branches.filter(district=district).values('organization_id')) if district in labels else organizations.none()
    page = Paginator(organizations.order_by(f'name_{lang}', 'name_az', 'pk'), 12).get_page(request.GET.get('page'))
    ids = [org.pk for org in page]
    totals = dict(branches.filter(organization_id__in=ids).values('organization_id').annotate(total=Count('pk')).values_list('organization_id', 'total'))
    regions = {}
    for org_id, key in branches.filter(organization_id__in=ids).values_list('organization_id', 'district').distinct():
        if key in labels:
            regions.setdefault(org_id, set()).add(labels[key])
    # Window limit keeps thumbnail fetching bounded even for large networks.
    from django.db.models import Window
    from django.db.models.functions import RowNumber
    pictures = {}
    candidates = branches.filter(organization_id__in=ids).exclude(photo='', cover_photo='').annotate(
        row=Window(expression=RowNumber(), partition_by=[F('organization_id')], order_by=F('pk').asc())
    ).filter(row__lte=3)
    for place in candidates:
        photo = responsive_image(place.public_image_file)['preview']
        if photo:
            pictures.setdefault(place.organization_id, []).append({'url': photo, 'name': translated(place, 'name', lang)[0]})
    cards = []
    for org in page:
        name, name_lang = translated(org, 'name', lang)
        description, description_lang = translated(org, 'description', lang)
        districts_list = sorted(regions.get(org.pk, []))
        cards.append(dict(name=name, name_language=name_lang, description=description, description_language=description_lang,
            fallback=name_lang != lang or bool(description and description_lang != lang), url=public_url(org, lang),
            branch_count=totals.get(org.pk, 0), districts=districts_list,
            districts_preview=districts_list[:3], districts_extra_count=max(0, len(districts_list) - 3),
            photos=([{'url': responsive_image(org.cover_photo)['src'], 'name': name}] if org.cover_photo else []) + pictures.get(org.pk, [])[:2 if org.cover_photo else 3],
            logo=responsive_image(org.logo)['preview'], monogram=(name or 'K')[:1].upper(),
            socials=social_links(org)))
    params = {key: value for key, value in [('q', query), ('district', district)] if value}
    return render(request, 'catalog/organization_list.html', dict(
        text=text, seo_title=f"{text['title']} — KidsMap", meta_description=text['description'],
        q=query, district=district, districts=districts, cards=cards, page_obj=page,
        query_without_page=urlencode(params),
    ))
