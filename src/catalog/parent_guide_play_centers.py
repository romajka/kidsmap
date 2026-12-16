"""Default composition for a fresh catalogue. Published edits live in GuideCollection."""
from copy import deepcopy

from catalog.guide_seeds.play_centers_v1 import PLAY_CENTERS_GUIDE as _DEFAULTS

PLAY_CENTERS_GUIDE = deepcopy(_DEFAULTS)
