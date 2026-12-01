from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from urllib.parse import urlencode

from django.conf import settings
from django.core.paginator import Paginator
from django.db.models import Q, Subquery
from django.http import HttpRequest
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _, override

from catalog.services.public_cache import cached
from catalog.services.catalog_aggregate_scope import aggregate_places, public_place_count
from catalog.interfaces.repositories import IPlaceRepository, ISettingsRepository
from catalog.models import Event, FunnelEvent, Place, Category, Subcategory
from catalog.repositories.django_repositories import DjangoPlaceRepository, DjangoSettingsRepository
from catalog.services.filtering import PlaceListFilters, build_new_page_stats
from catalog.services.public_filter_options import build_public_place_filter_options
from catalog.services.content_quality import public_place_queryset, public_review_queryset, published_place_queryset
from catalog.services.reactions import (
    liked_place_ids,
    mark_liked_flags,
    mark_place_review_reactions,
)
from catalog.services.review_sorting import (
    REVIEW_SORT_CHOICES,
    apply_review_sorting,
    normalize_review_sort,
)
from catalog.services.seo import build_catalog_seo_payload, build_place_seo_payload
from catalog.services.seo_landing_visibility import build_seo_landing_visibility
from catalog.services.responsive_images import responsive_image
from catalog.services.tracking import TrackingService
from catalog.services.features import is_events_section_enabled
from catalog.services.event_collections import listings_word
from catalog.services.rating_ranking import rating_sort_is_available


def _public_request_language(request: HttpRequest) -> str:
    supported = {code.split("-", 1)[0] for code, _label in settings.LANGUAGES}
    first_segment = request.path_info.strip("/").split("/", 1)[0].lower()
    if first_segment in supported:
        return first_segment
    return (settings.LANGUAGE_CODE or "az").split("-", 1)[0]


