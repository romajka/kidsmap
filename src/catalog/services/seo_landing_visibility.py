from __future__ import annotations

from dataclasses import dataclass
from types import SimpleNamespace
from urllib.parse import parse_qs

from django.conf import settings
from django.db.models import Count, Q, Subquery

from catalog.models import CatalogContentSettings, Place
from catalog.services.catalog_search import matching_groups, place_audience_q, text_q
from catalog.services.content_quality import public_place_queryset
from catalog.services.catalog_aggregate_scope import aggregate_places
from catalog.services.filtering import PlaceListFilters


SEO_LANDING_MIN_PUBLIC_PLACES = 5


@dataclass(frozen=True, slots=True)
class SeoLandingVisibility:
    pages_by_language: dict[str, dict[str, dict]]
    indexable_slugs: frozenset[str]

    def pages(self, language_code: str, *, indexable_only: bool = False) -> dict[str, dict]:
        language_code = (language_code or settings.LANGUAGE_CODE or "az").split("-", 1)[0]
        pages = self.pages_by_language.get(language_code, {})
        if not indexable_only:
            return pages
        return {slug: page for slug, page in pages.items() if slug in self.indexable_slugs}


def _query_params(catalog_query: str) -> dict[str, str]:
    parsed = parse_qs((catalog_query or "").lstrip("?"), keep_blank_values=False)
    return {key: values[-1] for key, values in parsed.items() if values}


def _place_list_filters(params: dict[str, str]) -> PlaceListFilters:
    return PlaceListFilters.from_request(SimpleNamespace(GET=params))


def seo_landing_place_queryset(catalog_query: str):
    """Return the exact public queryset represented by an SEO landing query."""

    params = _query_params(catalog_query)
    public_places = public_place_queryset(Place.objects.all())
    return _place_list_filters(params).apply(public_places)


def _matching_counts(catalog_queries: set[str]) -> dict[str, int]:
    if not catalog_queries:
        return {}

    public_places = aggregate_places().order_by().values("pk")
    aliases = {query: f"landing_{index}" for index, query in enumerate(sorted(catalog_queries))}
    fields = {}
    needs_venue_match = False
    for query, alias in aliases.items():
        params = _query_params(query)
        filters = _place_list_filters(params)
        keys = set(params) - {"district"}
        if keys <= {"category"} or keys == {"q"}:
            condition = Q()
            if filters.category:
                # Use the same two paths as catalog search. A venue offering
                # multiple matching groups still counts as one public place.
                needs_venue_match = True
                groups = matching_groups(filters).order_by().values("activity__place_id")
                condition = Q(venue_matches=True, category_id=filters.category) | Q(pk__in=Subquery(groups))
            elif filters.query:
                # The outer text match already includes the venue and its
                # organization. Only search activity and group names again.
                names = matching_groups(filters, include_place_text=False).order_by().values("activity__place_id")
                condition = text_q(filters.query) | Q(pk__in=Subquery(names))
            if filters.district:
                if filters.district.lower() == "baku":
                    condition &= Q(district__iexact="baku") | Q(district__startswith="baku_")
                else:
                    condition &= Q(district__iexact=filters.district)
        else:
            # The outer aggregate already restricts membership to public places.
            matching_ids = filters.apply(Place.objects.all()).order_by().values("pk")
            condition = Q(pk__in=Subquery(matching_ids))
        fields[alias] = Count("pk", filter=condition, distinct=True)

    if needs_venue_match:
        # Compute eligibility once per venue, independently of the number of
        # categories. Keep it in the inner SELECT even for a cached set of IDs.
        public_places = public_places.annotate(venue_matches=place_audience_q(PlaceListFilters())).distinct()
    counts = public_places.aggregate(**fields)
    return {query: counts[alias] for query, alias in aliases.items()}


def build_seo_landing_visibility(
    catalog_settings: CatalogContentSettings,
) -> SeoLandingVisibility:
    language_codes = tuple(code.split("-", 1)[0] for code, _label in settings.LANGUAGES)
    raw_pages_by_language = {
        language_code: catalog_settings.seo_pages(language_code)
        for language_code in language_codes
    }
    catalog_queries = {
        str(page.get("catalog_query") or "")
        for pages in raw_pages_by_language.values()
        for page in pages.values()
    }
    counts = _matching_counts(catalog_queries)

    common_slugs = (
        set.intersection(*(set(pages) for pages in raw_pages_by_language.values()))
        if raw_pages_by_language
        else set()
    )
    indexable_slugs = {
        slug
        for slug in common_slugs
        if all(
            counts.get(
                str(
                    raw_pages_by_language[language_code][slug].get("catalog_query")
                    or ""
                ),
                0,
            )
            >= SEO_LANDING_MIN_PUBLIC_PLACES
            for language_code in language_codes
        )
    }

    pages_by_language: dict[str, dict[str, dict]] = {}
    for language_code, pages in raw_pages_by_language.items():
        pages_by_language[language_code] = {}
        for slug, raw_page in pages.items():
            page = dict(raw_page)
            catalog_query = str(page.get("catalog_query") or "")
            page["matching_count"] = counts.get(catalog_query, 0)
            page["is_indexable"] = slug in indexable_slugs
            pages_by_language[language_code][slug] = page

    return SeoLandingVisibility(
        pages_by_language=pages_by_language,
        indexable_slugs=frozenset(indexable_slugs),
    )
