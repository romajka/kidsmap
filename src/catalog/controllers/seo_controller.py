from __future__ import annotations

from dataclasses import dataclass

from django.http import Http404
from django.utils.translation import npgettext, override

from catalog.interfaces.repositories import ISettingsRepository
from catalog.repositories.django_repositories import DjangoSettingsRepository
from catalog.services.seo import (
    DEFAULT_ROBOTS_CONTENT,
    build_branded_seo_title,
    build_seo_landing_schema_payload,
)
from catalog.services.seo_landing_visibility import build_seo_landing_visibility, seo_landing_place_queryset
from catalog.collection_picks import COLLECTION_PICKS
from catalog.content_data import BAKU_SEO_LANDING_SLUGS
from catalog.services.public_languages import available_languages
from catalog.services.public_presentation import translated
from catalog.services.responsive_images import responsive_image
from catalog.services.place_urls import place_path_for_language
from catalog.services.seo_landing_aggregates import build_judo_landing_aggregates


@dataclass(slots=True)
class SeoController:
    settings_repository: ISettingsRepository

    @classmethod
    def build_default(cls) -> "SeoController":
        return cls(settings_repository=DjangoSettingsRepository())

    def build_landing_context(self, *, request, seo_slug: str) -> dict:
        language_code = (getattr(request, "LANGUAGE_CODE", "") or "az").split("-")[0]
        visibility = build_seo_landing_visibility(
            self.settings_repository.get_catalog_settings()
        )
        seo_pages = visibility.pages(language_code)
        page = seo_pages.get(seo_slug)
        if not page:
            raise Http404("SEO page not found")

        schema_payload = build_seo_landing_schema_payload(request, page)
        aggregate_data = build_judo_landing_aggregates(
            seo_slug=seo_slug,
            page=page,
            language_code=language_code,
        )
        # Use exactly the public catalog filter advertised by this landing.
        # Bound presentation work even when a collection has hundreds of places.
        matching = seo_landing_place_queryset(page["catalog_query"])
        candidates = matching.exclude(
            photo="", cover_photo=""
        ).order_by("pk")[:24]
        featured = []
        # The fresh, public queryset already enforces visibility. Only resolve
        # the poster fields used here, without loading offers, prices or contacts.
        for place in candidates:
            image = responsive_image(place.public_image_file)["src"]
            if not image:
                continue
            name, name_language = translated(place, "name", language_code)
            featured.append({
                "id": place.pk, "name": name, "name_language": name_language,
                "url": place_path_for_language(place, language_code), "image_url": image,
            })
            if len(featured) == 3:
                break
        return {
            "seo_featured_places": featured,
            "seo_more_places": self._editorial_links(seo_slug, matching, language_code, featured),
            "seo_page": page,
            "seo_pages": visibility.pages(language_code, indexable_only=True),
            "seo_title": build_branded_seo_title(page["title"]),
            "meta_description": page["meta_description"],
            "seo_robots_content": (
                DEFAULT_ROBOTS_CONTENT if page["is_indexable"] else "noindex,follow"
            ),
            "seo_matching_count_label": self._matching_count_label(
                language_code=language_code,
                count=page["matching_count"],
            ),
            "seo_aggregate": aggregate_data,
            "breadcrumb_schema_json": schema_payload["breadcrumb_schema_json"],
            "seo_breadcrumb_items": schema_payload["breadcrumb_items"],
            "faq_schema_json": schema_payload["faq_schema_json"],
        }

    @staticmethod
    def _editorial_links(slug, matching, language, featured):
        picks = COLLECTION_PICKS.get("kruzhki-v-baku" if slug in BAKU_SEO_LANDING_SLUGS else slug, ())
        if not picks:
            return []
        # A reserved slug can outlive publication or move outside the selected area.
        venues = matching.filter(uses_slug_only_urls=True, public_slug_az__in=picks).exclude(
            pk__in=[card["id"] for card in featured]
        ).order_by("pk")
        return [
            {"name": translated(place, "name", language)[0],
             "url": place_path_for_language(place, language),
             "district": place.district_i18n(language)}
            for place in venues if language in available_languages(place)
        ]

    @staticmethod
    def _matching_count_label(*, language_code: str, count: int) -> str:
        count = int(count)
        with override(language_code if language_code in ("az", "ru", "en") else "ru"):
            return npgettext(
                "SEO landing result count",
                "Найдена %(count)s карточка",
                "Найдено %(count)s карточек",
                count,
            ) % {"count": count}