@dataclass(slots=True)
class PlaceController:
    place_repository: IPlaceRepository
    settings_repository: ISettingsRepository
    tracking_service: TrackingService

    @classmethod
    def build_default(cls) -> "PlaceController":
        return cls(
            place_repository=DjangoPlaceRepository(),
            settings_repository=DjangoSettingsRepository(),
            tracking_service=TrackingService.build_default(),
        )

    def build_list_context(
        self,
        request: HttpRequest,
        *,
        force_new_only: bool = False,
        created_after: datetime | None = None,
    ) -> dict:
        liked_ids = liked_place_ids(request)
        language_code = _public_request_language(request)
        filters = PlaceListFilters.from_request(request, force_new_only=force_new_only)

        qs = filters.apply(self.place_repository.filtered_active_queryset(created_after=created_after))
        timeline_places = []
        events = []
        stats_qs = None
        map_count = 0
        from catalog.services.public_map_page import coordinate_queryset
        showing_events = filters.event_type == "temporary" and not force_new_only
        rating_sort_available = False

        if showing_events:
            qs = self._filtered_event_queryset()
        elif force_new_only:
            stats_qs = qs
            timeline_places = list(qs.order_by("-created_at", "-id")[:5])
            qs = qs.exclude(id__in=[place.id for place in timeline_places])
        if not force_new_only and not showing_events:
            rating_sort_available = (
                filters.rating_sort_available
                if filters.rating_sort_available is not None
                else rating_sort_is_available()
            )

        django_repository = type(self.place_repository) is DjangoPlaceRepository
        unfiltered = django_repository and not (request.GET or force_new_only or created_after)
        paginator = Paginator(qs, 12)
        paginator.count = (cached("catalog_places_total", (), public_place_count) if unfiltered
                           else qs.order_by().values("pk").count())
        page_obj = paginator.get_page(request.GET.get("page"))
        if not force_new_only and not showing_events:
            map_count = cached(
                "catalog_map_count", (created_after, filters.selected()),
                lambda: coordinate_queryset(aggregate_places() if unfiltered else qs).order_by().values("pk").count(),
            )
        if not force_new_only:
            # Use the rendered page, including Paginator's invalid-page fallback,
            # so query variants never claim a canonical for nonexistent content.
            request._seo_catalog_page_number = page_obj.number
        if showing_events:
            events = page_obj.object_list

        from catalog.services.public_presentation import prepare_cards, organization_matches
        if not showing_events:
            card_places = page_obj.object_list
            if django_repository and not force_new_only and filters.sort == "new":
                # Keep visibility, filters and the page boundary in the ID
                # subquery. Join wide card fields only for the selected rows.
                card_places = (
                    Place.objects.filter(pk__in=Subquery(card_places.values("pk")))
                    .select_related("owner", "category")
                    .order_by("-created_at", "-id")
                )
            page_obj.object_list = prepare_cards(card_places, language_code, filters=filters)
        if timeline_places:
            timeline_places = prepare_cards(timeline_places, language_code, filters=filters)
        selected = filters.selected()
        query_without_page = urlencode(self._build_normalized_query_params(selected=selected, force_new_only=force_new_only))
        seo_payload = build_catalog_seo_payload(
            request=request,
            selected=selected,
            places=page_obj.object_list,
            total_count=page_obj.paginator.count,
            is_new_page=force_new_only,
            page_number=page_obj.number,
        )
        total_results = page_obj.paginator.count
        if showing_events:
            if language_code == "az":
                results_count_label = f"{total_results} tədbir tapıldı"
            elif language_code == "en":
                event_word = "event" if total_results == 1 else "events"
                results_count_label = f"{total_results} {event_word} found"
            else:
                mod_10 = total_results % 10
                mod_100 = total_results % 100
                if mod_10 == 1 and mod_100 != 11:
                    event_word = "мероприятие"
                elif mod_10 in {2, 3, 4} and mod_100 not in {12, 13, 14}:
                    event_word = "мероприятия"
                else:
                    event_word = "мероприятий"
                results_count_label = f"Найдено {total_results} {event_word}"
        elif language_code == "az":
            results_count_label = f"{total_results} məkan tapıldı"
        elif language_code == "en":
            results_count_label = f"Places found: {total_results}"
        else:
            results_count_label = f"Найдено мест: {total_results}"

        filter_option_args = dict(
            language_code=language_code,
            selected_category=selected.get("category", ""),
            selected_subcategory=selected.get("subcategory", ""),
            selected_district=selected.get("district", ""),
            selected_metro=selected.get("metro", ""),
        )
        public_filter_options = cached(
            'filter_options', filter_option_args,
            lambda: build_public_place_filter_options(**filter_option_args),
        )
        district_options = public_filter_options.districts
        metro_options = public_filter_options.metro

        # Hero stats use the same public sources as the home page (no hand-written
        # "65+ places" / "17 categories" that drift from the real catalogue).
        catalog_places_total = cached(
            'catalog_places_total', (), public_place_count,
        )
        catalog_categories_total = len(public_filter_options.categories)

        # Public recommendations follow the same eligibility as the sitemap.
        seo_landing_visibility = cached(
            'catalog_seo_visibility', (),
            lambda: build_seo_landing_visibility(
                self.settings_repository.get_catalog_settings()
            ),
        )
        catalog_seo_pages = seo_landing_visibility.pages(language_code, indexable_only=True)

        context = {
            "catalog_seo_pages": catalog_seo_pages,
            "catalog_places_total": catalog_places_total,
            "catalog_categories_total": catalog_categories_total,
            "organization_matches": organization_matches(filters.query, language_code),
            "places": [] if showing_events else page_obj.object_list,
            "events": events,
            "showing_events": showing_events,
            "timeline_places": timeline_places,
            "page_obj": page_obj,
            "results_total": page_obj.paginator.count,
            "results_count_label": results_count_label,
            "language": language_code,
            "query_without_page": query_without_page,
            "meta_description": seo_payload["meta_description"],
            "seo_title": seo_payload["seo_title"],
            "catalog_heading": seo_payload["catalog_heading"],
            "catalog_intro": seo_payload["catalog_intro"],
            "catalog_breadcrumb_schema_json": seo_payload["catalog_breadcrumb_schema_json"],
            "catalog_breadcrumb_items": seo_payload["catalog_breadcrumb_items"],
            "catalog_item_list_schema_json": seo_payload["catalog_item_list_schema_json"],
            "selected": selected,
            "catalog_price_max": filters.catalog_price_max,
            "catalog_price_step": "0.01" if any("." in str(value) for value in (
                filters.catalog_price_max, filters.price_from, filters.price_to,
            )) else "1",
            "rating_sort_available": rating_sort_available,
            "categories": public_filter_options.categories,
            "active_category_codes": {item["value"] for item in public_filter_options.categories},
            "subcategory_options": public_filter_options.subcategories,
            # Подкатегории показываем только внутри выбранной категории и
            # только те, за которыми реально есть места (пустые отсеяны ещё
            # в build_public_place_filter_options). Пустой список — значит
            # блок подкатегорий не рисуется вовсе.
            "selected_category_label": next(
                (
                    option["label"]
                    for option in public_filter_options.categories
                    if option["value"] == selected.get("category")
                ),
                "",
            ),
            "subcategory_options_for_category": [
                option
                for option in public_filter_options.subcategories
                if selected.get("category")
                and option.get("category_code") == selected.get("category")
            ],
            "district_options": district_options,
            "metro_options": metro_options,
            "is_new_page": force_new_only,
            "reset_filters_url": self._base_list_url(force_new_only=force_new_only),
            "catalog_places_nearby_url": self._build_event_type_url(
                selected=selected,
                force_new_only=force_new_only,
                event_type="permanent",
            ),
            "catalog_events_url": self._build_event_type_url(
                selected=selected,
                force_new_only=force_new_only,
                event_type="temporary",
            ),
            "active_filter_chips": self._build_active_filter_chips(
                selected=selected,
                force_new_only=force_new_only,
                language_code=language_code,
            ),
            "popular_districts": self._build_popular_options(
                available=district_options,
                preferred=("Ясамал", "Нариманов", "Насими", "Сабаиль"),
            ),
            "popular_metro": self._build_popular_options(
                available=metro_options,
                preferred=("28 Май", "Гянджлик", "Эльмляр Академиясы", "Нариман Нариманов", "Иншаатчылар"),
            ),
            "catalog_map_places_count": map_count,
            "catalog_map_missing_count": max(paginator.count - map_count, 0) if not force_new_only else 0,
            "analytics_events": self._build_list_analytics_events(
                selected=selected,
                results_total=page_obj.paginator.count,
                force_new_only=force_new_only,
            ),
        }
        visible_items_count = len(events) if showing_events else len(context["places"])
        context["catalog_grid_placeholders"] = (3 - (visible_items_count % 3)) % 3

        self.tracking_service.track_catalog_funnel_events(
            request=request,
            selected=context["selected"],
            results_total=page_obj.paginator.count,
            is_new_page=force_new_only,
        )

        if not showing_events:
            mark_liked_flags(context["places"], liked_ids)
        mark_liked_flags(context["timeline_places"], liked_ids)

        if force_new_only:
            now = timezone.now()
            for item in context["timeline_places"]:
                item.days_since_added = max((now - item.created_at).days, 0)
            for item in context["places"]:
                item.days_since_added = max((now - item.created_at).days, 0)

            stats_qs = stats_qs if stats_qs is not None else self.place_repository.active_queryset().none()
            context["new_stats_days"] = int(filters.days) if filters.days.isdigit() else 30
            context["new_stats"] = build_new_page_stats(stats_qs)

        return context

    def build_events_landing_context(self, request: HttpRequest) -> dict:
        language_code = request.LANGUAGE_CODE
        now = timezone.now()

        # --- read filter params ---
        q = (request.GET.get("q") or "").strip()
        category = (request.GET.get("category") or "").strip()
        from catalog.services.locations import normalize_to_key
        district = normalize_to_key((request.GET.get("district") or "").strip())
        date_filter = (request.GET.get("date_filter") or "").strip()
        age_from = (request.GET.get("age_from") or "").strip()
        age_to = (request.GET.get("age_to") or "").strip()
        is_free = request.GET.get("free") == "1"
        sort = (request.GET.get("sort") or "date").strip()

        selected = {
            "q": q,
            "category": category,
            "district": district,
            "date_filter": date_filter,
            "age_from": age_from,
            "age_to": age_to,
            "free": "1" if is_free else "",
            "sort": sort,
            **{key: str(request.GET.get(key) or "").strip() for key in ("view", "month", "date", "date_from", "date_to", "format", "age", "lang")},
        }

        qs = self._filtered_event_queryset(
            q=q,
            category=category,
            district=district,
            date_filter=date_filter,
            age_from=age_from,
            age_to=age_to,
            is_free=is_free,
            sort=sort,
            period_params=request.GET,
            calendar=request.GET.get("view") == "calendar",
        )

        # --- afisha history: ended events of the last year, newest first ---
        events_when = 'past' if request.GET.get('when') == 'past' and request.GET.get('view') != 'calendar' else ''
        selected['when'] = events_when
        if events_when:
            from catalog.services.event_afisha import query_past_events
            qs = query_past_events(selected, now=now)

        # --- total active (unfiltered) for stats ---
        active_total = self._filtered_event_queryset().count()
        from catalog.services.event_calendar import build_event_calendar
        events_mode = 'calendar' if request.GET.get('view') == 'calendar' else 'list'
        calendar_events = list(qs) if events_mode == 'calendar' else []
        event_calendar = build_event_calendar(selected, calendar_events, now=now, path=request.path)
        if events_mode == 'calendar' and not event_calendar['valid']:
            qs = qs.none()
            calendar_events = []

        from catalog.services.event_sessions import group_sessions, paginate_session_groups

        page_number = request.GET.get("page")
        if not events_when and events_mode == 'list':
            page_obj, events, results_total, first_event_position = paginate_session_groups(
                qs, page_number, per_page=12)
        else:
            page_obj = Paginator(qs, 12).get_page(page_number)
            events = list(page_obj.object_list)
            results_total = page_obj.paginator.count
            first_event_position = page_obj.start_index()
        event_calendar['selected_groups'] = group_sessions(event_calendar['selected_events'], now=now)
        # Showtimes of one show on one day share a card; history stays one card per event.
        event_groups = group_sessions(events, now=now) if not events_when else [
            {'event': event, 'sessions': [], 'multi': False} for event in events]
        # Phones get a day-by-day agenda for the date chips (today, weekend, ...).
        from catalog.services.event_sessions import by_day
        event_days = []
        if date_filter and not events_when and events_mode == 'list':
            from catalog.services.event_queries import BAKU, parse_event_period
            period_start = parse_event_period(request.GET, now=now).start
            event_days = by_day(event_groups, now=now, first_day=period_start.astimezone(BAKU).date() if period_start else None)

        # --- build query string without page ---
        query_params = {k: v for k, v in selected.items() if v and not (k == 'sort' and v == 'date')}
        if sort and sort != "date":
            query_params["sort"] = sort
        query_without_page = urlencode(query_params)
        from catalog.services.event_calendar import build_event_filter_options
        public_filter_options = build_event_filter_options(
            language_code=language_code,
            selected_category=selected.get("category", ""),
            selected_district=selected.get("district", ""),
        )

        # --- i18n strings ---
        count_label = listings_word(results_total, language_code)
        if language_code == "az":
            seo_title = "Bakıda uşaqlar üçün tədbirlər afişası | KidsMap"
            heading = "Bakıda uşaqlar üçün tədbirlər"
            intro = "Bakıda bu gün və ya həftəsonu uşaqlarla hara getmək olar? Tamaşaları, sərgiləri və ustad dərslərini tarixə və yaşa görə seçin."
            description = (
                "Bakıda uşaqlar üçün tamaşalar, ustad dərsləri və ailəvi tədbirlər. "
                "Bu gün və həftəsonu üçün tədbirləri tarixə, yaşa və rayona görə seçin."
            )
            results_count_label = f"{count_label} tapıldı"
            stat_label = f"Dərc olunub — bu gün və sonra: {active_total}"
            search_placeholder = "Tədbir axtar..."
        elif language_code == "en":
            seo_title = "Kids’ Events in Baku — What’s On | KidsMap"
            heading = "Kids’ events in Baku"
            intro = "Wondering what to do with kids in Baku today or this weekend? Browse shows, exhibitions and workshops by date and age."
            description = (
                "Find kids’ shows, workshops and family events in Baku. "
                "Browse what’s on today or this weekend by date, age and district."
            )
            results_count_label = f"{count_label} found"
            stat_label = f"Published — today and later: {active_total}"
            search_placeholder = "Search events..."
        else:
            seo_title = "Детская афиша Баку — мероприятия для детей | KidsMap"
            heading = "Детская афиша Баку"
            intro = "Куда пойти с детьми в Баку сегодня или на выходных? Выберите спектакль, выставку или мастер-класс по дате и возрасту ребёнка."
            description = (
                "Спектакли, мастер-классы и семейные мероприятия в Баку. "
                "Найдите событие на сегодня или выходные по дате, возрасту ребёнка и району."
            )
            stat_label = f"Опубликовано — сегодня и далее: {active_total}"
            results_count_label = "В расписании " + count_label
            search_placeholder = "Найти мероприятие..."

        if events_when:
            from catalog.services.event_afisha import ru_plural
            total = page_obj.paginator.count
            results_count_label = {
                'az': f"Keçmiş tədbirlər: {total}",
                'en': f"Past events: {total}",
            }.get(language_code, f"{total} " + ru_plural(total, 'прошедшее событие', 'прошедших события', 'прошедших событий'))
        from catalog.services.event_afisha import build_event_quick_stats
        from catalog.services.event_languages import choices as event_language_choices
        return {
            "events_when": events_when,
            "events_quick_stats": build_event_quick_stats(now=now),
            "events": events,
            "event_groups": event_groups,
            "event_days": event_days,
            "calendar_events": calendar_events,
            "event_calendar": event_calendar,
            "events_mode": events_mode,
            "events_mode_urls": {mode: event_calendar[mode + '_url'] for mode in ('list', 'calendar')},
            "events_quick_urls": event_calendar['quick_urls'],
            "event_format_choices": Event._meta.get_field('event_format').choices,
            "event_language_choices": event_language_choices(language_code),
            "page_obj": page_obj,
            "first_event_position": first_event_position,
            "results_total": results_total,
            "results_count_label": results_count_label,
            "language": language_code,
            "query_without_page": query_without_page,
            "seo_title": seo_title,
            "meta_description": description,
            "events_heading": heading,
            "events_intro": intro,
            "events_stat_label": stat_label,
            "events_search_placeholder": search_placeholder,
            "events_stats": {
                "total": active_total,
            },
            "selected": selected,
            "categories": public_filter_options['categories'],
            "district_options": public_filter_options['districts'],
            "has_active_filters": bool(query_params.keys() - {"view", "month", "date", "when"}),
        }

    def _filtered_event_queryset(
        self, *, q="", category="", district="", date_filter="", age_from="",
        age_to="", is_free=False, sort="date", period_params=None, calendar=False,
    ):
        from catalog.services.event_queries import query_public_events
        params = dict((period_params or {}).items())
        params.update(q=q, category=category, district=district, date_filter=date_filter,
                      age_from=age_from, age_to=age_to, free="1" if is_free else "", sort=sort)
        return query_public_events(params, calendar=calendar)

    def _base_list_url(self, *, force_new_only: bool) -> str:
        return reverse("place_new") if force_new_only else reverse("place_list")

    def build_normalized_list_query(self, request: HttpRequest, *, force_new_only: bool = False) -> str:
        selected = PlaceListFilters.from_request(request, force_new_only=force_new_only).selected()
        params = self._build_normalized_query_params(selected=selected, force_new_only=force_new_only)
        page_number = str(request.GET.get("page") or "").strip()
        if page_number.isdigit() and page_number != "1":
            params["page"] = page_number
        return urlencode(params)

    def _build_normalized_query_params(self, *, selected: dict, force_new_only: bool) -> dict[str, str]:
        params: dict[str, str] = {}

        def add_param(name: str, value: str | None) -> None:
            clean_value = str(value or "").strip()
            if clean_value:
                params[name] = clean_value

        add_param("q", selected.get("q"))
        add_param("category", selected.get("category"))
        add_param("subcategory", selected.get("subcategory"))
        add_param("district", selected.get("district"))
        add_param("min_rating", selected.get("min_rating"))
        if not force_new_only:
            add_param("event_type", selected.get("event_type"))

        add_param("metro", selected.get("metro"))
        age_from = str(selected.get("age_from") or "").strip()
        age_to = str(selected.get("age_to") or "").strip()
        if age_from or age_to:
            if not (age_from in {"", "0"} and age_to in {"", "18"}):
                add_param("age_from", age_from)
                add_param("age_to", age_to)

        price_from = str(selected.get("price_from") or "").strip()
        price_to = str(selected.get("price_to") or "").strip()
        add_param("price_from", price_from)
        add_param("price_to", price_to)

        if not force_new_only:
            sort_value = str(selected.get("sort") or "").strip()
            if sort_value and sort_value != "new":
                add_param("sort", sort_value)
        else:
            days_value = str(selected.get("days") or "").strip()
            if days_value and days_value != "30":
                add_param("days", days_value)
            if str(selected.get("with_photo") or "").strip() == "1":
                params["with_photo"] = "1"
            if str(selected.get("verified") or "").strip() == "1":
                params["verified"] = "1"

        return params

    def _build_active_filter_chips(self, *, selected: dict, force_new_only: bool, language_code: str) -> list[dict[str, str]]:
        base_url = self._base_list_url(force_new_only=force_new_only)
        base_params = self._build_normalized_query_params(selected=selected, force_new_only=force_new_only)
        chips: list[dict[str, str]] = []

        def remove_url(*param_names: str) -> str:
            next_params = dict(base_params)
            for param_name in param_names:
                next_params.pop(param_name, None)
            query = urlencode(next_params)
            return f"{base_url}?{query}" if query else base_url

        query = str(selected.get("q") or "").strip()
        if query:
            if language_code == "az":
                label = f"Axtarış: {query}"
            elif language_code == "en":
                label = f"Search: {query}"
            else:
                label = _("Поиск: %(value)s") % {"value": query}
            chips.append({"label": label, "remove_url": remove_url("q")})

        category = str(selected.get("category") or "").strip()
        if category:
            cat_obj = Category.objects.filter(code=category).first()
            category_label = cat_obj.name_i18n(language_code) if cat_obj else category
            if language_code == "az":
                label = f"Kateqoriya: {category_label}"
            elif language_code == "en":
                label = f"Category: {category_label}"
            else:
                label = _("Категория: %(value)s") % {"value": category_label}
            chips.append(
                {
                    "label": label,
                    "compact_label": category_label,
                    # Снимая категорию, снимаем и подкатегорию: без родителя
                    # она не показывается в сайдбаре и осталась бы висеть
                    # невидимым фильтром.
                    "remove_url": remove_url("category", "subcategory"),
                }
            )

        subcategory = str(selected.get("subcategory") or "").strip()
        if subcategory:
            sub_obj = Subcategory.objects.filter(pk=subcategory).first() if subcategory.isdigit() else None
            subcategory_label = sub_obj.name_i18n(language_code) if sub_obj else subcategory
            if language_code == "az":
                label = f"Alt kateqoriya: {subcategory_label}"
            elif language_code == "en":
                label = f"Subcategory: {subcategory_label}"
            else:
                label = _("Подкатегория: %(value)s") % {"value": subcategory_label}
            chips.append(
                {
                    "label": label,
                    "compact_label": subcategory_label,
                    "remove_url": remove_url("subcategory"),
                }
            )

        district = str(selected.get("district") or "").strip()
        if district:
            from catalog.services.locations import get_all_districts_flat_choices

            district_choices = dict(get_all_districts_flat_choices(language_code))
            district_value = district_choices.get(district, _(district))
            if language_code == "az":
                label = district_value
            elif language_code == "en":
                label = f"District: {district_value}"
            else:
                label = _("Регион / район: %(value)s") % {"value": district_value}
            chips.append(
                {
                    "label": label,
                    "remove_url": remove_url("district"),
                }
            )

        metro = str(selected.get("metro") or "").strip()
        if metro:
            from catalog.services.locations import get_metro_translation

            metro_value = get_metro_translation(metro, language_code) or _(metro)
            if language_code == "az":
                label = metro_value
            elif language_code == "en":
                label = f"Metro: {metro_value}"
            else:
                label = _("Метро: %(value)s") % {"value": metro_value}
            chips.append(
                {
                    "label": label,
                    "remove_url": remove_url("metro"),
                }
            )

        min_rating = str(selected.get("min_rating") or "").strip()
        if min_rating:
            if language_code == "az":
                label = f"{min_rating}+ reytinq"
            elif language_code == "en":
                label = f"Rating {min_rating}+"
            else:
                label = _("Рейтинг от %(value)s") % {"value": min_rating}
            chips.append(
                {
                    "label": label,
                    "remove_url": remove_url("min_rating"),
                }
            )

        event_type = str(selected.get("event_type") or "").strip()
        if event_type and not force_new_only:
            if language_code == "az":
                event_label = "Müvəqqəti tədbirlər" if event_type == "temporary" else "Daimi məkanlar"
            elif language_code == "en":
                event_label = "Temporary events" if event_type == "temporary" else "Permanent places"
            else:
                event_label = _("Временные мероприятия") if event_type == "temporary" else _("Постоянные места")
            chips.append({"label": event_label, "remove_url": remove_url("event_type")})

        age_from = str(selected.get("age_from") or "").strip()
        age_to = str(selected.get("age_to") or "").strip()
        if (age_from or age_to) and not (age_from in {"", "0"} and age_to in {"", "18"}):
            if language_code == "az":
                age_label = f"{age_from or '0'}–{age_to or '18'} yaş"
                label = age_label
            elif language_code == "en":
                age_label = f"{age_from or '0'}–{age_to or '18'} years"
                label = f"Age: {age_label}"
            else:
                age_label = _("%(from)s–%(to)s лет") % {"from": age_from or "0", "to": age_to or "18"}
                label = _("Возраст: %(value)s") % {"value": age_label}
            chips.append({"label": label, "compact_label": age_label, "remove_url": remove_url("age", "age_from", "age_to")})

        price_from = str(selected.get("price_from") or "").strip()
        price_to = str(selected.get("price_to") or "").strip()
        if not force_new_only and (price_from or price_to):
            if price_to:
                price_label = f"{price_from or '0'}–{price_to} ₼"
            elif language_code == "az":
                price_label = f"{price_from} ₼-dən"
            elif language_code == "en":
                price_label = f"from {price_from} ₼"
            else:
                price_label = f"от {price_from} ₼"
            if language_code == "az":
                label = price_label
            elif language_code == "en":
                label = f"Price: {price_label}"
            else:
                label = _("Цена: %(value)s") % {"value": price_label}
            chips.append({"label": label, "compact_label": price_label, "remove_url": remove_url("price_from", "price_to", "price_max")})

        if force_new_only:
            days = str(selected.get("days") or "").strip()
            if days and days != "30":
                chips.append(
                    {
                        "label": _("За %(value)s дней") % {"value": days},
                        "remove_url": remove_url("days"),
                    }
                )
            if str(selected.get("with_photo") or "").strip() == "1":
                chips.append({"label": _("Только с фото"), "remove_url": remove_url("with_photo")})
            if str(selected.get("verified") or "").strip() == "1":
                chips.append({"label": _("Только проверенные"), "remove_url": remove_url("verified")})

        return chips

    def _build_event_type_url(self, *, selected: dict, force_new_only: bool, event_type: str) -> str:
        params = self._build_normalized_query_params(selected=selected, force_new_only=force_new_only)
        if event_type:
            params["event_type"] = event_type
        else:
            params.pop("event_type", None)

        query = urlencode(params)
        base_url = self._base_list_url(force_new_only=force_new_only)
        return f"{base_url}?{query}" if query else base_url

    def _build_popular_options(self, *, available, preferred: tuple[str, ...]) -> list[dict[str, str]]:
        available_by_value = {
            str(item.get("value") or "").strip(): item
            for item in available or []
            if str(item.get("value") or "").strip()
        }
        return [available_by_value[item] for item in preferred if item in available_by_value]

    def _build_list_analytics_events(self, *, selected: dict, results_total: int, force_new_only: bool) -> list[dict]:
        page_type = "catalog_new" if force_new_only else "catalog"
        events: list[dict] = []
        query = (selected.get("q") or "").strip()
        active_filters: list[str] = []

        for name in ("category", "subcategory", "district", "metro", "min_rating", "with_photo", "verified", "event_type"):
            value = selected.get(name)
            if value not in (None, "", "0"):
                active_filters.append(name)

        for name in ("age_from", "age_to", "price_from", "price_to"):
            value = str(selected.get(name) or "").strip()
            if value:
                active_filters.append(name)

        if force_new_only and str(selected.get("days") or "30").strip() != "30":
            active_filters.append("days")

        if query:
            events.append(
                {
                    "name": FunnelEvent.EVENT_CATALOG_SEARCH,
                    "params": {
                        "page_type": page_type,
                        "query_len": len(query),
                        "results_total": int(results_total),
                    },
                }
            )

        if active_filters:
            unique_filters = sorted(set(active_filters))
            events.append(
                {
                    "name": FunnelEvent.EVENT_CATALOG_FILTER,
                    "params": {
                        "page_type": page_type,
                        "filter_count": len(unique_filters),
                        "filter_names": ",".join(unique_filters),
                        "results_total": int(results_total),
                    },
                }
            )

        return events

    def _serialize_map_places(self, qs, *, language_code: str, filters=None) -> list[dict]:
        from catalog.services.map_payload import serialize_map_places
        return serialize_map_places(qs, language_code, filters=filters)

    def get_active_place_for_legacy_redirect(self, *, pk: int) -> Place:
        return get_object_or_404(published_place_queryset(Place.objects.all()), pk=pk)

    def get_active_place_with_gallery(self, *, pk: int | None = None,
                                     public_slug: str | None = None, language: str | None = None) -> Place:
        from catalog.services.place_urls import normalized_place_language
        lookup = {'pk': pk} if pk is not None else {
            'uses_slug_only_urls': True,
            f'public_slug_{normalized_place_language(language)}': public_slug or '',
        }
        return get_object_or_404(
            published_place_queryset(Place.objects.all()).select_related("category").prefetch_related(
                "gallery",
                "events",
                "schedule_days__intervals",
                "pricing_plan_records",
            ),
            **lookup,
        )

    @staticmethod
    def _review_prompt_chips(language: str | None = None) -> list[str]:
        """Short phrases the review composer appends to the textarea."""
        lang = (language or "az").split("-")[0].lower()
        chips = {
            "az": [
                "Uşaqların xoşuna gəldi",
                "Rahat çatmaq olur",
                "Təmiz və təhlükəsizdir",
                "Diqqətli personal",
                "Qiymət münasibdir",
            ],
            "en": [
                "Kids loved it",
                "Easy to reach",
                "Clean and safe",
                "Attentive staff",
                "Good value for money",
            ],
            "ru": [
                "Понравилось детям",
                "Удобно добираться",
                "Чисто и безопасно",
                "Внимательный персонал",
                "Цена оправдана",
            ],
        }
        return chips.get(lang, chips["az"])

    @staticmethod
    def _nearby_places(place, language_code: str, liked_ids, limit: int = 6) -> list:
        """Rank public map points, or use the category when the origin has no point."""
        from math import cos, radians
        from django.db.models import Case, F, FloatField, Value, When
        from django.db.models.functions import ASin, Coalesce, Cos, Least, Power, Radians, Sin, Sqrt
        from catalog.services.map_payload import map_identity
        from catalog.services.public_map_page import coordinate_queryset
        from catalog.services.public_presentation import prepare_cards

        base = public_place_queryset(Place.objects.exclude(pk=place.pk))
        origin = map_identity(place)
        if origin is None:
            if not place.category_id:
                return []
            ranked = base.filter(category_id=place.category_id).annotate(
                distance_km=Value(None, output_field=FloatField()),
            ).order_by(Coalesce("published_at", "created_at").desc(), "-pk")
        else:
            latitude, longitude = origin[1]
            lat, lng = F("km_map_lat"), F("km_map_lng")
            # Great-circle distance in km; rounding near antipodes can put the
            # haversine just above 1, outside the inverse sine's domain.
            haversine = (
                Power(Sin(Radians(lat - latitude) / 2.0), 2.0)
                + cos(radians(latitude)) * Cos(Radians(lat))
                * Power(Sin(Radians(lng - longitude) / 2.0), 2.0)
            )
            category_bonus = Case(When(category_id=place.category_id, then=Value(1.5)), default=Value(0.0))
            ranked = coordinate_queryset(base).annotate(
                distance_km=2.0 * 6371.0088 * ASin(Sqrt(Least(haversine, 1.0))),
            ).order_by(F("distance_km") - category_bonus, "distance_km", "pk")

        distances = cached(
            'nearby_places', (place.pk, origin, place.category_id, limit),
            lambda: dict(ranked.values_list("pk", "distance_km")[:limit]),
        )
        cards = prepare_cards(base.filter(pk__in=distances), language_code)
        by_pk = {card.pk: card for card in cards}
        suggestions = []
        for pk, km in distances.items():
            if pk not in by_pk:
                continue  # The card may have become hidden between the two queries.
            card = by_pk[pk]
            card.is_liked = pk in liked_ids
            card.nearby_km = round(km, 1) if km is not None else None
            suggestions.append(card)
        return suggestions

    @staticmethod
    def _build_review_histogram(reviews) -> list[dict[str, object]]:
        """Rating distribution for the reviews card, counted from the already
        loaded review list so the page keeps its current query count."""
        counters = {star: 0 for star in range(1, 6)}
        for review in reviews:
            if review.rating in counters:
                counters[review.rating] += 1
        peak = max(counters.values()) if counters else 0
        return [
            {
                "star": star,
                "count": counters[star],
                "percent": round(counters[star] * 100 / peak) if peak else 0,
            }
            for star in range(5, 0, -1)
        ]

    def build_detail_context(self, request: HttpRequest, *, place: Place, preview: bool = False) -> dict:
        new_preview = preview and getattr(place,'_editor_preview_new',False)
        liked_ids = liked_place_ids(request)
        place.is_liked = place.id in liked_ids
        if not preview:
            self.tracking_service.track_place_open_event(request=request, place=place)
        seo_payload = build_place_seo_payload(place, request, request.LANGUAGE_CODE)
        from catalog.services.place_review_submission import get_place_review_cooldown
        review_cooldown = get_place_review_cooldown(user=request.user, place=place)
        review_sort = normalize_review_sort(request.GET.get("review_sort"))
        place_reviews_qs = apply_review_sorting(public_review_queryset(place.reviews.none() if new_preview else place.reviews.all()), review_sort)
        place_reviews = mark_place_review_reactions(place_reviews_qs, request)
        if not preview:
            from catalog.services.public_review_replies import attach_public_review_replies
            attach_public_review_replies(place_reviews, kind="place", user=request.user)
        if not preview and place.rating_count != len(place_reviews):
            place.refresh_rating_stats()

        from catalog.services.public_presentation import present
        from catalog.services.features import (
            is_organizations_section_enabled,
            is_specialists_section_enabled,
        )
        if preview:
            from catalog.models import SiteSettings
            section_settings = SiteSettings.objects.order_by('pk').first() or SiteSettings()
            enabled_sections = {name: bool(getattr(section_settings,name+'_section_enabled')) for name in ('organizations','specialists','events')}
            presentation = present(place, request.LANGUAGE_CODE)
            activities = [present(a, request.LANGUAGE_CODE) for a in place._site_preview_activities]
        else:
            # Reuse the public batch loader: every offering shares one fresh
            # visibility, affiliation, taxonomy and tariff snapshot for this page.
            from catalog.services.public_presentation import prepare_cards
            prepared = prepare_cards([place], request.LANGUAGE_CODE)
            presentation = prepared[0]._card_presentation if prepared else present(place, request.LANGUAGE_CODE)
            activities = prepared[0]._card_activities if prepared else []
            enabled_sections = {'organizations':is_organizations_section_enabled(), 'specialists':is_specialists_section_enabled(), 'events':is_events_section_enabled()}

        place_specialists = []
        if enabled_sections['specialists'] and not new_preview:
            from catalog.models.specialist import SpecialistPracticeLocation
            from catalog.services.specialist_formats import format_q
            spec_locs = (
                SpecialistPracticeLocation.objects.filter(
                    format_q("office", prefix="specialist__"),
                    place=place,
                    is_active=True,
                    specialist__status="published",
                    specialist__is_active=True,
                )
                .select_related("specialist")
                .prefetch_related("specialist__specializations")
                .order_by("-is_primary", "specialist__name")
            )
            for loc in spec_locs:
                spec = loc.specialist
                specs_labels = [s.name_i18n(request.LANGUAGE_CODE) for s in spec.specializations.all()[:2]]
                place_specialists.append({
                    "specialist": spec,
                    "name": spec.name,
                    "slug": spec.slug,
                    "url": spec.get_absolute_url(),
                    "photo": responsive_image(spec.photo, portrait=True)['preview'] or None,
                    "specializations": specs_labels,
                    "schedule": loc.schedule,
                    "price": loc.price_per_session or spec.price_from,
                    "phone": loc.phone or spec.phone,
                })

        place_events = []
        if enabled_sections['events'] and not new_preview:
            from catalog.services.event_sessions import group_sessions, paginate_session_groups

            now = timezone.now()
            events_qs = place.events.filter(
                status="published",
                deleted_at__isnull=True,
                occurrence_state="scheduled",
                end_datetime__gte=now,
            ).order_by("start_datetime", "pk")
            _, events, _, _ = paginate_session_groups(events_qs, 1, per_page=6)
            for group in group_sessions(events, now=now):
                ev = group['event']
                place_events.append({
                    "event": ev,
                    "group": group,
                    "name": ev.name_i18n(request.LANGUAGE_CODE),
                    "url": ev.get_absolute_url(),
                    "start_datetime": ev.start_datetime,
                    "end_datetime": ev.end_datetime,
                    "price": ev.price_display,
                    "age": ev.age_display,
                    "photo": responsive_image(ev.photo)['preview'] or None,
                })

        nearby_places = [] if preview else self._nearby_places(place, request.LANGUAGE_CODE, liked_ids)

        return {
            "presentation": presentation,
            "activities": activities,
            "nearby_places": nearby_places,
            "place_specialists": place_specialists,
            "place_events": place_events,
            "organizations_section_enabled": enabled_sections['organizations'],
            "specialists_section_enabled": enabled_sections['specialists'],
            "events_section_enabled": enabled_sections['events'],
            "place": place,
            "language": request.LANGUAGE_CODE,
            "google_maps_api_key": getattr(settings, "GOOGLE_MAPS_API_KEY", ""),
            "seo_title": seo_payload["title"],
            "meta_description": seo_payload["description"][:160],
            "seo_image_url": seo_payload["first_image_url"],
            "place_schema_json": seo_payload["schema_json"],
            "place_breadcrumb_schema_json": seo_payload["breadcrumb_schema_json"],
            "place_breadcrumb_items": seo_payload["breadcrumb_items"],
            "map_embed_url": seo_payload["map_embed_url"],
            "map_open_url": seo_payload["map_open_url"],
            "place_reviews": place_reviews,
            "reviews_count": len(place_reviews),
            "review_histogram": self._build_review_histogram(place_reviews),
            "review_cooldown": review_cooldown,
            "review_prompt_chips": self._review_prompt_chips(request.LANGUAGE_CODE),
            "review_sort": review_sort,
            "review_sort_choices": REVIEW_SORT_CHOICES,
            "catalog_return_url": reverse("place_list"),
            "analytics_events": [] if preview else [
                {
                    "name": FunnelEvent.EVENT_PLACE_VIEW,
                    "params": {
                        "page_type": "place_detail",
                        "place_id": place.id,
                        "place_category": place.category_code,
                        "has_phone": bool(place.phone1),
                        "has_instagram": bool(place.instagram),
                        "has_coordinates": bool(place.has_coordinates),
                    },
                }
            ],
        }
