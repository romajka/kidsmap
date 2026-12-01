from __future__ import annotations
import re
from django.db.models import F

from dataclasses import dataclass

from django.db.models import Exists, OuterRef, Q, QuerySet, TextField, Value
from django.db.models.functions import Concat, Length, Lower, Replace
from django.db.models.lookups import Contains, Regex
from django.utils.translation import gettext_lazy as _

from catalog.services.place_schedule import TICKET_CALENDAR_SCHEDULE_ERROR


PLACE_STATUS_PUBLISHED = "published"
REVIEW_STATUS_APPROVED = "approved"


# Keep presentation labels next to the codes emitted by ``place_quality_check``.
# Both admin and owner flows use these helpers, so a new code cannot silently
# leak its internal identifier into a visitor-facing message.
PLACE_QUALITY_ERROR_LABELS = {
    "missing_name": _("Название: заполните название на азербайджанском."),
    "missing_category": _("Категория: выберите основную категорию."),
    "missing_subcategory": _("Подкатегория: выберите подкатегорию выбранной категории."),
    "subcategory_mismatch": _("Подкатегория: выбранная подкатегория относится к другой категории."),
    "missing_region": _("Район / регион: выберите регион, а для Баку — район."),
    "missing_description": _("Описание: добавьте описание на азербайджанском."),
    "description_too_short": _("Описание: напишите не менее 120 символов."),
    "invalid_coordinates": _("Точка на карте: координаты вне допустимого диапазона."),
    "missing_age_to": _("Возраст: укажите возраст «до» или включите «Без верхней границы возраста»."),
    "invalid_age_range": _("Возраст: «до» не может быть меньше «от»."),
    "missing_phone": _("Телефон: укажите номер телефона."),
    "legacy_price_not_migrated": _("Цена: перенесите старую цену в тарифы или добавьте тариф «Бесплатно»."),
    "ticket_calendar_schedule": TICKET_CALENDAR_SCHEDULE_ERROR,
    "legacy_schedule_not_migrated": _("Расписание: перенесите старый текст расписания в редактор дней."),
    "description_length": _("Описание: рекомендуем не менее 120 символов."),
    "cover_photo_as_main": _("Фото: как главное используется резервное фото."),
    "test_content": _("Данные: удалите тестовый текст вроде «test», «lorem» или «123456»."),
    "missing_contact": _("Контакты: укажите телефон, сайт или Instagram."),
    "missing_address": _("Адрес: укажите улицу, дом или понятный ориентир."),
    "missing_coordinates": _("Точка на карте: выберите точку вручную или проверьте адрес и обновите координаты."),
    "missing_age": _("Возраст: укажите возраст «от» или «до»."),
    "missing_price": _("Цена: заполните «Цена от» или добавьте тариф."),
    "missing_schedule": _("Расписание: добавьте дни и время работы или текстовое расписание."),
    "missing_photo": _("Фото: загрузите основное фото или хотя бы одно фото в галерею."),
    "events_section_disabled": _("Мероприятия: раздел временных мероприятий отключён на сайте."),
    "temporary_event_expired": _("Мероприятие: дата окончания уже прошла."),
}
UNKNOWN_PLACE_QUALITY_ERROR_LABEL = _("Карточка не проходит проверку качества.")


def place_quality_error_label(code: str) -> str:
    """Return a human-readable quality issue without exposing an internal code."""

    return str(PLACE_QUALITY_ERROR_LABELS.get(code, UNKNOWN_PLACE_QUALITY_ERROR_LABEL))


def place_quality_error_labels(errors) -> list[str]:
    return [place_quality_error_label(code) for code in errors]


def format_place_quality_errors(errors) -> str:
    return ", ".join(place_quality_error_labels(errors))

