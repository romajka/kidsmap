from django.contrib import admin
from django.urls import path, include, re_path
from django.conf.urls.i18n import i18n_patterns
from django.conf import settings
from django.conf.urls.static import static
from django.views.generic.base import RedirectView

from catalog.sitemaps import StaticViewSitemap, PlaceSitemap, SeoLandingSitemap, SpecialistSitemap, OrganizationSitemap, ActivitySitemap, EventSitemap
from catalog.sitemaps import EventCollectionSitemap, ParentGuideSitemap, SpecialistCollectionSitemap
from catalog.views import admin_add_choice, place_pricing_api, catalog_search_suggestions
from catalog.google_auth import google_login, google_callback
from config.llms import llms_txt
from config.views import (
    admin_login_with_default_next,
    healthz,
    indexnow_key_file,
    public_sitemap,
    redirect_legacy_default_language_prefix,
    robots_txt,
    serve_media_file,
    sitemap_xsl,
)

sitemaps = {
    "static": StaticViewSitemap,
    "parent_guides": ParentGuideSitemap,
    "places": PlaceSitemap,
    "organizations": OrganizationSitemap,
    "activities": ActivitySitemap,
    "seo": SeoLandingSitemap,
    "specialists": SpecialistSitemap,
    "specialist_collections": SpecialistCollectionSitemap,
    "events": EventSitemap,
    "event_collections": EventCollectionSitemap,
}

# Keep the submitted /sitemap.xml URL set intact for GSC history and existing
# consumers. Each optional reporting file uses the same generators.
sitemap_sections = {
    "places": ("places",),
    "events": ("events", "event_collections"),
    "collections": ("parent_guides", "seo", "specialist_collections"),
    "directory": ("static", "organizations", "activities", "specialists"),
}

handler404 = "config.views.public_not_found"

# Before admin.site.urls is built: every admin sign-in returns to the admin.
admin.site.login = admin_login_with_default_next(admin.site.login)

def collection_preview(request, pk):
    from catalog.controllers.collection_pages import collection_preview as render_preview
    return render_preview(request, pk)


urlpatterns = [
    path("auth/google/", google_login, name="google_login"),
    path("auth/google/callback/", google_callback, name="google_callback"),
    path("api/v1/places/<slug:slug>/pricing/", place_pricing_api, name="place_pricing_api"),
    path("api/catalog/suggestions/", catalog_search_suggestions, name="catalog_search_suggestions"),
    path("favicon.ico", RedirectView.as_view(url="/static/img/kidsmap-icon-180.png", permanent=False)),
    path("i18n/", include("django.conf.urls.i18n")),  # set_language endpoint
    path("sitemap.xml", public_sitemap, {"sitemaps": sitemaps}, name="django.contrib.sitemaps.views.sitemap"),
    *[
        path(f"sitemap-{section}.xml", public_sitemap,
             {"sitemaps": {key: sitemaps[key] for key in keys}},
             name=f"sitemap-{section}")
        for section, keys in sitemap_sections.items()
    ],
    path("sitemap.xsl", sitemap_xsl, name="sitemap_xsl"),
    path("robots.txt", robots_txt, name="robots_txt"),
    path("llms.txt", llms_txt, name="llms_txt"),
    path("healthz", healthz, name="healthz"),
    re_path(
        r"^(?P<key>[A-Za-z0-9-]{8,128})\.txt$",
        indexnow_key_file,
        name="indexnow_key_file",
    ),
    path("admin/add-choice/", admin_add_choice),
    path("admin/editor/", include("catalog.admin_editor_urls", namespace="admin_editor")),
    path("admin/moderation/appeals/", include(("moderation_appeals.staff_urls", "default_appeals"))),
    *i18n_patterns(
        path("admin/collections/<int:pk>/preview/", collection_preview, name="collection_preview"),
        prefix_default_language=False,
    ),
    path("admin/", admin.site.urls),
    re_path(
        rf"^{(settings.LANGUAGE_CODE or 'az').split('-')[0]}(?:/(?P<path>.*))?$",
        redirect_legacy_default_language_prefix,
        name="legacy_default_language_redirect",
    ),
]

urlpatterns += i18n_patterns(
    path("admin/moderation/appeals/", include("moderation_appeals.staff_urls")),
    path("admin/add-choice/", admin_add_choice, name="admin_add_choice"),
    path(
        "admin/",
        include((admin.site.get_urls(), "localized_admin"), namespace="localized_admin"),
    ),
    path("", include("catalog.urls")),
    prefix_default_language=False,
)

if settings.DEBUG or getattr(settings, "SERVE_MEDIA_FILES", False):
    media_path = settings.MEDIA_URL.lstrip("/")
    urlpatterns += [
        re_path(
            rf"^{media_path}(?P<path>.*)$",
            serve_media_file,
        )
    ]
