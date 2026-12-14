"""Serve ordered public asset bundles in runserver and collectstatic."""
import os
from multiprocessing.util import Finalize
from pathlib import Path
from shutil import rmtree
from tempfile import NamedTemporaryFile, mkdtemp

from django.conf import settings
from django.contrib.staticfiles.finders import BaseFinder
from django.contrib.staticfiles.utils import matches_patterns
from django.core.files.storage import FileSystemStorage


HOME_MAP_TOOLS = (
    "kidsmap_map_pins.js", "public_map_copy.js", "google_maps_motion.js", "google_maps_markers.js",
    "map_paging.js", "map_event_layer.js",
)


BUNDLES = {
    "js/public_shell.js": (
        "public_form_loading.js", "km_controls.js", "header.js", "motion.js", "motion_budget.js", "auth_navigation.js",
        "public_actions.js", "lazy_sections.js", "km_card_fx.js",
    ),
    "js/map_tools.js": HOME_MAP_TOOLS,
    "js/catalog_map_bundle.js": (
        "public_map_camera.js", "kidsmap_map_pins.js", "public_map_copy.js", "google_maps_motion.js",
        "google_maps_markers.js", "map_paging.js", "catalog_map.js",
    ),
    "js/catalog_filters_bundle.js": ("location_tree.js", "catalog_filters.js"),
    "js/home_sections_bundle.js": ("location_tree.js", "home_sections.js"),
    "js/home_hero_bundle.js": ("place_stack.js", "home_hero_stack.js"),
    "js/home_map_bundle.js": (*HOME_MAP_TOOLS, "public_map_camera.js", "home_map.js", "home_map_fx.js"),
    "js/place_detail_bundle.js": ("place_detail_ui.js", "photo_stack_viewer.js", "place_stack.js"),
    "js/place_detail_map_bundle.js": ("kidsmap_map_pins.js", "google_maps_markers.js", "place_detail_map.js"),
}


class PublicBundleFinder(BaseFinder):
    def __init__(self):
        self.storages = {}
        self.signatures = {}

    def _process_storage(self):
        pid = os.getpid()
        if pid not in self.storages:
            # A request may still be using a path from a short-lived finder.
            directory = mkdtemp(prefix="kidsmap-public-bundles-")
            storage = FileSystemStorage(location=directory)
            Finalize(None, rmtree, args=(directory,), kwargs={"ignore_errors": True}, exitpriority=10)
            self.storages.setdefault(pid, storage)
        return self.storages[pid]

    def find(self, path, find_all=False, **kwargs):
        if path not in self.bundles:
            return []
        sources = [settings.BASE_DIR / "static" / self.source_dir / name for name in self.bundles[path]]
        signature = tuple(source.stat().st_mtime_ns for source in sources)
        target = Path(self._process_storage().path(path))
        if self.signatures.get(path) != signature or not target.is_file():
            target.parent.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile(dir=target.parent, delete=False) as output:
                for source in sources:
                    output.write(source.read_bytes())
                    output.write(self.separator)
            os.replace(output.name, target)
            self.signatures[path] = signature
        return [str(target)] if find_all else str(target)

    def list(self, ignore_patterns):
        for path in self.bundles:
            if not matches_patterns(path, ignore_patterns):
                self.find(path)
                yield path, self._process_storage()

    def check(self, **kwargs):
        return []


class PublicScriptFinder(PublicBundleFinder):
    bundles = BUNDLES
    source_dir = "js"
    separator = b"\n;\n"
