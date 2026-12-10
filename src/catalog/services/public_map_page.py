"""Bounded public map pages; the catalog owns visibility and offer matching."""
import math
from django.core.exceptions import ValidationError
from django.db.models import Case, Count, F, FloatField, Q, Value, When
from django.db.models.functions import Coalesce
from catalog.services.map_payload import serialize_map_places

PAGE_SIZE = 100


def request_window(params):
    """Only finite complete bounds and a nonnegative bigint keyset cursor."""
    cursor=params.get('after','')
    if cursor:
        if not cursor.isascii() or not cursor.isdigit() or len(cursor)>19 or int(cursor)>9223372036854775807:
            raise ValidationError('Invalid map cursor.')
        cursor=int(cursor)
    else:
        cursor=0
    names=('south','west','north','east')
    present=[name in params for name in names]
    if not any(present):return cursor,None
    if not all(present):raise ValidationError('Complete map bounds required.')
    try:bounds={name:float(params[name]) for name in names}
    except (TypeError,ValueError,OverflowError):raise ValidationError('Invalid map bounds.')
    if not all(math.isfinite(v) for v in bounds.values()) or not (-90<=bounds['south']<=bounds['north']<=90) or not (-180<=bounds['west']<=180 and -180<=bounds['east']<=180):
        raise ValidationError('Invalid map bounds.')
    return cursor,bounds


_USABLE_PIN_COORDINATES = (
    Q(km_map_lat__gte=-90, km_map_lat__lte=90, km_map_lng__gte=-180, km_map_lng__lte=180)
    & ~Q(km_map_lat__gt=-.001, km_map_lat__lt=.001, km_map_lng__gt=-.001, km_map_lng__lt=.001)
)


def _with_map_coordinates(queryset):
    # Match map_identity: use confirmed venue coordinates even if they are missing.
    confirmed=Q(confirmed_location__isnull=False,venue_confirmed_at__isnull=False,
        confirmed_location__confirmed_at__isnull=False,confirmed_location__archived_at__isnull=True)
    return queryset.alias(
        km_map_lat=Case(When(confirmed,then=F('confirmed_location__lat')),default=F('lat'),output_field=FloatField()),
        km_map_lng=Case(When(confirmed,then=F('confirmed_location__lng')),default=F('lng'),output_field=FloatField()),
    )


def map_pin_membership(queryset):
    """Project every selected ID with its pin eligibility."""
    return _with_map_coordinates(queryset).annotate(
        km_has_map_pin=Case(When(_USABLE_PIN_COORDINATES, then=Value(True)), default=Value(False)),
    ).order_by().values_list("pk", "km_has_map_pin")


def catalog_place_and_pin_counts(queryset):
    """Count matches and map-eligible matches from the same filtered rows."""
    counts = map_pin_membership(queryset).aggregate(
        places=Count("pk"),
        pins=Count("pk", filter=Q(km_has_map_pin=True)),
    )
    return counts["places"], counts["pins"]


def coordinate_queryset(queryset, bounds=None):
    """Match map_identity: authoritative address-only venues have no map pin."""
    qs = _with_map_coordinates(queryset).filter(_USABLE_PIN_COORDINATES)
    if bounds:
        qs=qs.filter(km_map_lat__gte=bounds['south'],km_map_lat__lte=bounds['north'])
        if bounds['west']<=bounds['east']:
            qs=qs.filter(km_map_lng__gte=bounds['west'],km_map_lng__lte=bounds['east'])
        else:
            qs=qs.filter(Q(km_map_lng__gte=bounds['west'])|Q(km_map_lng__lte=bounds['east']))
    return qs


def _map_window(qs, after):
    window = qs.filter(pk__gt=after).order_by("pk").values_list("pk", flat=True)
    ids = list(window[:PAGE_SIZE + 1])
    has_more = len(ids) > PAGE_SIZE
    total = qs.order_by().values("pk").count() if after or has_more else len(ids)
    return ids[:PAGE_SIZE], total, has_more


def build_map_page(queryset, language_code, filters=None, *, after=0, bounds=None, newest_first=False):
    qs = coordinate_queryset(queryset, bounds)
    if newest_first:
        qs = qs.annotate(km_publication_date=Coalesce("published_at", "created_at"))
        points = serialize_map_places(qs, language_code, filters, ordering=("-km_publication_date", "-pk"),
                                      already_filtered=True)
        total = sum(len(point["members"]) for point in points)
        return {"points": points, "count": total, "has_more": False, "next_cursor": None}
    ids, total, has_more = _map_window(qs, after)
    selected = qs.filter(pk__in=ids)
    if filters is None:
        selected = selected.order_by("pk")
    points = serialize_map_places(selected, language_code, filters, already_filtered=True) if ids else []
    return {"points": points, "count": total, "has_more": has_more, "next_cursor": ids[-1] if has_more else None}


def page_metadata(page):
    return {key:page[key] for key in ('count','has_more','next_cursor')}