TEST_CONTENT_TOKENS = ("aaa", "aaaa", "aaaaa", "test", "lorem", "ipsum", "123456", "qwerty", "asdf", "йцукен")
# This deliberately is a finite, portable definition of a token separator.
# Python and both supported databases apply the exact same substitutions below.
# Whitespace is already preserved. Keep punctuation set intentionally small:
# each separator becomes a nested SQL REPLACE, and a long chain over nine text
# fields overflows SQLite's parser before the query can run.
TEST_TOKEN_SEPARATORS = ".,;:!?-"
PLACE_JUNK_FIELDS = (
    "name",
    "name_ru",
    "name_az",
    "name_en",
    "description_ru",
    "description_az",
    "description_en",
    "schedule",
    "address",
)
REVIEW_JUNK_FIELDS = ("text", "author_name")


def contains_test_content(value: str | None) -> bool:
    """Whether a standalone junk token occurs in user-entered text."""

    text = (value or "").lower()
    for separator in TEST_TOKEN_SEPARATORS:
        text = text.replace(separator, " ")
    padded = f" {text} "
    return any(f" {token} " in padded for token in TEST_CONTENT_TOKENS)


def _normalized_junk_expression(field_name: str):
    """Database equivalent of :func:`contains_test_content`.

    ``regex`` word boundaries differ between SQLite and PostgreSQL. Replacing a
    shared set of separators and searching padded text gives both backends the
    same rule without flagging words such as ``contest`` or ``latest``.
    """

    expression = Lower(field_name)
    for separator in TEST_TOKEN_SEPARATORS:
        expression = Replace(expression, Value(separator), Value(" "), output_field=TextField())
    return Concat(Value(" "), expression, Value(" "), output_field=TextField())


def normalized_junk_q(field_path: str) -> Q:
    """Junk-token predicate for a field that cannot carry an annotation.

    Aggregate review filters keep the normalized single-field equivalent.
    Public place checks join padded fields once; both apply the same finite
    literal-separator rule.
    """

    expression = _normalized_junk_expression(field_path)
    predicate = Q()
    for token in TEST_CONTENT_TOKENS:
        predicate |= Q(Contains(expression, Value(f" {token} ")))
    return predicate


def place_junk_q() -> Q:
    """Match the existing literal token boundaries without repeated transforms."""

    # Every field has an ASCII-space boundary, exactly as contains_test_content.
    # Join independently lowered fields with spaces so fragments from different
    # fields cannot form a token. A balanced tree keeps SQLite parsing shallow.
    parts = [Value(" ")]
    for field in PLACE_JUNK_FIELDS:
        parts.extend((Lower(field), Value(" ")))
    while len(parts) > 1:
        parts = [
            Concat(*parts[index:index + 2], output_field=TextField())
            if len(parts[index:index + 2]) == 2 else parts[index]
            for index in range(0, len(parts), 2)
        ]
    boundary = "[" + re.escape(" " + TEST_TOKEN_SEPARATORS) + "]"
    tokens = "|".join(re.escape(token) for token in TEST_CONTENT_TOKENS)
    # Explicit separators, not backend-specific word boundaries or $ anchors:
    # tabs/newlines/NBSP remain non-separators, including a trailing newline.
    return Q(Regex(parts[0], Value(boundary + "(" + tokens + ")" + boundary)))

def _pricing_plan_price_q(*, prefix: str = "") -> Q:
    """A tariff that represents a public, primary price rather than an add-on."""

    field = lambda name: f"{prefix}{name}"
    return Q(**{field("is_active"): True, field("charge_role"): "primary"}) & (
        Q(**{field("price_kind"): "on_request"})
        | Q(**{field("price_kind__in"): ("exact", "free"), field("price__isnull"): False})
        | Q(**{field("price_kind"): "from", field("price_min__isnull"): False})
        | Q(**{field("price_kind"): "range", field("price_min__isnull"): False, field("price_max__isnull"): False})
    )


def _plan_has_public_price(plan) -> bool:
    if not getattr(plan, "is_active", False) or getattr(plan, "charge_role", "primary") != "primary":
        return False
    kind = getattr(plan, "price_kind", "exact")
    if kind == "on_request":
        return True
    if kind in {"exact", "free"}:
        return getattr(plan, "price", None) is not None
    if kind == "from":
        return getattr(plan, "price_min", None) is not None
    if kind == "range":
        return getattr(plan, "price_min", None) is not None and getattr(plan, "price_max", None) is not None
    return False


