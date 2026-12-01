"""Rules for query strings on public URLs.

List/search pages own query parameters. The homepage accepts campaign tags on
entry, and ``next`` belongs exclusively to the authentication flow.
"""

from urllib.parse import urlsplit

from django.conf import settings
from django.urls import Resolver404, resolve


HOME_CAMPAIGN_QUERY_PARAMS = frozenset({
    "utm_source", "utm_medium", "utm_campaign", "utm_id", "utm_content", "utm_term",
    "utm_source_platform", "utm_creative_format", "utm_marketing_tactic",
    "gclid", "dclid", "gclsrc", "gbraid", "wbraid", "gad_source", "gad_campaignid",
})


PUBLIC_QUERY_PARAMS = {
    "contacts": {"review_kind", "target", "reply"},
    "specialist_document_preview": {"page"},
    "specialist_document_page": {"thumb"},
    "organization_list": {"q", "district", "page"},
    "place_list": {
        "q", "category", "subcategory", "district", "metro", "min_rating", "event_type",
        "age", "age_from", "age_to", "price_from", "price_to", "sort", "page",
    },
    "place_new": {"q", "category", "subcategory", "district", "metro", "age", "age_from", "age_to", "min_rating", "days", "with_photo", "page"},
    "events_landing": {
        "q", "category", "district", "date_filter", "age", "age_from", "age_to", "free", "sort", "page",
        "view", "month", "date", "date_from", "date_to", "format", "when", "lang",
    },
    "event_collection": {"page"},
    "specialist_collection": {"page"},
    # Old /events/?… links keep their filters through the redirect.
    "legacy_afisha_redirect": {
        "q", "category", "district", "date_filter", "age", "age_from", "age_to", "free", "sort", "page",
        "view", "month", "date", "date_from", "date_to", "format", "when", "lang",
    },
    "specialist_list": {
        "q", "specialization", "subject", "format", "region", "district", "metro", "age", "age_from", "age_to",
        "price_from", "price_to", "sort", "language", "min_rating", "page",
    },
    "site_reviews": {"sort", "page"},
    "place_reviews": {"sort", "page"},
    "owner_place_create": {"type", "draft_session"},
    "owner_event_create": {"draft_session"},
    "owner_place_edit": {"draft_session"},
}


def public_origin() -> str:
    """Return the configured canonical public origin, without a trailing slash."""
    return (getattr(settings, "PUBLIC_BASE_URL", "") or "").strip().rstrip("/")


def public_hostname() -> str:
    """Return the canonical public hostname when a production origin is configured."""
    return (urlsplit(public_origin()).hostname or "").lower()


def build_public_absolute_uri(request, url: str) -> str:
    """Build public URLs from one stable origin in production and the request locally."""
    if not url:
        return ""
    if url.startswith(("http://", "https://")):
        return url

    origin = public_origin()
    if origin:
        path = url if url.startswith("/") else f"/{url}"
        return f"{origin}{path}"
    return request.build_absolute_uri(url)


def resolve_url_name(path: str) -> str:
    try:
        return resolve(path).url_name or ""
    except Resolver404:
        return ""


def canonical_public_path(path: str) -> str:
    """Remove the legacy prefix of the default language before resolving a URL."""
    default_language = (settings.LANGUAGE_CODE or "az").split("-", 1)[0]
    prefix = f"/{default_language}"
    if path == prefix:
        return "/"
    if path.startswith(f"{prefix}/"):
        return path[len(prefix):]
    return path


def filtered_query_string_for_path(path: str, params, *, include_home_campaign: bool = False) -> str:
    """Filter route parameters, preserving campaign tags only on homepage entry."""
    route = resolve_url_name(canonical_public_path(path))
    allowed = PUBLIC_QUERY_PARAMS.get(route, set())
    if include_home_campaign and route == "home":
        allowed = allowed | HOME_CAMPAIGN_QUERY_PARAMS
    if not allowed:
        return ""

    clean_params = params.copy()
    for key in list(clean_params.keys()):
        if key not in allowed:
            del clean_params[key]
    if route == "place_list":
        # Only unambiguous defaults are redundant. Keep invalid/repeated values
        # for the paginator's existing fallback and noindex handling.
        for key, default in (("page", "1"), ("sort", "new")):
            if clean_params.getlist(key) == [default]:
                del clean_params[key]
    return clean_params.urlencode()


def filtered_query_string(request) -> str:
    """Return only query parameters owned by the current list/search page."""
    return filtered_query_string_for_path(request.path_info, request.GET)


def entity_public_url(entity, language=None):
    """Public details share the resolver's locale-aware URL contract."""
    from catalog.services.public_presentation import public_url
    return public_url(entity, language)
