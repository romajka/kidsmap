from gzip import decompress
from pathlib import Path

from django.core.files.base import ContentFile
from rcssmin import cssmin
from whitenoise.compress import Compressor
from whitenoise.storage import CompressedManifestStaticFilesStorage

from config.public_scripts import PublicBundleFinder


LISTING_CARD_TOKENS = "components/listing_card_tokens.css"
AFISHA_CARD_STYLES = (LISTING_CARD_TOKENS, "pages/afisha_shared.css")
AFISHA_BASE_STYLES = ("components/event_visuals.css", "components/event_controls.css", *AFISHA_CARD_STYLES)
AFISHA_CARD_VARIANTS = "pages/afisha_card_variants.css"
FILTER_MENU_STYLES = "components/km_filter_menus.css"
FILTER_CONTROL_STYLES = ("components/km_filter_widgets.css", "components/km_native_fields.css")
FILTER_RANGE_STYLES = "components/km_range_controls.css"
CATALOG_RATING_STYLES = "components/catalog_rating_pills.css"
PHONE_GROUP_STYLES = "components/phone_reveal_group.css"
PHONE_COMPACT_STYLES = ("components/phone_reveal_base.css", "components/phone_reveal_card.css")
PHONE_STYLES = (*PHONE_COMPACT_STYLES, PHONE_GROUP_STYLES)
GOOGLE_MARKER_STYLES = "components/google_map_markers.css"
GOOGLE_MAP_STYLES = (GOOGLE_MARKER_STYLES, "components/google_map_popup.css")
INTERACTIVE_MAP_STYLES = (
    "components/leaflet_public_markers.css", *GOOGLE_MAP_STYLES, "components/google_map_chooser.css",
)
GOOGLE_POPUP_STYLES = "components/google_info_window.css"
LEAFLET_POPUP_STYLES = "components/leaflet_popup.css"
SUGGESTION_MOTION = "components/search_suggestion_motion.css"
FAQ_HERO_BADGE = "components/faq_hero_badge.css"
REVIEW_FEEDBACK_STYLES = ("components/flash_messages.css", "components/review_submission_notice.css")
REVIEW_REACTIONS = "components/review_reactions.css"
CATALOG_BASE_STYLES = ("pages/catalog_shared_base.css", "pages/catalog_list_base.css")
CATALOG_NEWEST_BASE = (
    "pages/catalog_shared_base.css", "pages/catalog_newest_layout.css", "pages/catalog_shared_empty.css",
)
CATALOG_EMPTY_STYLES = ("pages/catalog_shared_empty.css", "pages/catalog_list_empty.css")
CATALOG_CARD_STYLES = ("pages/catalog_shared_cards.css", "pages/catalog_list_cards.css")
CATALOG_PRESENTATION = ("pages/catalog_polish.css", "pages/catalog_layout.css")
CATALOG_CARD_LAYOUT = "pages/catalog_list_card_layout.css"
CATALOG_CARD_PRESENTATION = (
    "pages/catalog_list_card_summary.css", CATALOG_CARD_LAYOUT, "pages/catalog_list_place_cards.css",
)
HOME_LAYOUT_STYLES = ("pages/home_redesign.css", "pages/home_search.css", "pages/home_layout.css")
HOME_PRESENTATION_STYLES = ("components/mappy_home.css", "pages/home_refresh.css")
HOME_HERO_STYLES = ("pages/home_hero_stage.css", "pages/home_hero_stack.css")
PHOTO_VIEWER_CONTROLS = "components/photo_viewer_controls.css"
PHOTO_STACK_VIEWER_STYLES = ("components/photo_stack_viewer.css", PHOTO_VIEWER_CONTROLS)
SPECIALIST_BASE = "pages/specialists_base.css"
SPECIALIST_DISCOVERY = "pages/specialist_discovery.css"
SPECIALIST_TOKENS = "components/specialist_visual_tokens.css"
SPECIALIST_MOTION = "components/specialist_motion.css"
SPECIALIST_PROFILE_STYLES = (
    SPECIALIST_TOKENS, "pages/specialist_profile_refresh.css", SPECIALIST_MOTION,
    "pages/specialist_profile_portrait.css", PHOTO_VIEWER_CONTROLS,
)