def _mapping_has_public_price(plan: dict) -> bool:
    if not isinstance(plan, dict) or not plan.get("is_active", True) or plan.get("charge_role", "primary") != "primary":
        return False
    kind = plan.get("price_kind", "exact")
    if kind == "on_request":
        return True
    if kind in {"exact", "free"}:
        return plan.get("price") not in (None, "")
    if kind == "from":
        return plan.get("price_min") not in (None, "")
    if kind == "range":
        return plan.get("price_min") not in (None, "") and plan.get("price_max") not in (None, "")
    return False


def _place_has_pricing_plan_price(place) -> bool:
    """Use prefetched tariff rows when available; support unsaved legacy forms."""

    pending = getattr(place, "_pending_pricing_plans", None)
    if pending is not None:
        return any(_mapping_has_public_price(plan) for plan in pending)
    relation = getattr(place, "pricing_plan_records", None)
    cached_records = getattr(place, "_prefetched_objects_cache", {}).get("pricing_plan_records")
    if cached_records is not None:
        if any(_plan_has_public_price(plan) for plan in cached_records):
            return True
    elif relation is not None and getattr(place, "pk", None):
        if relation.filter(_pricing_plan_price_q()).exists():
            return True

    if getattr(place, "pk", None):
        from catalog.services.pricing_plans import place_pricing_records
        if any(_plan_has_public_price(plan) for plan in place_pricing_records(place)):
            return True
    return any(_mapping_has_public_price(plan) for plan in (getattr(place, "pricing_plans", None) or []))


def _has_price_q() -> Q:
    from catalog.models import Place

    return (
        Q(price_from__isnull=False)
        | Q(price_to__isnull=False)
        | Q(price_per_lesson__isnull=False)
        | Q(price_per_month__isnull=False)
        | Q(price_per_8_lessons__isnull=False)
        | Q(
            price_mode__in=[
                Place.PRICE_MODE_FREE,
                Place.PRICE_MODE_FREE_ENTRY,
                Place.PRICE_MODE_EVENTS,
            ]
        )
        | Q(custom_price_badge_az__gt="")
        | Q(custom_price_badge_ru__gt="")
        | Q(custom_price_badge_en__gt="")
    )


def _has_description_q(min_length: int = 1) -> Q:
    """A public card needs a description, not a long one.

    Length is a readiness recommendation (see ``place_readiness``), never a
    visibility rule: a card that passes readiness and is published must be
    reachable in the catalog. Time-based limits (an expired temporary event)
    stay separate reasons below.
    """

    return Q(description_ru_len__gte=min_length) | Q(description_az_len__gte=min_length) | Q(description_en_len__gte=min_length)


def _has_pricing_plan_q() -> Exists:
    """Whether a place has an active relational tariff with an actual price."""

    from catalog.models import PricingPlan

    return Exists(
        PricingPlan.objects.filter(
            Q(place_id=OuterRef("pk"), offering_group__isnull=True)
            | Q(place__isnull=True, offering_group__activity__place_id=OuterRef("pk"),
                offering_group__activity__status="published", offering_group__activity__archived_at__isnull=True,
                offering_group__archived_at__isnull=True)
        ).filter(_pricing_plan_price_q())
    )


