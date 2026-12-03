import uuid
from functools import lru_cache

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models, router, transaction
from django.db.models import Avg, Count, Q
from django.db.models.signals import post_delete, post_save
from django.conf import settings
from django.utils.translation import gettext as translate
from django.utils.translation import gettext_lazy as _
from django.utils.translation import get_language
from django.urls import reverse
from django.utils import timezone
from django.dispatch import receiver
from catalog.taxonomy_data import CATEGORIES
from catalog.services.place_public_links import validate_public_links
from .catalog_structure import PlaceNature, OperatingState
from catalog.services.event_images import ORIENTATION_CHOICES as IMAGE_ORIENTATION_CHOICES

def _localized_free_label(lang: str | None = None) -> str:
    normalized_lang = (lang or get_language() or settings.LANGUAGE_CODE or "az").split("-")[0]
    if normalized_lang == "az":
        return "Pulsuz"
    if normalized_lang == "en":
        return "Free"
    return "Бесплатно"


class Place(models.Model):
    SCHEDULE_MODE_REGULAR = "regular"
    SCHEDULE_MODE_ALWAYS_OPEN = "always_open"
    SCHEDULE_MODE_BY_APPOINTMENT = "by_appointment"
    SCHEDULE_MODE_VARIABLE = "variable"
    SCHEDULE_MODE_EVENTS = "events"
    SCHEDULE_MODE_CHOICES = [
        (SCHEDULE_MODE_REGULAR, _("Регулярное по дням недели")),
        (SCHEDULE_MODE_ALWAYS_OPEN, _("Круглосуточно / 24/7")),
        (SCHEDULE_MODE_BY_APPOINTMENT, _("По предварительной записи")),
        (SCHEDULE_MODE_VARIABLE, _("Расписание меняется")),
        (SCHEDULE_MODE_EVENTS, _("По мероприятиям")),
    ]
    PRICE_MODE_TARIFFS = "tariffs"
    PRICE_MODE_FREE = "free"
    PRICE_MODE_FREE_ENTRY = "free_entry_paid_services"
    PRICE_MODE_EVENTS = "events"
    PRICE_MODE_CHOICES = [
        (PRICE_MODE_TARIFFS, _("Есть тарифы")),
        (PRICE_MODE_FREE, _("Бесплатно")),
        (PRICE_MODE_FREE_ENTRY, _("Бесплатный вход + платные услуги")),
        (PRICE_MODE_EVENTS, _("Цена зависит от мероприятия")),
    ]
    LESSON_FORMAT_GROUP = "group"
    LESSON_FORMAT_INDIVIDUAL = "individual"
    LESSON_FORMAT_CHOICES = [
        (LESSON_FORMAT_GROUP, _("Групповые")),
        (LESSON_FORMAT_INDIVIDUAL, _("Индивидуальные")),
    ]
    STATUS_DRAFT = "draft"
    STATUS_PENDING = "pending"
    STATUS_PUBLISHED = "published"
    STATUS_REJECTED = "rejected"
    STATUS_NEEDS_CHANGES = 'needs_changes'
    STATUS_CHOICES = [
        (STATUS_DRAFT, _("Черновик")),
        (STATUS_PENDING, _("На модерации")),
        (STATUS_PUBLISHED, _("Опубликовано")),
        (STATUS_REJECTED, _("Отклонено")),
        (STATUS_NEEDS_CHANGES, _("Нужна доработка")),
    ]

    CATEGORY_CHOICES = [(item["code"], _(item["ru"])) for item in CATEGORIES]

    name = models.CharField(_("Название"), max_length=255)
    slug = models.SlugField(_("Slug"), max_length=255, blank=True, default="", unique=True)
    slug_az = models.SlugField("URL AZ", max_length=60, blank=True, default="", editable=False)
    slug_ru = models.SlugField("URL RU", max_length=60, blank=True, default="", editable=False)
    slug_en = models.SlugField("URL EN", max_length=60, blank=True, default="", editable=False)
    # The DB default keeps inserts from an older application image in its URL
    # cohort. New application instances explicitly opt into clean URLs.
    uses_slug_only_urls = models.BooleanField(default=True, db_default=False, editable=False)
    public_slug_az = models.SlugField(max_length=60, null=True, blank=True, unique=True, editable=False)
    public_slug_ru = models.SlugField(max_length=60, null=True, blank=True, unique=True, editable=False)
    public_slug_en = models.SlugField(max_length=60, null=True, blank=True, unique=True, editable=False)
    name_ru = models.CharField(_("Название (RU)"), max_length=255, blank=True, default="")
    name_en = models.CharField(_("Название (EN)"), max_length=255, blank=True, default="")
    name_az = models.CharField(_("Название (AZ)"), max_length=255, blank=True, default="")
    description_ru = models.TextField(_("Описание (RU)"), blank=True, default="")
    description_en = models.TextField(_("Описание (EN)"), blank=True, default="")
    description_az = models.TextField(_("Описание (AZ)"), blank=True, default="")
    category = models.ForeignKey(
        "catalog.Category",
        on_delete=models.PROTECT,
        db_column="category",
        to_field="code",
        verbose_name=_("Категория"),
    )
    subcategory = models.ForeignKey(
        "catalog.Subcategory",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name=_("Подкатегория"),
    )

    age_from = models.PositiveSmallIntegerField(_("Возраст от"), null=True, blank=True)
    age_to = models.PositiveSmallIntegerField(_("Возраст до"), null=True, blank=True)
    age_open_ended = models.BooleanField(
        _("Без верхней границы возраста"),
        default=False,
        help_text=_("Например: 3+; для всех возрастов укажите возраст «от» 0."),
    )
    age_varies_by_program = models.BooleanField(
        _("Возраст зависит от программы"),
        default=False,
        db_default=False,
        help_text=_("Укажите общий возрастной диапазон для поиска. Для отдельных спектаклей, занятий или программ ограничения могут отличаться."),
    )
    offers_adult_classes = models.BooleanField(_("Также есть занятия для взрослых"), default=False)

    city = models.CharField(_("Город"), max_length=100, blank=True, default="", editable=False)
    location_resolution_status = models.CharField(max_length=32, default="legacy", editable=False)
    location_dataset_version = models.CharField(max_length=64, blank=True, default="", editable=False)
    district = models.CharField(_("Регион / район"), max_length=100, blank=True)
    metro = models.CharField(_("Метро"), max_length=100, blank=True)
    address = models.CharField(_("Адрес"), max_length=255, blank=True)

    phone1 = models.CharField(_("Телефон 1"), max_length=50, blank=True)
    phone2 = models.CharField(_("Дополнительный телефон"), max_length=50, blank=True, default="")
    phone3 = models.CharField(_("Ещё один телефон"), max_length=50, blank=True, default="")
    administration_name = models.CharField(_("Ответственная организация"), max_length=255, blank=True, default="", db_default="")
    administration_phone = models.CharField(_("Официальный телефон организации"), max_length=50, blank=True, default="", db_default="")
    phone_country = models.CharField(_("Страна номера"), max_length=2, default="AZ", db_default="AZ")
    whatsapp_mode = models.CharField(
        _("WhatsApp"), max_length=10, default="legacy", db_default="legacy",
        choices=[("legacy", _("Совместимость со старой карточкой")),
                 ("same", _("WhatsApp совпадает с телефоном")),
                 ("separate", _("Отдельный номер WhatsApp")),
                 ("none", _("WhatsApp отсутствует"))],
    )
    whatsapp_number = models.CharField(_("Номер WhatsApp"), max_length=50, blank=True, default="", db_default="")
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="managed_places",
        verbose_name=_("Владелец карточки"),
        null=True,
        blank=True,
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="created_places",
        verbose_name=_("Кто добавил"),
        null=True,
        blank=True,
    )
    # Stage05 foundations; legacy readers/writers are not switched to these fields.
    organization = models.ForeignKey("catalog.Organization", null=True, blank=True, on_delete=models.PROTECT, related_name="places", editable=False)
    organization_relationship_kind = models.CharField(max_length=16, choices=[('business', _('Бизнес')), ('informational', _('Информационная связь'))], null=True, blank=True, editable=False)
    organization_join_place_ownership_version = models.PositiveBigIntegerField(null=True, blank=True, editable=False)
    organization_join_org_ownership_version = models.PositiveBigIntegerField(null=True, blank=True, editable=False)
    confirmed_location = models.ForeignKey("catalog.Location", null=True, blank=True, on_delete=models.PROTECT, related_name="places", editable=False)
    venue_confirmed_at = models.DateTimeField(null=True, blank=True, editable=False)
    content_version = models.PositiveBigIntegerField(default=1, editable=False)
    ownership_version = models.PositiveBigIntegerField(default=1, editable=False)
    nature = models.CharField(max_length=16, choices=PlaceNature.choices, null=True, blank=True, editable=False)
    nature_approved_at = models.DateTimeField(null=True, blank=True, editable=False)
    operating_state = models.CharField(max_length=8, choices=OperatingState.choices, null=True, blank=True, editable=False)
    operating_state_approved_at = models.DateTimeField(null=True, blank=True, editable=False)
    cover_photo = models.FileField(_("Фото для шапки"), upload_to="places/covers/", blank=True, null=True)
    photo = models.FileField(_("Фото"), upload_to="places/", blank=True, null=True)
    instagram = models.CharField(_("Instagram"), max_length=255, blank=True)
    website = models.URLField(_("Сайт"), blank=True)
    public_links = models.JSONField(_("Дополнительные ссылки"), default=list, db_default=[], blank=True, validators=[validate_public_links])
    schedule = models.TextField(_("Расписание"), blank=True)
    schedule_mode = models.CharField(
        _("Тип расписания"),
        max_length=20,
        choices=SCHEDULE_MODE_CHOICES,
        default=SCHEDULE_MODE_REGULAR,
    )
    schedule_note_az = models.TextField(_("Примечание к расписанию (AZ)"), blank=True, default="")
    schedule_note_ru = models.TextField(_("Примечание к расписанию (RU)"), blank=True, default="")
    schedule_note_en = models.TextField(_("Примечание к расписанию (EN)"), blank=True, default="")
    lesson_duration_minutes = models.PositiveSmallIntegerField(_("Длительность урока (мин)"), null=True, blank=True)
    lesson_format = models.CharField(_("Формат занятий"), max_length=16, choices=LESSON_FORMAT_CHOICES, blank=True, default="")
    lessons_per_week = models.PositiveSmallIntegerField(_("Занятий в неделю"), null=True, blank=True)
    lessons_per_month = models.PositiveSmallIntegerField(_("Занятий в месяц"), null=True, blank=True)
    pricing_plans_legacy = models.JSONField(_("Старые тарифы JSON"), default=list, blank=True, db_column="pricing_plans")
    is_temporary = models.BooleanField(_("Временное мероприятие"), default=False)
    temporary_start = models.DateTimeField(_("Начало мероприятия"), null=True, blank=True)
    temporary_end = models.DateTimeField(_("Окончание мероприятия"), null=True, blank=True)
    lat = models.FloatField(_("Широта"), null=True, blank=True)
    lng = models.FloatField(_("Долгота"), null=True, blank=True)

    price_mode = models.CharField(
        _("Режим цены"),
        max_length=32,
        choices=PRICE_MODE_CHOICES,
        default=PRICE_MODE_TARIFFS,
        db_index=True,
    )
    price_from = models.DecimalField(_("Цена от"), max_digits=10, decimal_places=2, null=True, blank=True)
    price_to = models.DecimalField(_("Цена до"), max_digits=10, decimal_places=2, null=True, blank=True)
    price_per_lesson = models.DecimalField(_("Цена за 1 урок"), max_digits=10, decimal_places=2, null=True, blank=True)
    price_per_month = models.DecimalField(_("Цена за месяц"), max_digits=10, decimal_places=2, null=True, blank=True)
    price_per_8_lessons = models.DecimalField(_("Цена за 8 уроков"), max_digits=10, decimal_places=2, null=True, blank=True)
    extra_conditions = models.TextField(_("Дополнительные условия"), blank=True)
    additional_info = models.TextField(_("Дополнительная информация"), blank=True)
    extra_conditions_az = models.TextField(_("Дополнительные условия (AZ)"), blank=True, default="")
    extra_conditions_ru = models.TextField(_("Дополнительные условия (RU)"), blank=True, default="")
    extra_conditions_en = models.TextField(_("Дополнительные условия (EN)"), blank=True, default="")
    additional_info_az = models.TextField(_("Дополнительная информация (AZ)"), blank=True, default="")
    additional_info_ru = models.TextField(_("Дополнительная информация (RU)"), blank=True, default="")
    additional_info_en = models.TextField(_("Дополнительная информация (EN)"), blank=True, default="")
    custom_price_badge_az = models.CharField(_("Надпись цены на карточке (AZ)"), max_length=120, blank=True, default="")
    custom_price_badge_ru = models.CharField(_("Надпись цены на карточке (RU)"), max_length=120, blank=True, default="")
    custom_price_badge_en = models.CharField(_("Надпись цены на карточке (EN)"), max_length=120, blank=True, default="")
    likes_count = models.PositiveIntegerField(_("Лайки"), default=0)
    rating_avg = models.FloatField(_("Средний рейтинг"), default=0)
    rating_count = models.PositiveIntegerField(_("Количество отзывов"), default=0)
    is_home_recommended = models.BooleanField(
        _("Показывать в рекомендациях на главной"),
        default=False,
        db_index=True,
    )
    home_recommended_order = models.PositiveSmallIntegerField(
        _("Порядок в рекомендациях"),
        default=0,
        help_text=_("Меньшее число показывается раньше. На главной выводятся максимум четыре места."),
    )

    is_active = models.BooleanField(_("Активно"), default=True)
    is_verified = models.BooleanField(_("Проверено"), default=False, editable=False)
    status = models.CharField(_("Статус модерации"), max_length=16, choices=STATUS_CHOICES, default=STATUS_PUBLISHED, db_index=True)
    submitted_at = models.DateTimeField(_("Отправлено на модерацию"), null=True, blank=True, db_index=True)
    needs_changes_at = models.DateTimeField(_("Возвращено на доработку"), null=True, blank=True)
    moderated_at = models.DateTimeField(_("Решение модератора"), null=True, blank=True)
    moderated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="moderated_places")
    rejection_reason = models.TextField(_("Причина отклонения"), blank=True, default="")
    last_verified_at = models.DateTimeField(_("Информация проверена"), null=True, blank=True, db_index=True)
    published_at = models.DateTimeField(_("Опубликовано"), null=True, blank=True, db_index=True)
    deleted_at = models.DateTimeField(_("Удалено"), null=True, blank=True, db_index=True)
    deleted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="deleted_places",
        verbose_name=_("Удалил"),
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(_("Обновлено"), auto_now=True)

    def _normalize_lang(self, lang):
        if not lang:
            lang = get_language() or settings.LANGUAGE_CODE or "az"
        return lang.split("-")[0]

    def __init__(self, *args, **kwargs):
        category = kwargs.get("category")
        if isinstance(category, str):
            kwargs["category_id"] = kwargs.pop("category")

        subcategory = kwargs.get("subcategory")
        if isinstance(subcategory, str):
            kwargs["subcategory_id"] = kwargs.pop("subcategory")

        super().__init__(*args, **kwargs)

    def name_i18n(self, lang=None):
        lang = self._normalize_lang(lang)
        if lang == "en":
            return self.name_en or self.name_ru or self.name
        if lang == "az":
            return self.name_az or self.name_ru or self.name
        return self.name_ru or self.name

    def description_i18n(self, lang=None):
        lang = self._normalize_lang(lang)
        return getattr(self, f"description_{lang}", "") or ""

    def address_i18n(self, lang=None):
        from catalog.services.locations import localize_address_text

        return localize_address_text(self.address, self._normalize_lang(lang))

    def district_i18n(self, lang=None):
        if not self.district:
            return ""
        from catalog.services.locations import get_location_translation

        return get_location_translation(self.district, self._normalize_lang(lang))

    def metro_i18n(self, lang=None):
        if not self.metro:
            return ""
        from catalog.services.locations import get_metro_translation

        return get_metro_translation(self.metro, self._normalize_lang(lang))

    @property
    def safe_photo_size(self):
        if not self.photo:
            return 0
        try:
            return self.photo.size
        except Exception:
            return 0

    def instagram_url(self):
        value = (self.instagram or "").strip()
        from catalog.services.place_social_profiles import instagram_profile_url
        try:
            return instagram_profile_url(value)
        except ValidationError:
            # Keep the historical fallback for untouched legacy card values.
            pass
        if not value:
            return ""
        if value.startswith(("http://", "https://")):
            return value
        if value.startswith(("instagram.com/", "www.instagram.com/")):
            return f"https://{value}"
        if "instagram.com/" in value:
            return f"https://{value.lstrip('/')}"
        return f"https://instagram.com/{value.lstrip('@')}"

    @property
    def instagram_handle(self):
        value = (self.instagram or "").strip()
        if not value:
            return ""
        cleaned = value.rstrip("/")
        if "/" in cleaned:
            cleaned = cleaned.split("/")[-1]
        cleaned = cleaned.lstrip("@")
        return f"@{cleaned}" if cleaned else ""

    def website_url(self):
        value = (self.website or "").strip()
        if not value:
            return ""
        if value.startswith(("http://", "https://")):
            return value
        return f"https://{value}"

    def gallery_files(self):
        files = []
        seen = set()

        def add_file(file_field):
            if self._public_file_exists(file_field):
                name = file_field.name
                if name not in seen:
                    seen.add(name)
                    files.append(file_field)

        add_file(self.photo)
        if not files:
            add_file(self.cover_photo)
        for item in self.gallery.order_by("order", "id"):
            add_file(item.image)
        return files

    def _public_file_exists(self, file_field) -> bool:
        name = getattr(file_field, "name", "") if file_field else ""
        if not name:
            return False
        cache = getattr(self, "_public_file_exists_cache", None)
        if cache is None:
            cache = {}
            self._public_file_exists_cache = cache
        if name not in cache:
            try:
                cache[name] = bool(file_field.storage.exists(name))
            except (OSError, ValueError):
                cache[name] = False
        return cache[name]

    @property
    def public_image_file(self):
        if self._public_file_exists(self.photo):
            return self.photo
        if self._public_file_exists(self.cover_photo):
            return self.cover_photo
        return None

    @property
    def public_image_url(self) -> str:
        image = self.public_image_file
        return image.url if image else ""

    @property
    def has_public_image(self) -> bool:
        return self.public_image_file is not None

    @property
    def age_display(self) -> str:
        from catalog.services.age_display import format_age_range
        return format_age_range(self.age_from, self.age_to)

    @property
    def age_public_label(self) -> str:
        age = self.age_display
        return translate("Ориентировочно %(age)s") % {"age": age} if age and self.age_varies_by_program else age

    @property
    def age_program_hint(self) -> str:
        return translate("Возраст зависит от программы") if self.age_varies_by_program and self.age_display else ""

    @property
    def age_program_note(self) -> str:
        if not self.age_varies_by_program or not self.age_display:
            return ""
        return translate("Указан ориентировочный возраст. Возраст зависит от программы, спектакля или занятия — уточните ограничения перед посещением.")

    def clean(self):
        super().clean()
        errors = {}
        import math
        if (self.lat is None) != (self.lng is None):
            errors["lat"] = _("Укажите обе координаты.")
        for field, limit in (("lat", 90), ("lng", 180)):
            value = getattr(self, field)
            if value is not None and (not math.isfinite(value) or not -limit <= value <= limit):
                errors[field] = _("Координата вне допустимого диапазона.")
        if self.age_from is not None and self.age_to is not None and self.age_from > self.age_to:
            errors["age_to"] = _("Возраст «до» не может быть меньше возраста «от».")
        if self.offers_adult_classes and (self.age_from is None or (self.age_to is None and not self.age_open_ended)):
            errors["offers_adult_classes"] = _(
                "Сначала укажите детский возрастной диапазон. Место не может быть только для взрослых."
            )
        if errors:
            raise ValidationError(errors)

    @property
    def pricing_plans(self):
        pending = getattr(self, "_pending_pricing_plans", None)
        if pending is not None:
            return pending
        if not self.pk:
            return self.pricing_plans_legacy or []
        from catalog.services.pricing_plans import serialize_pricing_plans
        plans = list(self.pricing_plan_records.all())
        if plans:
            return serialize_pricing_plans(plans)
        # Once a Place has grouped tariffs, stale legacy JSON must not be
        # offered back to the direct-only v1 editor as new tariffs.
        from catalog.models import PricingPlan
        if PricingPlan.objects.filter(offering_group__activity__place_id=self.pk).exists():
            return []
        return self.pricing_plans_legacy or []

    @pricing_plans.setter
    def pricing_plans(self, value):
        self._pending_pricing_plans = value or []

    @property
    def price_range_display(self) -> str:
        from catalog.services.pricing_plans import build_public_price_summary
        return build_public_price_summary(self, self._normalize_lang(None))["label"]

    @property
    def lesson_duration_display(self) -> str:
        if not self.lesson_duration_minutes:
            return ""
        return _("%(minutes)s мин") % {"minutes": self.lesson_duration_minutes}

    @property
    def card_price_badge(self) -> str:
        return self.price_range_display

    @property
    def card_price_badge_label(self) -> str:
        return ""

    @property
    def card_price_badge_value(self) -> str:
        return self.price_range_display

    @property
    def card_price_badge_currency(self) -> str:
        return ""

    @property
    def pricing_options(self) -> list[tuple[str, str]]:
        from catalog.services.pricing_plans import format_price_amount
        options: list[tuple[str, str]] = []
        if self.price_per_lesson is not None:
            options.append((str(_("1 урок")), _localized_free_label(self._normalize_lang(None)) if self.price_per_lesson == 0 else f"{format_price_amount(self.price_per_lesson)} AZN"))
        if self.price_per_month is not None:
            options.append((str(_("1 месяц")), _localized_free_label(self._normalize_lang(None)) if self.price_per_month == 0 else f"{format_price_amount(self.price_per_month)} AZN"))
        if self.price_per_8_lessons is not None:
            options.append((str(_("8 уроков")), _localized_free_label(self._normalize_lang(None)) if self.price_per_8_lessons == 0 else f"{format_price_amount(self.price_per_8_lessons)} AZN"))
        if self.price_range_display:
            options.append((str(_("Диапазон цены")), self.price_range_display))
        return options

    @property
    def phone_numbers(self) -> list[str]:
        """Unique non-empty phone numbers in the order shown to visitors."""
        numbers: list[str] = []
        for phone in (self.phone1, self.phone2, self.phone3):
            normalized = (phone or "").strip()
            if normalized and normalized not in numbers:
                numbers.append(normalized)
        return numbers

    def _localized_text(self, prefix: str, lang: str | None = None) -> str:
        language = self._normalize_lang(lang)
        localized = getattr(self, f"{prefix}_{language}", "") or ""
        if localized:
            return localized
        return (getattr(self, prefix, "") or "") if language == "ru" else ""

    def extra_conditions_i18n(self, lang: str | None = None) -> str:
        return self._localized_text("extra_conditions", lang)

    def additional_info_i18n(self, lang: str | None = None) -> str:
        return self._localized_text("additional_info", lang)

    @property
    def safe_public_links(self):
        from catalog.services.place_public_links import normalize_public_links
        from django.core.exceptions import ValidationError
        try:return normalize_public_links(self.public_links)
        except ValidationError:return []

    @property
    def has_more_details(self) -> bool:
        return any(
            (
                self.address,
                self.phone1,
                self.phone2,
                self.phone3,
                self.instagram,
                self.website,
                self.public_links,
                self.has_schedule_content,
                self.lesson_duration_minutes is not None,
                self.price_per_lesson is not None,
                self.price_per_month is not None,
                self.price_per_8_lessons is not None,
                self.lesson_format,
                self.lessons_per_week is not None,
                self.lessons_per_month is not None,
                self.pricing_plans,
                self.extra_conditions,
                self.additional_info,
                self.extra_conditions_az,
                self.extra_conditions_ru,
                self.extra_conditions_en,
                self.additional_info_az,
                self.additional_info_ru,
                self.additional_info_en,
                self.price_from is not None,
                self.price_to is not None,
            )
        )

    @property
    def has_structured_schedule(self) -> bool:
        if not getattr(self, "pk", None):
            return False
        rows = getattr(self, "_public_schedule_rows", None)
        if rows is not None:
            return bool(rows)
        return self.schedule_days.exists()

    @property
    def has_schedule_content(self) -> bool:
        return (
            self.schedule_mode != self.SCHEDULE_MODE_REGULAR
            or self.has_structured_schedule
            or bool((self.schedule or "").strip())
        )

    def schedule_note_i18n(self, lang=None) -> str:
        return self._localized_text("schedule_note", lang)

    @property
    def schedule_rows(self) -> list[dict[str, object]]:
        from catalog.services.place_schedule import build_public_schedule_rows

        return build_public_schedule_rows(self, self._normalize_lang(None))

    @property
    def schedule_summary(self) -> str:
        from catalog.services.place_schedule import build_public_schedule_summary

        return build_public_schedule_summary(self, self._normalize_lang(None))

    @property
    def has_coordinates(self) -> bool:
        return self.lat is not None and self.lng is not None

    @property
    def is_deleted(self) -> bool:
        return self.deleted_at is not None

    @property
    def is_public(self) -> bool:
        """Whether the card has an active published state.

        Catalog-quality visibility is deliberately checked by
        ``public_place_queryset``. Keeping this property state-only avoids a
        database query each time templates render a card.
        """

        return self.is_active and self.status == self.STATUS_PUBLISHED and not self.is_deleted

    @property
    def publication_state(self) -> str:
        if self.is_deleted:
            return "deleted"
        if self.is_public:
            return "published"
        if self.status == self.STATUS_PENDING:
            return "pending"
        if self.status == self.STATUS_REJECTED:
            return "rejected"
        if self.status == self.STATUS_PUBLISHED and not self.is_active:
            return "unpublished"
        return "draft"

    @property
    def is_map_ready(self) -> bool:
        return self.is_public and self.has_coordinates

    @property
    def map_readiness_reason(self) -> str:
        if self.is_deleted:
            return "deleted"
        if not self.has_coordinates:
            return "missing_coordinates"
        if not self.is_active:
            return "inactive"
        return "ready"

    def soft_delete(self, *, deleted_by=None) -> bool:
        if self.is_deleted and not self.is_active and self.deleted_by_id == getattr(deleted_by, "pk", None):
            return False

        self.deleted_at = timezone.now()
        self.deleted_by = deleted_by
        self.is_active = False
        self.save(update_fields=["deleted_at", "deleted_by", "is_active", "updated_at"])
        return True

    def restore_from_deleted(self, *, activate: bool = False) -> bool:
        if not self.is_deleted and (self.is_active or not activate):
            return False

        self.deleted_at = None
        self.deleted_by = None
        self.is_active = bool(activate)
        self.save(update_fields=["deleted_at", "deleted_by", "is_active", "updated_at"])
        return True

    def __str__(self):
        return self.name_i18n()

    def get_category_display(self):
        if not self.category_id:
            return ""
        return str(self.category)

    @property
    def category_code(self):
        return self.category_id

    def get_absolute_url(self):
        from catalog.services.place_urls import place_path_for_language
        from django.utils.translation import get_language
        return place_path_for_language(self, get_language())

    def _build_unique_slug(self):
        from catalog.services.slugs import build_unique_ascii_slug

        source = self.name_az or self.name_en or self.name_ru or self.name or "place"
        return build_unique_ascii_slug(
            Place,
            source,
            fallback="place",
            instance_pk=self.pk,
        )

    def save(self, *args, **kwargs):
        from catalog.services.place_urls import populate_missing_place_slugs, prepare_place_public_slugs

        update_fields = kwargs.get('update_fields')
        if update_fields is not None:
            update_fields = set(update_fields)
            if not update_fields:
                return
            kwargs['update_fields'] = update_fields
        using = kwargs.get('using') or router.db_for_write(type(self), instance=self)
        with transaction.atomic(using=using):
            previous = None
            organization_anchor = None
            authorized = self.pk and getattr(self, '_authorized_actor_id', None) is not None
            if authorized:
                # Network permission depends on Organization ownership. Serialize
                # its revocation before acquiring the Place lock, as join/detach do.
                organization_anchor = type(self).objects.using(using).filter(pk=self.pk).values('organization_id').first()
                if organization_anchor and organization_anchor['organization_id'] is not None:
                    from catalog.models.catalog_structure import Organization
                    Organization.objects.using(using).select_for_update().get(pk=organization_anchor['organization_id'])
            if self.pk:
                previous = type(self).objects.using(using).select_for_update().filter(pk=self.pk).first()
            if authorized and previous is not None and organization_anchor != {'organization_id': previous.organization_id}:
                from django.core.exceptions import ValidationError
                raise ValidationError('Organization changed concurrently; reload and retry.')
            from catalog.services.catalog_structure import preserve_place_structure
            preserve_place_structure(self, previous, kwargs)
            from catalog.services.moderation_sla import prepare_moderation_save
            prepare_moderation_save(self, kwargs, previous=previous)
            update_fields = kwargs.get('update_fields')
            # Rating refreshes happen on public GETs. Only content saves may
            # initialize URLs; unrelated partial saves must leave them alone.
            url_content_fields = {'name', 'name_az', 'name_ru', 'name_en', 'slug_az', 'slug_ru', 'slug_en'}
            changed = set()
            if previous is None or update_fields is None or update_fields & url_content_fields:
                changed = populate_missing_place_slugs(self, update_fields=update_fields, previous=previous)
            if update_fields is not None:
                kwargs['update_fields'] = update_fields | changed
            from catalog.services.location_assignment import prepare_place_location
            location_fields, location_audit = prepare_place_location(
                self, previous=previous, update_fields=update_fields, using=using)
            if update_fields is not None:
                kwargs['update_fields'] |= location_fields
            public_url_fields = prepare_place_public_slugs(
                self, previous=previous, update_fields=update_fields, using=using)
            if update_fields is not None:
                kwargs['update_fields'] |= public_url_fields
            kwargs['using'] = using
            result = self._save_place(*args, **kwargs)
            if location_audit:
                self.location_overrides.using(using).create(place=self, **location_audit)
                del self._location_override_request
            return result

    def _save_place(self, *args, **kwargs):
        pending_pricing = getattr(self, "_pending_pricing_plans", None)
        update_fields = kwargs.get("update_fields")
        if update_fields is not None and "pricing_plans" in update_fields:
            concrete_fields = set(update_fields) - {"pricing_plans"}
            if concrete_fields:
                kwargs["update_fields"] = concrete_fields
            else:
                kwargs.pop("update_fields")
        if not self.slug:
            self.slug = self._build_unique_slug()
        if self.district:
            from catalog.services.locations import normalize_to_key
            self.district = normalize_to_key(self.district)
        super().save(*args, **kwargs)
        if pending_pricing is not None:
            from catalog.services.pricing_plans import replace_place_pricing_plans
            replace_place_pricing_plans(self, pending_pricing)
            del self._pending_pricing_plans

    def refresh_rating_stats(self):
        from catalog.services.content_quality import public_review_queryset
        stats = public_review_queryset(self.reviews.all()).aggregate(avg=Avg("rating"), cnt=Count("id"))
        self.rating_avg = float(stats.get("avg") or 0.0)
        self.rating_count = int(stats.get("cnt") or 0)
        self.save(update_fields=["rating_avg", "rating_count"])

    class Meta:
        ordering = ("-created_at",)
        constraints = [
            models.CheckConstraint(condition=Q(content_version__gte=1, ownership_version__gte=1), name="place_structure_versions_positive"),
            models.CheckConstraint(condition=(Q(organization_relationship_kind__isnull=True, organization_join_place_ownership_version__isnull=True, organization_join_org_ownership_version__isnull=True) | Q(organization__isnull=False, organization_relationship_kind__isnull=False, organization_relationship_kind__in=('business', 'informational'), organization_join_place_ownership_version__isnull=False, organization_join_place_ownership_version__gte=1, organization_join_org_ownership_version__isnull=False, organization_join_org_ownership_version__gte=1)), name='place_affiliation_confirmation_pair'),
            models.CheckConstraint(condition=(Q(nature__isnull=True, nature_approved_at__isnull=True) | Q(nature__isnull=False, nature__in=PlaceNature.values, nature_approved_at__isnull=False)), name="place_nature_approval_pair"),
            models.CheckConstraint(condition=(Q(operating_state__isnull=True, operating_state_approved_at__isnull=True) | Q(operating_state__isnull=False, operating_state__in=OperatingState.values, operating_state_approved_at__isnull=False)), name="place_operating_approval_pair"),
            models.CheckConstraint(condition=(Q(confirmed_location__isnull=True, venue_confirmed_at__isnull=True) | Q(confirmed_location__isnull=False, venue_confirmed_at__isnull=False)), name="place_venue_confirmation_pair"),
        ]

        permissions = [("override_place_location", "Can override coordinate-based place location")]
        verbose_name = _("Постоянное место")
        verbose_name_plural = _("Постоянные места")


