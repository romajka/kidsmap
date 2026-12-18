from datetime import date
from types import SimpleNamespace
from urllib.parse import urlsplit

from django.conf import settings
from django.contrib.sitemaps import Sitemap
from django.urls import reverse
from django.utils.timezone import localdate

from .models import Activity, Organization, CatalogContentSettings, GuideCollection, Place, Specialist
from .services.public_languages import available_languages, public_activities_with_languages
from .services.public_presentation import public_url
from .services.content_quality import public_place_queryset
from .services.features import is_events_section_enabled, is_specialists_section_enabled, is_organizations_section_enabled, is_organizations_directory_listed
from .services.seo_landing_visibility import build_seo_landing_visibility


class LocalizedSitemap(Sitemap):
    """Generate one sitemap entry per configured language with hreflang links."""

    i18n = True
    alternates = True
    x_default = True

    def get_urls(self, page=1, site=None, protocol=None):
        public_base_url = (getattr(settings, "PUBLIC_BASE_URL", "") or "").strip().rstrip("/")
        if public_base_url:
            parsed = urlsplit(public_base_url)
            site = SimpleNamespace(domain=parsed.netloc)
            protocol = parsed.scheme
        # Django asks for the same location in each entry and its alternates.
        self._localized_paths = {}
        try:
            return super().get_urls(page=page, site=site, protocol=protocol)
        finally:
            del self._localized_paths

    def _location(self, item, force_lang_code=None):
        record, language = item
        key = (id(record), force_lang_code or language)
        if key not in self._localized_paths:
            self._localized_paths[key] = super()._location(item, force_lang_code)
        return self._localized_paths[key]


class StaticViewSitemap(LocalizedSitemap):
    """Static pages that should be indexed by search engines."""

    def items(self):
        items = [
            "home",
            "place_list",
            "site_reviews",
            "about",
            "faq_page",
            "contacts",
            "add_place",
            "privacy",
            "terms",
            "review_rules",
            "listing_rules",
        ]
        if is_organizations_directory_listed():
            items.append("organization_list")
        if is_events_section_enabled():
            items.append("events_landing")
        if is_specialists_section_enabled():
            items.append("specialist_list")
            items.append("specialist_landing")
        return items

    def location(self, item):
        return reverse(item)


class ParentGuideSitemap(LocalizedSitemap):
    """Complete editorial answers remain discoverable with an empty catalog."""

    HUB = "__hub__"

    def items(self):
        from .parent_guide_content import GUIDE_PAGES
        published = GuideCollection.objects.filter(is_published=True).only(
            'slug_az', 'slug_ru', 'slug_en', 'is_published', 'updated_at',
        )
        guides = [*(slug for slug in GUIDE_PAGES if slug != 'play-centers'), *published]
        self._hub_updated = max((self.lastmod(guide) for guide in guides), default=None)
        return [self.HUB, *guides] if guides else []

    def location(self, item):
        if item == self.HUB:
            return reverse('parent_guide_index')
        if isinstance(item, GuideCollection):
            return item.get_absolute_url()
        return reverse('parent_guide', kwargs={'slug': item})

    def get_languages_for_item(self, item):
        from .parent_guide_content import GUIDE_PAGES
        if item == self.HUB or isinstance(item, GuideCollection):
            return [code for code, _label in settings.LANGUAGES]
        return list(GUIDE_PAGES[item]['translations'])

    def lastmod(self, item):
        from .parent_guide_content import GUIDE_PAGES
        if item == self.HUB:
            return self._hub_updated
        if isinstance(item, GuideCollection):
            return localdate(item.updated_at)
        return date.fromisoformat(GUIDE_PAGES[item]['updated'])


class _LanguageSnapshotSitemap(LocalizedSitemap):
    """Reuse language checks within this response, including hreflang alternates."""

    def get_urls(self, page=1, site=None, protocol=None):
        self._language_cache = {}
        try:
            return super().get_urls(page=page, site=site, protocol=protocol)
        finally:
            del self._language_cache

    def get_languages_for_item(self, item):
        cache = getattr(self, '_language_cache', None)
        if cache is None:
            return available_languages(item)
        if item.pk not in cache:
            cache[item.pk] = available_languages(item)
        return cache[item.pk]


class PlaceSitemap(_LanguageSnapshotSitemap):
    """Published places that pass public quality checks."""

    def items(self):
        return public_place_queryset(Place.objects.all()).only(
            "updated_at", "uses_slug_only_urls", "slug", "slug_az", "slug_ru", "slug_en",
            "public_slug_az", "public_slug_ru", "public_slug_en",
            "name", "name_az", "name_ru", "name_en",
            "description_az", "description_ru", "description_en",
        ).order_by("-updated_at")

    def lastmod(self, obj):
        return obj.updated_at


class OrganizationSitemap(_LanguageSnapshotSitemap):
    def items(self):
        if not is_organizations_section_enabled():
            return Organization.objects.none()
        return Organization.objects.filter(status='published', approved_at__isnull=False,
                                           archived_at__isnull=True).order_by('pk')

    def location(self, item):
        return public_url(item)


class ActivitySitemap(OrganizationSitemap):
    def items(self):
        rows, self._language_cache = public_activities_with_languages()
        return rows


class SeoLandingSitemap(LocalizedSitemap):
    """SEO landing pages that meet the minimum indexable threshold."""

    def items(self):
        visibility = build_seo_landing_visibility(CatalogContentSettings.get_solo())
        default_language = (settings.LANGUAGE_CODE or "az").split("-", 1)[0]
        return [
            slug
            for slug in visibility.pages(default_language)
            if slug in visibility.indexable_slugs
        ]

    def location(self, item):
        return reverse("seo_landing", kwargs={"seo_slug": item})

    # A global settings edit does not date changes in each filtered result set.
    # Omit lastmod until we can track meaningful edits for this specific page.


class SpecialistSitemap(LocalizedSitemap):
    """Published specialists."""

    def items(self):
        if not is_specialists_section_enabled():
            return Specialist.objects.none()
        return Specialist.objects.filter(status=Specialist.STATUS_PUBLISHED, is_active=True).order_by("-updated_at")

    def lastmod(self, obj):
        return obj.updated_at


class SpecialistCollectionSitemap(LocalizedSitemap):
    def items(self):
        if not is_specialists_section_enabled():
            return []
        from .services.specialist_collections import indexable_specialist_collections
        collections, _tutor_count = indexable_specialist_collections()
        return collections

    def location(self, item):
        return item.path()


class EventCollectionSitemap(LocalizedSitemap):
    """Afisha collections with enough events to be useful (others are noindex)."""

    def items(self):
        if not is_events_section_enabled():
            return []
        from catalog.services.event_collections import category_rows, indexable_collections
        self._categories = category_rows()
        return [(collection, last) for collection, _count, last in indexable_collections()]

    def location(self, item):
        from django.utils.translation import get_language
        return item[0].path(get_language(), getattr(self, "_categories", None))

    def lastmod(self, item):
        return item[1]


class EventSitemap(LocalizedSitemap):
    """Use the live discovery feed. Archive and cancellation pages keep their own URLs."""

    def items(self):
        from catalog.services.event_queries import query_public_events
        return query_public_events().order_by("pk")

    def lastmod(self, obj):
        return obj.updated_at