def public_place_queryset(queryset: QuerySet) -> QuerySet:
    """Return only places safe enough for public catalog/detail/sitemap usage."""

    from catalog.models import Place, PlaceScheduleDay

    qs = queryset.alias(
        description_ru_len=Length("description_ru"),
        description_az_len=Length("description_az"),
        description_en_len=Length("description_en"),
    )
    qs = qs.filter(
        is_active=True,
        deleted_at__isnull=True,
        status=PLACE_STATUS_PUBLISHED,
    )
    qs = qs.exclude(category="").exclude(address="")
    qs = qs.filter(
        Q(schedule__gt="")
        | Exists(PlaceScheduleDay.objects.filter(place_id=OuterRef('pk')))
        | Q(
            schedule_mode__in=[
                Place.SCHEDULE_MODE_ALWAYS_OPEN,
                Place.SCHEDULE_MODE_BY_APPOINTMENT,
                Place.SCHEDULE_MODE_VARIABLE,
                Place.SCHEDULE_MODE_EVENTS,
            ]
        )
    ).distinct()
    from .contact_policy import contact_optional_q
    qs = qs.filter(contact_optional_q() | Q(phone1__gt="") | Q(phone2__gt="") | Q(phone3__gt="") | Q(whatsapp_mode='separate', whatsapp_number__regex=r'^\+[1-9][0-9]{6,14}$') | Q(instagram__gt="") | Q(website__gt="") | Q(organization__status="published", organization__approved_at__isnull=False, organization__archived_at__isnull=True, organization_join_place_ownership_version=F("ownership_version"), organization_join_org_ownership_version=F("organization__ownership_version"), organization_relationship_kind__in=["business","informational"]) & (Q(organization__phone__gt="") | (Q(whatsapp_mode="legacy") & Q(organization__whatsapp__gt="")) | Q(organization__website__gt="")))
    # Unknown suitability is still discoverable by name. Explicit age filters
    # require confirmed bounds in catalog_search; publication readiness stays strict.
    # Legacy scalar price fields, relational tariffs and structured price modes
    # (free, free entry, events) are all public price sources.
    qs = qs.filter(_has_price_q() | _has_pricing_plan_q())
    qs = qs.filter(_has_description_q())

    from catalog.services.features import is_events_section_enabled
    if not is_events_section_enabled():
        qs = qs.exclude(is_temporary=True)

    # Exclude temporary events that have already ended
    from django.utils import timezone
    qs = qs.exclude(is_temporary=True, temporary_end__lt=timezone.now())

    return qs.exclude(operating_state="closed", operating_state_approved_at__isnull=False).exclude(place_junk_q())


def place_catalog_visibility_reasons(place) -> tuple[str, ...]:
    """Return reason codes for why *place* misses the public queryset.

    Keep this in lockstep with ``public_place_queryset``. It is intentionally
    about catalog visibility, not moderation status: the admin needs to explain
    why an otherwise published, active card is absent from the site.
    """

    from catalog.models import Place

    errors: list[str] = []
    if getattr(place, "category_id", None) in (None, ""):
        errors.append("missing_category")
    if place.address == "":
        errors.append("missing_address")
    from catalog.services.place_readiness import effective_contact
    from .contact_policy import contact_optional_for_place
    if not contact_optional_for_place(place) and not (place.phone1 > "" or place.instagram > "" or effective_contact(place)):
        errors.append("missing_contact")

    has_legacy_price = any(
        value is not None
        for value in (
            place.price_from,
            place.price_to,
            place.price_per_lesson,
            place.price_per_month,
            place.price_per_8_lessons,
        )
    )
    has_pricing_plan = _place_has_pricing_plan_price(place)
    has_is_free = bool(getattr(place, "is_free", False) or getattr(place, "is_price_free", False))
    price_mode = getattr(place, "price_mode", Place.PRICE_MODE_TARIFFS) or Place.PRICE_MODE_TARIFFS
    has_structured_price = price_mode in (
        Place.PRICE_MODE_FREE,
        Place.PRICE_MODE_FREE_ENTRY,
        Place.PRICE_MODE_EVENTS,
    )
    has_custom_badge = bool(
        (getattr(place, "custom_price_badge_az", "") or "").strip()
        or (getattr(place, "custom_price_badge_ru", "") or "").strip()
        or (getattr(place, "custom_price_badge_en", "") or "").strip()
    )
    if (
        not has_legacy_price
        and not has_pricing_plan
        and not has_is_free
        and not has_structured_price
        and not has_custom_badge
    ):
        errors.append("missing_price")

    schedule_mode = getattr(place, "schedule_mode", Place.SCHEDULE_MODE_REGULAR) or Place.SCHEDULE_MODE_REGULAR
    if schedule_mode == Place.SCHEDULE_MODE_REGULAR and not (place.schedule > "" or place.schedule_days.exists()):
        errors.append("missing_schedule")
    if not any((getattr(place, field) or "").strip() for field in ("description_ru", "description_az", "description_en")):
        errors.append("missing_description")

    if any(contains_test_content(getattr(place, field)) for field in PLACE_JUNK_FIELDS):
        errors.append("test_content")

    from catalog.services.features import is_events_section_enabled
    if place.is_temporary and not is_events_section_enabled():
        errors.append("events_section_disabled")

    from django.utils import timezone
    if place.is_temporary and place.temporary_end and place.temporary_end < timezone.now():
        errors.append("temporary_event_expired")

    return tuple(errors)