ACCOUNT_PAGE_FRAME = "pages/account_page_frame.css"
ACCOUNT_PROFILE_COMMON = "pages/account_profile_common.css"
ACCOUNT_PROFILE_DETAILS = "pages/account_profile_details.css"
PUBLIC_THEME_STYLES = ("tokens.css", "components/icons.css")
AUTH_NAVIGATION_STYLES = "components/auth_navigation.css"
PUBLIC_BACKGROUND = "bg_admin_background.css"


class PublicStyleFinder(PublicBundleFinder):
    source_dir = "css"
    separator = b"\n"
    bundles = {
        "css/public_theme.css": (*PUBLIC_THEME_STYLES, "icon_font.css", AUTH_NAVIGATION_STYLES),
        "css/public_theme_home.css": (*PUBLIC_THEME_STYLES, "icon_font_home.css", AUTH_NAVIGATION_STYLES),
        "css/public_theme_guides.css": (*PUBLIC_THEME_STYLES, "icon_font_guides.css", AUTH_NAVIGATION_STYLES),
        "css/public_theme_events.css": (*PUBLIC_THEME_STYLES, "icon_font_events.css", AUTH_NAVIGATION_STYLES),
        "css/public_theme_subset.css": (*PUBLIC_THEME_STYLES, "icon_font_subset.css", AUTH_NAVIGATION_STYLES),
        "css/public_base.css": ("core.css", "site.css"),
        "css/pages/legacy_owner.css": ("pages/legacy_owner_pages.css", "components/owner_map_picker.css"),
        "css/pages/owner_place_form.css": (
            "components/kidsmap_schedule_editor.css", "pages/permanent_place_wizard.css",
            "pages/owner_place_continuous.css", "components/kidsmap_pricing_editor.css",
        ),
        "css/public_shell.css": (
            "pages/doodle_background.css", "motion.css", "components/motion_budget.css",
            "components/header.css",
        ),
        "css/components/header_drawer_guest.css": (
            "components/header_drawer.css", "components/header_drawer_guest_card.css",
        ),
        "css/components/header_drawer_account.css": (
            "components/header_drawer.css", "components/header_drawer_account_card.css",
        ),
        "css/components/auth_forms_bundle.css": (
            "components/auth_entry_fields.css", "pages/auth_layout.css", "components/auth_forms.css",
        ),
        "css/pages/auth_verify_bundle.css": ("pages/auth_layout.css", "pages/verify_email.css"),
        "css/pages/faq_bundle.css": (FAQ_HERO_BADGE, "pages/faq.css"),
        "css/pages/contacts_bundle.css": (FAQ_HERO_BADGE, "pages/contacts.css"),
        "css/pages/review_rules_bundle.css": (FAQ_HERO_BADGE, "pages/review_rules.css"),
        "css/pages/legal_bundle.css": (FAQ_HERO_BADGE, "pages/legal.css"),
        "css/components/km_controls.css": (FILTER_MENU_STYLES, *FILTER_CONTROL_STYLES, CATALOG_RATING_STYLES),
        "css/components/km_controls_ranges_bundle.css": (
            FILTER_MENU_STYLES, *FILTER_CONTROL_STYLES, FILTER_RANGE_STYLES,
        ),
        "css/components/km_controls_catalog_bundle.css": (
            *FILTER_CONTROL_STYLES, CATALOG_RATING_STYLES, "components/km_catalog_controls.css", FILTER_RANGE_STYLES,
        ),
        "css/components/states_bundle.css": ("components/states.css", PUBLIC_BACKGROUND),
        "css/components/states_place_bundle.css": (
            "components/states.css", "components/map_fallback.css", PUBLIC_BACKGROUND,
        ),
        "css/components/states_editor_bundle.css": (
            "components/states.css", "components/map_fallback.css", "components/editor_form_states.css",
            PUBLIC_BACKGROUND,
        ),
        "css/components/phone_reveal.css": PHONE_STYLES,
        "css/components/phone_reveal_compact.css": PHONE_COMPACT_STYLES,
        "css/components/phone_reveal_detail.css": (*PHONE_STYLES, "components/place_contact_controls.css"),
        "css/components/public_interactive_maps.css": (
            GOOGLE_POPUP_STYLES, LEAFLET_POPUP_STYLES, *INTERACTIVE_MAP_STYLES,
        ),
        "css/components/google_maps.css": GOOGLE_MAP_STYLES,
        "css/pages/catalog_map.css": ("pages/catalog_map_panel.css", GOOGLE_MARKER_STYLES),
        "css/pages/catalog_lower_sections.css": ("pages/catalog_seo.css", "pages/catalog_expansion.css"),
        "css/pages/catalog_places.css": (*CATALOG_BASE_STYLES, *CATALOG_CARD_STYLES),
        "css/pages/catalog_filled.css": (
            *CATALOG_BASE_STYLES, *CATALOG_CARD_STYLES, *CATALOG_PRESENTATION, *CATALOG_CARD_PRESENTATION,
            "components/pagination.css",
        ),
        "css/pages/catalog_places_base.css": CATALOG_BASE_STYLES,
        "css/pages/catalog_places_cards.css": CATALOG_CARD_STYLES,
        "css/pages/catalog_newest_base.css": CATALOG_NEWEST_BASE,
        "css/pages/catalog_newest.css": (*CATALOG_NEWEST_BASE, "pages/catalog_shared_cards.css"),
        "css/pages/catalog_empty_results.css": CATALOG_EMPTY_STYLES,
        "css/pages/catalog_list_presentation.css": (*CATALOG_PRESENTATION, *CATALOG_CARD_PRESENTATION),
        "css/pages/catalog_list_presentation_base.css": (*CATALOG_PRESENTATION, *CATALOG_EMPTY_STYLES),
        "css/pages/catalog_list_presentation_cards.css": CATALOG_CARD_PRESENTATION,
        "css/pages/catalog_event_presentation.css": (*CATALOG_PRESENTATION, CATALOG_CARD_LAYOUT),
        "css/pages/catalog_event_badges.css": (
            "components/temporary_event_badge.css", "pages/catalog_event_card_badges.css",
        ),
        "css/pages/organization_public_v3_map.css": (LEAFLET_POPUP_STYLES, "pages/organization_public_v3.css"),
        "css/pages/catalog_search_suggestions.css": (SUGGESTION_MOTION, "pages/catalog_suggestions.css"),
        "css/pages/home_search_suggestions.css": (SUGGESTION_MOTION, "pages/home_suggestions.css"),
        "css/pages/home_map_filter_controls.css": (
            FILTER_MENU_STYLES, "components/km_filter_widgets.css", "pages/home_map_age.css",
        ),
        "css/pages/home_layout_bundle.css": HOME_LAYOUT_STYLES,
        "css/pages/home_layout_map_bundle.css": (
            *HOME_LAYOUT_STYLES, "pages/home_map_explorer.css", "pages/home_map_fx.css",
        ),
        "css/pages/home_hero.css": (*HOME_PRESENTATION_STYLES, *HOME_HERO_STYLES),
        "css/pages/home_hero_gallery.css": (
            *HOME_PRESENTATION_STYLES, "components/photo_stack.css", *HOME_HERO_STYLES,
        ),
        "css/components/photo_viewer.css": PHOTO_STACK_VIEWER_STYLES,
        "css/pages/home_scene_layout.css": ("pages/home_how_it_works.css", "pages/home_join.css"),
        "css/pages/home_sections_with_afisha.css": ("pages/home_afisha_rail.css", "pages/home_sections.css"),
        "css/pages/account_profile.css": (
            ACCOUNT_PAGE_FRAME, "pages/account_deletion_flow.css", ACCOUNT_PROFILE_COMMON,
            "pages/account_owner_workspace.css", ACCOUNT_PROFILE_DETAILS,
        ),
        "css/pages/account_favorites.css": (ACCOUNT_PAGE_FRAME, ACCOUNT_PROFILE_COMMON, ACCOUNT_PROFILE_DETAILS),
        "css/pages/public_review_lists.css": (
            REVIEW_REACTIONS, "pages/legacy_reviews.css", "pages/review_list_layout.css",
        ),
        "css/pages/afisha_home.css": (*AFISHA_BASE_STYLES, AFISHA_CARD_VARIANTS),
        "css/pages/home_afisha_cards.css": (*AFISHA_CARD_STYLES, AFISHA_CARD_VARIANTS),
        "css/pages/afisha.css": (
            *AFISHA_BASE_STYLES, "pages/event_suggest.css", AFISHA_CARD_VARIANTS, "pages/afisha_routes.css",
        ),
        "css/pages/afisha-calendar-bundle.css": ("pages/afisha-collections.css", "pages/afisha-calendar.css"),
        "css/components/km_card.css": ("components/card_action_alignment.css", "components/km_place_card.css"),
        "css/components/km_card_refine.css": (
            "components/place_card_grid.css", "components/place_card_layout.css",
            "components/km_card_refinement.css", "components/km_card_fx.css",
        ),
        "css/pages/place_poster.css": (
            "components/photo_stack.css", *PHOTO_STACK_VIEWER_STYLES, "pages/place_poster_content.css",
        ),
        "css/pages/detail.css": (*REVIEW_FEEDBACK_STYLES, REVIEW_REACTIONS, "pages/place_detail_content.css"),
        "css/pages/site_reviews.css": (*REVIEW_FEEDBACK_STYLES, "pages/site_reviews_layout.css"),
        "css/pages/public_entities.css": ("components/public_detail_shared.css", "pages/public_entity_layout.css"),
        "css/pages/specialists.css": (
            SPECIALIST_BASE, SPECIALIST_DISCOVERY, "pages/specialist_directory.css", SPECIALIST_TOKENS,
            "pages/specialists_refresh.css", SPECIALIST_MOTION,
            "pages/specialists_portrait.css", LISTING_CARD_TOKENS, "components/specialist_directory_card.css",
        ),
        "css/pages/specialist_filter_panel.css": (
            "pages/specialists_filters.css", "components/specialist_filter_chips.css",
        ),
        "css/pages/specialist_profile_visuals.css": (*REVIEW_FEEDBACK_STYLES, *SPECIALIST_PROFILE_STYLES),
        "css/pages/specialist_profile_visuals_map.css": (
            *REVIEW_FEEDBACK_STYLES, GOOGLE_POPUP_STYLES, *SPECIALIST_PROFILE_STYLES,
        ),
        "css/pages/specialists_owner.css": (
            SPECIALIST_BASE, "pages/specialist_editor_layout.css", SPECIALIST_DISCOVERY,
        ),
    }


