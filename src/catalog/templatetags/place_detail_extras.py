"""Small display helpers for the place page."""
import re

from django import template
from django.utils.html import format_html_join
from django.utils.safestring import mark_safe

register = template.Library()


@register.filter
def uniform_week(week):
    """Collapse repeated timed hours. Display all-day hours per weekday."""
    days = list(week or [])
    if len(days) != 7 or any(_get(day, 'is_closed') or _get(day, 'is_24_hours') for day in days):
        return ''
    lines = [tuple(_get(day, 'lines') or ()) for day in days]
    if not lines[0] or any(item != lines[0] for item in lines):
        return ''
    return ', '.join(lines[0])


@register.filter
def money(value):
    """Display the manat sign visually and expose its ISO code to screen readers."""
    parts = re.split(r'\s*(?:\bAZN\b|₼)', str(value or ''))
    currency = mark_safe(' <span aria-hidden="true">₼</span><span class="visually-hidden">AZN</span>')
    return format_html_join(currency, '{}', ((part,) for part in parts))


def _get(item, key):
    return item.get(key) if isinstance(item, dict) else getattr(item, key, None)


@register.filter
def next_open_day(week):
    """'Cümə · 15:00–18:00' — the next open day after today, for a place that is closed today."""
    days = list(week or [])
    today = next((i for i, d in enumerate(days) if _get(d, 'is_today')), None)
    if today is None:
        return ''
    for step in range(1, len(days) + 1):
        day = days[(today + step) % len(days)]
        lines = _get(day, 'lines') or []
        if not _get(day, 'is_closed') and lines:
            return f"{_get(day, 'label')} · {lines[0]}"
    return ''