def published_place_queryset(queryset: QuerySet) -> QuerySet:
    """Return places that are published and active, without catalog-quality gating."""

    return queryset.filter(
        is_active=True,
        deleted_at__isnull=True,
        status=PLACE_STATUS_PUBLISHED,
    )


def public_review_filter(prefix: str = "") -> Q:
    """Build the reusable condition for a review that may affect a public rating."""

    def field(name: str) -> str:
        return f"{prefix}{name}"

    valid_q = Q(
        **{
            field("is_approved"): True,
            field("status"): REVIEW_STATUS_APPROVED,
            field("rating__gte"): 1,
            field("rating__lte"): 5,
        }
    )
    # Match whole tokens only, exactly like ``contains_test_content`` and the
    # catalog filter. A plain ``icontains`` used to hide honest reviews that
    # merely contained "contest", "latest" or "тестирование" while moderation
    # considered them clean.
    junk_q = Q()
    for junk_field in REVIEW_JUNK_FIELDS:
        junk_q |= normalized_junk_q(field(junk_field))
    return valid_q & ~junk_q


def public_review_queryset(queryset: QuerySet) -> QuerySet:
    """Return only moderated reviews that are approved and have a valid rating."""

    from catalog.services.review_versions import current_reviews
    return current_reviews(queryset).filter(public_review_filter())


def approved_review_queryset(queryset: QuerySet) -> QuerySet:
    """Return reviews allowed for reactions and review feeds after moderation."""

    from catalog.services.review_versions import current_reviews
    return current_reviews(queryset).filter(
        is_approved=True,
        status=REVIEW_STATUS_APPROVED,
        rating__gte=1,
        rating__lte=5,
    )


@dataclass(frozen=True)
class QualityCheck:
    score: int
    errors: tuple[str, ...]

    @property
    def is_ready(self) -> bool:
        return self.score >= 70 and not self.errors


def place_quality_check(place) -> QualityCheck:
    """Publication readiness of a stored card.

    The rules themselves live in ``catalog.services.place_readiness``: this is
    a thin adapter that keeps the older ``QualityCheck`` shape working for the
    admin badges, the owner flow and the SEO audit. ``score`` is the share of
    the twelve required items that are filled, so it can never claim 100 while
    an issue still blocks publication.
    """

    from catalog.services.place_readiness import evaluate_place_readiness

    readiness = evaluate_place_readiness(place)
    return QualityCheck(score=readiness.percentage, errors=readiness.quality_codes)


def review_quality_check(review) -> QualityCheck:
    text = (review.text or "").strip()
    errors: list[str] = []
    score = 0

    if 1 <= int(review.rating or 0) <= 5:
        score += 30
    else:
        errors.append("missing_rating")

    if len(text) >= 20:
        score += 50
    else:
        errors.append("text_too_short")

    if contains_test_content(text) or contains_test_content(review.author_name):
        errors.append("test_content")
    else:
        score += 20

    return QualityCheck(score=min(score, 100), errors=tuple(errors))