class PlacePhoto(models.Model):
    place = models.ForeignKey(Place, on_delete=models.CASCADE, related_name="gallery", verbose_name=_("Место"))
    image = models.FileField(_("Фото"), upload_to="places/gallery/")
    caption = models.CharField(_("Подпись"), max_length=255, blank=True)
    order = models.PositiveIntegerField(_("Порядок"), default=0)

    class Meta:
        ordering = ("order", "id")
        verbose_name = _("Фото галереи")
        verbose_name_plural = _("Фото галереи")

    @property
    def safe_image_size(self):
        if not self.image:
            return 0
        try:
            return self.image.size
        except Exception:
            return 0

    def __str__(self):
        return f"{self.place.name_i18n()} #{self.order}"


class PlaceScheduleDay(models.Model):
    WEEKDAY_CHOICES = (
        ("mon", _("Понедельник")),
        ("tue", _("Вторник")),
        ("wed", _("Среда")),
        ("thu", _("Четверг")),
        ("fri", _("Пятница")),
        ("sat", _("Суббота")),
        ("sun", _("Воскресенье")),
    )

    place = models.ForeignKey(Place, on_delete=models.CASCADE, related_name="schedule_days", verbose_name=_("Место"))
    weekday = models.CharField(_("День недели"), max_length=3, choices=WEEKDAY_CHOICES)
    is_closed = models.BooleanField(_("Закрыто"), default=True)
    is_24_hours = models.BooleanField(_("24 часа"), default=False)
    order = models.PositiveSmallIntegerField(_("Порядок"), default=0)

    class Meta:
        ordering = ("order", "id")
        verbose_name = _("День расписания")
        verbose_name_plural = _("Дни расписания")
        constraints = [
            models.UniqueConstraint(fields=("place", "weekday"), name="unique_place_schedule_weekday"),
        ]

    def __str__(self):
        return f"{self.place} · {self.get_weekday_display()}"


