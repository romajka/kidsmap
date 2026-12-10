"""Template helpers for map data and address lookup."""
import json
import re

from catalog.services.map_payload import pack_map_points
from django import template
from django.core.serializers.json import DjangoJSONEncoder
from django.utils.html import format_html
from django.utils.safestring import mark_safe

register = template.Library()

# Same escaping as Django's json_script: the payload can never close the tag.
_SCRIPT_ESCAPES = (('>', '\\u003E'), ('<', '\\u003C'), ('&', '\\u0026'))
_CATALOG_HTML = re.compile(
    r"""<!--.*?-->|<(script|style|pre|textarea)\b[^>]*>.*?</\1\s*>"""
    r"""|(?P<tag><[a-z][\w:-]*(?:[^"'<>]|"[^"]*"|'[^']*')*>)"""
    r"""|(?<=>)[ \t\r\n]+(?=<)""",
    re.DOTALL | re.IGNORECASE,
)
_TAG_LINE_BREAKS = re.compile(r"""(?P<quoted>"[^"]*"|'[^']*')|[ \t]*(?:\r?\n[ \t]*)+""")
_OPTION_END = re.compile(r"</option>[ \t\r\n]*(?=<(?:option\b|/select>))")


@register.filter
def compact_json_script(value, element_id):
    """Embed compact UTF-8 JSON without allowing data to close its script tag."""
    data = json.dumps(value, cls=DjangoJSONEncoder, ensure_ascii=False, separators=(',', ':'))
    for char, escaped in _SCRIPT_ESCAPES:
        data = data.replace(char, escaped)
    return format_html('<script id="{}" type="application/json">{}</script>', element_id, mark_safe(data))


@register.filter
def map_points_json(points, element_id):
    """Embed map points with one copy of each category SVG."""
    packed, icons = pack_map_points(points)
    data = compact_json_script(packed, element_id)
    if not icons:
        return data
    return format_html('{}{}', data, compact_json_script(icons, f'{element_id}-icons'))


@register.simple_tag
def geocoding_policy_json():
    from catalog.repositories.geocoding_repositories import (
        AZERBAIJAN_BOUNDS, GEOCODING_POINT_PRECISIONS, GEOCODING_POINT_TYPES, GEOCODING_TRANSIT_TYPES,
    )
    return json.dumps({
        "bounds": AZERBAIJAN_BOUNDS,
        "types": GEOCODING_POINT_TYPES,
        "transit": GEOCODING_TRANSIT_TYPES,
        "precision": GEOCODING_POINT_PRECISIONS,
    }, separators=(",", ":"))


@register.filter(is_safe=True)
def compact_catalog_layout(html):
    """Keep a separating space between elements; leave preformatted content intact."""

    def compact(match):
        if (tag := match.group("tag")) and "\n" in tag:
            return _TAG_LINE_BREAKS.sub(lambda part: part.group("quoted") or " ", tag)
        return match[0] if match[0].startswith("<") else " "

    return _CATALOG_HTML.sub(compact, str(html))


@register.filter(is_safe=True)
def compact_catalog_options(html):
    """Omit optional end tags in the catalog's text-only district select."""
    return _OPTION_END.sub("", str(html))
