"""Reuse public membership for aggregate queries in one listing render."""
from contextlib import contextmanager
from contextvars import ContextVar
from functools import cache

from catalog.models import Place
from catalog.services.content_quality import public_place_queryset


_membership = ContextVar("catalog_aggregate_membership", default=None)
# Larger catalogs keep the database subquery instead of growing SQL parameter lists.
_MAX_IDS = 2000


def _public_ids():
    public = public_place_queryset(Place.objects.all()).order_by().values_list("pk", flat=True)
    ids = tuple(public[:_MAX_IDS + 1])
    return ids if len(ids) <= _MAX_IDS else None


@contextmanager
def catalog_aggregate_scope():
    token = _membership.set(cache(_public_ids))
    try:
        yield
    finally:
        _membership.reset(token)


def can_share_home_rows():
    # Avoid preparing large numbers of unpinned cards on a sparse/large catalog.
    from catalog.services.public_map_page import coordinate_queryset
    rows = Place.objects.filter(is_active=True, status=Place.STATUS_PUBLISHED, deleted_at__isnull=True).order_by()
    if rows.values("pk")[_MAX_IDS:_MAX_IDS + 1].exists():
        return False
    pinned = coordinate_queryset(Place.objects.all()).order_by().values("pk")
    return not rows.exclude(pk__in=pinned).values("pk")[12:13].exists()


def remember_public_rows(rows):
    # These IDs were read through the complete unfiltered public queryset.
    if _membership.get() is not None and len(rows) <= _MAX_IDS:
        ids = tuple(rows)
        _membership.set(lambda: ids)


def aggregate_places():
    reader = _membership.get()
    ids = reader() if reader else None
    if ids is None:
        return public_place_queryset(Place.objects.all())
    return Place.objects.filter(pk__in=ids)


def public_place_count():
    reader = _membership.get()
    ids = reader() if reader else None
    if ids is not None:
        return len(ids)
    return aggregate_places().order_by().values("pk").count()


def home_map_summary(queryset, limit, ordering):
    """Return pin count and request-local candidates from the same public scan."""
    from django.db.models import Count, Q, Window

    from catalog.services.public_map_page import coordinate_queryset, map_pin_membership

    if _membership.get() is None:
        return coordinate_queryset(queryset).order_by().values("pk").count(), None

    # Count across all public venues before limiting the IDs sent to Django.
    membership = map_pin_membership(queryset).annotate(
        km_map_pin_count=Window(Count("pk", filter=Q(km_has_map_pin=True))),
    ).values_list(
        "pk", "km_map_pin_count", "is_temporary", "is_home_recommended", named=True,
    ).order_by("is_temporary", "-is_home_recommended", *ordering)
    rows = list(membership[:_MAX_IDS + 1])
    if len(rows) <= _MAX_IDS:
        remember_public_rows(tuple(row.pk for row in rows))
    else:
        # Never reuse a partial membership list for category and filter totals.
        _membership.set(lambda: None)
        if limit > len(rows):
            return rows[0].km_map_pin_count, None

    if not rows:
        return 0, []
    # Permanent venues come first. A short editorial row stays editorial only.
    picks = [
        row.pk for row in rows[:limit]
        if not row.is_temporary and row.is_home_recommended == rows[0].is_home_recommended
    ]
    return rows[0].km_map_pin_count, picks