class PlaceScheduleInterval(models.Model):
    schedule_day = models.ForeignKey(
        PlaceScheduleDay,
        on_delete=models.CASCADE,
        related_name="intervals",
        verbose_name=_("День расписания"),
    )
    start_time = models.TimeField(_("Начало"))
    end_time = models.TimeField(_("Окончание"))
    order = models.PositiveSmallIntegerField(_("Порядок"), default=0)

    class Meta:
        ordering = ("order", "id")
        verbose_name = _("Интервал расписания")
        verbose_name_plural = _("Интервалы расписания")

    def __str__(self):
        return f"{self.schedule_day} · {self.start_time:%H:%M}-{self.end_time:%H:%M}"


class Event(models.Model):
    STATUS_DRAFT = "draft"
    STATUS_PENDING = "pending"
    STATUS_PUBLISHED = "published"
    STATUS_REJECTED = "rejected"
    STATUS_EXPIRED = "expired"
    STATUS_CANCELLED = "cancelled"
    STATUS_CHOICES = [
        (STATUS_DRAFT, _("Черновик")),
        (STATUS_PENDING, _("На модерации")),
        (STATUS_PUBLISHED, _("Опубликовано")),
        (STATUS_REJECTED, _("Отклонено")),
    ]

    PRICE_MODE_CHOICES = [('legacy', _('Прежняя цена')), ('free', _('Бесплатно')),
        ('fixed', _('Фиксированная цена')), ('from', _('Цена от')), ('range', _('Диапазон цен')),
        ('unknown', _('Уточнить стоимость'))]
    REGISTRATION_METHOD_CHOICES = [('phone', _('Телефон')), ('whatsapp', _('WhatsApp')),
        ('link', _('Ссылка для записи'))]

    class TicketAvailability(models.TextChoices):
        IN_STOCK = 'InStock', _('Билеты в наличии')
        SOLD_OUT = 'SoldOut', _('Билеты распроданы')
        PRE_ORDER = 'PreOrder', _('Доступен предзаказ билетов')

    FORMAT_PHYSICAL = 'physical'
    FORMAT_ONLINE = 'online'
    ORGANIZER_RESOLVED = 'resolved'
    ORGANIZER_LEGACY_UNRESOLVED = 'legacy_unresolved'
    OCCURRENCE_SCHEDULED = 'scheduled'
    OCCURRENCE_CANCELLED = 'cancelled'
    OCCURRENCE_RESCHEDULED = 'rescheduled'
    organizer_organization = models.ForeignKey('catalog.Organization', on_delete=models.PROTECT,
        null=True, blank=True, related_name='organized_events')
    organizer_specialist = models.ForeignKey('catalog.Specialist', on_delete=models.PROTECT,
        null=True, blank=True, related_name='organized_events')
    organizer_resolution = models.CharField(max_length=24, default=ORGANIZER_LEGACY_UNRESOLVED,
        choices=((ORGANIZER_RESOLVED, 'Resolved'), (ORGANIZER_LEGACY_UNRESOLVED, 'Legacy unresolved')), editable=False)
    # Attribution on editorial listings does not confer organizer permissions.
    external_organizer_name = models.CharField(_('Имя организатора на сайте'), max_length=255, blank=True, default='', db_default='')
    external_organizer_url = models.URLField(_('Официальный сайт организатора'), max_length=500, blank=True, default='', db_default='')
    event_format = models.CharField(max_length=16, default=FORMAT_PHYSICAL,
        choices=((FORMAT_PHYSICAL, _('Очно')), (FORMAT_ONLINE, _('Онлайн'))))
    # Languages the event is held in, e.g. "az,ru" (see services/event_languages.py).
    languages = models.CharField(_('Языки проведения'), max_length=32, blank=True, default='', db_default='')
    occurrence_state = models.CharField(max_length=16, default=OCCURRENCE_SCHEDULED,
        choices=((OCCURRENCE_SCHEDULED, _('Запланировано')), (OCCURRENCE_CANCELLED, _('Отменено')),
                 (OCCURRENCE_RESCHEDULED, _('Перенесено'))), editable=False)
    occurrence_version = models.PositiveIntegerField(default=0, editable=False)
    venue_label = models.CharField(max_length=255, blank=True, default='')
    venue_snapshot = models.JSONField(default=dict, editable=False)
    legacy_publication_status = models.CharField(max_length=16, blank=True, default='', editable=False)

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="owned_events",
        verbose_name=_("Владелец мероприятия"),
        null=True,
        blank=True,
    )
    related_place = models.ForeignKey(
        Place,
        on_delete=models.SET_NULL,
        related_name="events",
        verbose_name=_("Связанное место"),
        null=True,
        blank=True,
    )
    name = models.CharField(_("Название"), max_length=255)
    slug = models.SlugField(_("Slug"), max_length=255, blank=True, default="", unique=True)
    name_az = models.CharField(_("Название (AZ)"), max_length=255, blank=True, default="")
    name_ru = models.CharField(_("Название (RU)"), max_length=255, blank=True, default="")
    name_en = models.CharField(_("Название (EN)"), max_length=255, blank=True, default="")
    description_az = models.TextField(_("Описание (AZ)"), blank=True, default="")
    description_ru = models.TextField(_("Описание (RU)"), blank=True, default="")
    description_en = models.TextField(_("Описание (EN)"), blank=True, default="")
    category = models.ForeignKey(
        "catalog.Category",
        on_delete=models.PROTECT,
        db_column="category",
        to_field="code",
        verbose_name=_("Категория"),
    )
    start_datetime = models.DateTimeField(_("Начало мероприятия"), null=True, blank=True, db_index=True)
    end_datetime = models.DateTimeField(_("Окончание мероприятия"), null=True, blank=True, db_index=True)
    age_from = models.PositiveSmallIntegerField(_("Возраст от"), null=True, blank=True)
    age_to = models.PositiveSmallIntegerField(_("Возраст до"), null=True, blank=True)
    price_text = models.CharField(_("Цена"), max_length=120, blank=True, default="")
    price_mode = models.CharField(_('Тип цены'), max_length=16, choices=PRICE_MODE_CHOICES, default='legacy', db_default='legacy')
    price_amount = models.DecimalField(_('Цена'), max_digits=10, decimal_places=2, null=True, blank=True)
    price_amount_max = models.DecimalField(_('Цена до'), max_digits=10, decimal_places=2, null=True, blank=True)
    price_currency = models.CharField(_('Валюта'), max_length=3, default='AZN', db_default='AZN', choices=[('AZN', 'AZN'), ('USD', 'USD'), ('EUR', 'EUR')])
    registration_method = models.CharField(_('Способ записи'), max_length=16, choices=REGISTRATION_METHOD_CHOICES, default='phone', db_default='phone')
    whatsapp = models.CharField(_('WhatsApp'), max_length=80, blank=True, default='', db_default='')
    registration_url = models.URLField(_('Ссылка для записи'), max_length=500, blank=True, default='', db_default='')
    ticket_availability = models.CharField(_('Наличие билетов'), max_length=8,
        choices=TicketAvailability.choices, blank=True, default='', db_default='')
    ticket_availability_checked_at = models.DateTimeField(_('Наличие проверено (время Баку)'), null=True, blank=True)
    district = models.CharField(_("Регион / район"), max_length=100, blank=True, default="")
    metro = models.CharField(_("Метро"), max_length=100, blank=True, default="")
    address = models.CharField(_("Адрес"), max_length=255, blank=True, default="")
    lat = models.DecimalField(_("Широта"), max_digits=9, decimal_places=6, null=True, blank=True)
    lng = models.DecimalField(_("Долгота"), max_digits=9, decimal_places=6, null=True, blank=True)
    phone = models.CharField(_("Телефон"), max_length=50, blank=True, default="")
    instagram = models.CharField(_("Instagram"), max_length=255, blank=True, default="")
    website = models.URLField(_("Сайт"), max_length=255, blank=True, default="")
    photo = models.FileField(_("Основное фото"), upload_to="events/", blank=True, null=True)
    # Poster facts (see services/event_images.py): computed at upload, focus set by hand.
    photo_focus_x = models.PositiveSmallIntegerField(_("Фокус афиши X, %"), default=50, db_default=50, validators=[MinValueValidator(0), MaxValueValidator(100)])
    photo_focus_y = models.PositiveSmallIntegerField(_("Фокус афиши Y, %"), default=50, db_default=50, validators=[MinValueValidator(0), MaxValueValidator(100)])
    photo_width = models.PositiveIntegerField(_("Ширина афиши"), null=True, blank=True, editable=False)
    photo_height = models.PositiveIntegerField(_("Высота афиши"), null=True, blank=True, editable=False)
    photo_orientation = models.CharField(_("Ориентация афиши"), max_length=9, blank=True, default="", db_default="", editable=False, choices=IMAGE_ORIENTATION_CHOICES)
    photo_dominant_color = models.CharField(_("Цвет афиши"), max_length=7, blank=True, default="", db_default="", editable=False)
    moderation_note = models.TextField(_("Комментарий для модерации"), blank=True, default="")
    rejection_reason = models.TextField(_("Причина отклонения"), blank=True, default="")
    status = models.CharField(_("Статус модерации"), max_length=16, choices=STATUS_CHOICES, default=STATUS_DRAFT, db_index=True)
    published_at = models.DateTimeField(_("Опубликовано"), null=True, blank=True, db_index=True)
    deleted_at = models.DateTimeField(_("Удалено"), null=True, blank=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(_("Обновлено"), auto_now=True)

    def _normalize_lang(self, lang):
        if not lang:
            lang = get_language() or settings.LANGUAGE_CODE or "az"
        return lang.split("-")[0]

    def __init__(self, *args, **kwargs):
        category = kwargs.get("category")
        if isinstance(category, str):
            kwargs["category_id"] = kwargs.pop("category")

        super().__init__(*args, **kwargs)

    def name_i18n(self, lang=None):
        lang = self._normalize_lang(lang)
        if lang == "en":
            return self.name_en or self.name_az or self.name_ru or self.name
        if lang == "ru":
            return self.name_ru or self.name_az or self.name_en or self.name
        return self.name_az or self.name_ru or self.name_en or self.name

    def description_i18n(self, lang=None):
        from catalog.services.localized_content import localized_content
        return localized_content(self, 'description', self._normalize_lang(lang))['text']

    def public_venue(self, lang=None):
        """Localized approved venue copy; never mutate history or read today's Place."""
        from catalog.services.event_presentation import localize_event_address
        venue = dict(self.venue_snapshot) if isinstance(self.venue_snapshot, dict) else {}
        venue['address'] = localize_event_address(venue.get('address', ''), self._normalize_lang(lang))
        return venue

    def address_i18n(self, lang=None):
        from catalog.services.event_presentation import localize_event_address

        return localize_event_address(self.address, self._normalize_lang(lang))

    @property
    def has_coordinates(self):
        return self.lat is not None and self.lng is not None

    @property
    def language_list(self):
        from catalog.services.event_languages import present
        return present(self.languages)

    @property
    def age_display(self) -> str:
        if self.age_from is not None and self.age_to is not None:
            return f"{self.age_from}-{self.age_to}"
        if self.age_from is not None:
            return f"{self.age_from}+"
        if self.age_to is not None:
            from catalog.services.ui_translation import pgettext
            return pgettext("Event age", "до {age}").format(age=self.age_to)
        return ""

    @property
    def age_public_label(self) -> str:
        if self._normalize_lang(None) == 'ru':
            from catalog.services.event_presentation import russian_event_age_label
            return russian_event_age_label(self.age_from, self.age_to)
        return self.age_display

    @property
    def price_display(self) -> str:
        from catalog.services.event_presentation import price_display
        return price_display(self)

    @property
    def is_free(self):
        from catalog.services.event_presentation import is_free
        return is_free(self)

    @property
    def registration(self):
        from catalog.services.event_presentation import registration
        return registration(self)

    @property
    def has_ended(self) -> bool:
        return bool(self.end_datetime and self.end_datetime <= timezone.now())

    @property
    def is_running_now(self) -> bool:
        if not self.start_datetime or not self.end_datetime:
            return False
        now = timezone.now()
        return self.occurrence_state != self.OCCURRENCE_CANCELLED and self.start_datetime <= now < self.end_datetime

    @property
    def effective_status(self) -> str:
        return self.status

    @property
    def occurrence_status(self) -> str:
        if self.occurrence_state == self.OCCURRENCE_CANCELLED:
            return 'cancelled'
        if self.has_ended:
            return 'completed'
        if self.is_running_now:
            return 'ongoing'
        return 'upcoming'

    @property
    def is_public(self) -> bool:
        return (
            self.status == self.STATUS_PUBLISHED
            and not self.deleted_at
            and bool(self.start_datetime)
            and bool(self.end_datetime)
            and self.end_datetime > self.start_datetime
        )

    def instagram_url(self):
        value = (self.instagram or "").strip()
        if not value:
            return ""
        if value.startswith(("http://", "https://")):
            return value
        if value.startswith(("instagram.com/", "www.instagram.com/")):
            return f"https://{value}"
        if "instagram.com/" in value:
            return f"https://{value.lstrip('/')}"
        return f"https://instagram.com/{value.lstrip('@')}"

    def get_absolute_url(self):
        return reverse("event_detail", kwargs={"slug": self.slug})

    def _build_unique_slug(self, using):
        from django.db import connections
        from catalog.services.event_slugs import available_event_slug, event_slug_base

        connection = connections[using]
        if connection.vendor == 'postgresql':
            # Concurrent creations with the same title must get distinct URLs.
            with connection.cursor() as cursor:
                cursor.execute('SELECT pg_advisory_xact_lock(%s)', [1263359315])
        source = self.slug or self.name_az or self.name_ru or self.name_en or self.name
        events = Event.objects.using(using)
        return available_event_slug(event_slug_base(source), lambda slug: events.filter(slug=slug).exists())

    def save(self, *args, **kwargs):
        if not self.name:
            self.name = self.name_az or self.name_ru or self.name_en or _("Мероприятие")
        from .event_domain import validate_event_domain, validate_event_format_history
        using = kwargs.get('using') or router.db_for_write(type(self), instance=self)
        with transaction.atomic(using=using):
            original = type(self).objects.using(using).select_for_update().filter(pk=self.pk).first() if self.pk else None
            self.slug = original.slug if original else self._build_unique_slug(using)
            validate_event_format_history(self, original)
            implicit = set()
            if original and original.ticket_availability_checked_at:
                update_fields = kwargs.get('update_fields')
                fields = {'start_datetime', 'end_datetime', 'registration_method', 'registration_url'}
                checked_again = self.ticket_availability_checked_at != original.ticket_availability_checked_at
                if update_fields is not None:
                    fields.intersection_update(update_fields)
                    checked_again = checked_again and 'ticket_availability_checked_at' in update_fields
                if not checked_again and any(getattr(self, field) != getattr(original, field) for field in fields):
                    self.ticket_availability = ''
                    self.ticket_availability_checked_at = None
                    implicit.update(('ticket_availability', 'ticket_availability_checked_at'))
            if self.organizer_organization_id or self.organizer_specialist_id:
                self.organizer_resolution = self.ORGANIZER_RESOLVED
                implicit.add('organizer_resolution')
            if self.event_format == self.FORMAT_ONLINE:
                for name in ('related_place', 'lat', 'lng'):
                    setattr(self, name, None)
                for name in ('venue_label', 'address', 'district', 'metro'):
                    setattr(self, name, '')
                self.venue_snapshot = {}
                implicit.update(('related_place', 'lat', 'lng', 'venue_label', 'address', 'district', 'metro', 'venue_snapshot'))
            if self.status == self.STATUS_PUBLISHED:
                if self.published_at is None and (original is None or original.status != self.STATUS_PUBLISHED):
                    self.published_at = timezone.now()
                    implicit.add('published_at')
                if self.event_format == self.FORMAT_PHYSICAL and not self.venue_snapshot:
                    from catalog.services.event_domain import capture_venue_snapshot
                    self.venue_snapshot = capture_venue_snapshot(self)
                    implicit.add('venue_snapshot')
            validate_event_domain(self, original)
            if kwargs.get('update_fields') is not None:
                kwargs['update_fields'] = set(kwargs['update_fields']) | implicit
            super().save(*args, **kwargs)

    def clean(self):
        super().clean()
        from .event_domain import validate_event_domain, validate_event_format_history
        using = self._state.db or router.db_for_read(type(self), instance=self)
        original = type(self).objects.using(using).filter(pk=self.pk).first() if self.pk else None
        validate_event_format_history(self, original)
        validate_event_domain(self)
        from catalog.services.event_presentation import detail_errors
        errors = detail_errors(self, original=original)
        if errors:
            from django.core.exceptions import ValidationError
            raise ValidationError(errors)

    def __str__(self):
        return self.name_i18n()

    def get_category_display(self):
        if not self.category_id:
            return ""
        return str(self.category)

    @property
    def category_code(self):
        return self.category_id

    class Meta:
        ordering = ("start_datetime", "-created_at")
        constraints = [
            models.CheckConstraint(condition=Q(price_mode__in=('legacy', 'free', 'fixed', 'from', 'range', 'unknown')), name='event_valid_price_mode'),
            models.CheckConstraint(condition=Q(registration_method__in=('phone', 'whatsapp', 'link')), name='event_valid_registration'),
            models.CheckConstraint(condition=Q(price_amount__isnull=True) | Q(price_amount__gte=0), name='event_price_nonnegative'),
            models.CheckConstraint(condition=Q(price_amount_max__isnull=True) | Q(price_amount_max__gte=0), name='event_price_max_nonnegative'),
            models.CheckConstraint(condition=~Q(price_mode__in=('fixed', 'from', 'range')) | Q(price_amount__isnull=False), name='event_typed_price_required'),
            models.CheckConstraint(condition=~Q(price_mode='range') | (Q(price_amount_max__isnull=False) & Q(price_amount_max__gte=models.F('price_amount'))), name='event_price_ordered_range'),
            models.CheckConstraint(condition=(
                Q(organizer_resolution='resolved', organizer_organization__isnull=False, organizer_specialist__isnull=True)
                | Q(organizer_resolution='resolved', organizer_organization__isnull=True, organizer_specialist__isnull=False)
                | Q(organizer_resolution='legacy_unresolved', organizer_organization__isnull=True, organizer_specialist__isnull=True)
            ), name='event_organizer_xor'),
            models.CheckConstraint(condition=Q(event_format__in=('physical', 'online')), name='event_valid_format'),
            models.CheckConstraint(condition=Q(photo_focus_x__lte=100, photo_focus_y__lte=100), name='event_poster_focus_range'),
            models.CheckConstraint(condition=Q(occurrence_state__in=('scheduled', 'cancelled', 'rescheduled')), name='event_valid_occurrence'),
            models.CheckConstraint(condition=Q(status__in=('draft', 'pending', 'published', 'rejected')), name='event_valid_publication'),
            models.CheckConstraint(condition=(Q(organizer_resolution='legacy_unresolved') | Q(start_datetime__isnull=True)
                | Q(end_datetime__isnull=True) | Q(end_datetime__gt=models.F('start_datetime'))), name='event_resolved_positive_interval'),
            models.CheckConstraint(condition=(~Q(organizer_resolution='resolved', status='published')
                | Q(start_datetime__isnull=False, end_datetime__isnull=False)), name='event_resolved_publication_dates'),
            models.CheckConstraint(condition=(Q(event_format='physical') | Q(related_place__isnull=True,
                lat__isnull=True, lng__isnull=True, address='', district='', metro='', venue_label='', venue_snapshot={})),
                name='event_online_no_geography'),
        ]
        indexes = [
            models.Index(fields=("status", "start_datetime")),
            models.Index(fields=("owner", "status")),
            models.Index(fields=("end_datetime",)),
        ]
        verbose_name = _("Мероприятие")
        verbose_name_plural = _("Мероприятия")


class EventPhoto(models.Model):
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="gallery", verbose_name=_("Мероприятие"))
    image = models.FileField(_("Фото"), upload_to="events/gallery/")
    caption = models.CharField(_("Подпись"), max_length=255, blank=True)
    order = models.PositiveIntegerField(_("Порядок"), default=0)
    focus_x = models.PositiveSmallIntegerField(_("Фокус X, %"), default=50, db_default=50, validators=[MinValueValidator(0), MaxValueValidator(100)])
    focus_y = models.PositiveSmallIntegerField(_("Фокус Y, %"), default=50, db_default=50, validators=[MinValueValidator(0), MaxValueValidator(100)])
    width = models.PositiveIntegerField(_("Ширина"), null=True, blank=True, editable=False)
    height = models.PositiveIntegerField(_("Высота"), null=True, blank=True, editable=False)
    orientation = models.CharField(_("Ориентация"), max_length=9, blank=True, default="", db_default="", editable=False, choices=IMAGE_ORIENTATION_CHOICES)
    dominant_color = models.CharField(_("Основной цвет"), max_length=7, blank=True, default="", db_default="", editable=False)

    class Meta:
        ordering = ("order", "id")
        constraints = [
            models.CheckConstraint(condition=Q(focus_x__lte=100, focus_y__lte=100), name='eventphoto_focus_range'),
        ]
        verbose_name = _("Фото мероприятия")
        verbose_name_plural = _("Фотографии мероприятия")

    def __str__(self):
        return f"{self.event.name_i18n()} #{self.order}"


class PlaceLike(models.Model):
    place = models.ForeignKey(Place, on_delete=models.CASCADE, related_name="place_likes", verbose_name=_("Место"))
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="place_likes",
        verbose_name=_("Пользователь"),
    )
    session_key = models.CharField(_("Сессия"), max_length=64, blank=True, default="", db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("place", "user"),
                name="unique_place_like_per_user",
            ),
        ]
        verbose_name = _("Лайк")
        verbose_name_plural = _("Лайки")

    def save(self, *args, **kwargs):
        self.session_key = (self.session_key or "").strip()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.place_id}:{self.session_key}"


class PlaceReviewsByClub(Place):
    class Meta:
        proxy = True
        verbose_name = _("Рейтинг места")
        verbose_name_plural = _("Рейтинги мест")