class _MinifiedCSS:
    def __init__(self, content):
        self.content = content

    def open(self, name):
        return ContentFile(self.content, name=name)


class _PublicAssetCompressor(Compressor):
    def __init__(self, public_css_root, **kwargs):
        from zopfli.gzip import compress as zopfli_gzip

        super().__init__(**kwargs)
        self.public_css_root = Path(public_css_root)
        self.compress_css_gzip = zopfli_gzip

    def write_data(self, path, data, suffix, stat_result):
        if suffix == ".gz" and path.endswith(".css") and Path(path).is_relative_to(self.public_css_root):
            # Reuse the exact stylesheet WhiteNoise has already compressed.
            tighter = self.compress_css_gzip(decompress(data), numiterations=3)
            data = min(data, tighter, key=len)
        return super().write_data(path, data, suffix, stat_result)


class PublicStaticFilesStorage(CompressedManifestStaticFilesStorage):
    def create_compressor(self, **kwargs):
        return _PublicAssetCompressor(self.path("css"), **kwargs)

    def post_process(self, paths, dry_run=False, **options):
        if not dry_run:
            # Feed smaller CSS to Django before URL rewriting and hashing.
            paths = paths.copy()
            for name, (storage, path) in paths.items():
                if name.startswith("css/") and name.endswith(".css"):
                    with storage.open(path) as source:
                        content = cssmin(source.read().decode("utf-8"), keep_bang_comments=True)
                    paths[name] = (_MinifiedCSS(content.encode("utf-8")), path)

        return super().post_process(paths, dry_run=dry_run, **options)
