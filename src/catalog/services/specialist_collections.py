"""Localized, curated entry points into the public specialist directory."""

from dataclasses import dataclass
from urllib.parse import urlencode

from django.db.models import Count, Q
from django.http import QueryDict
from django.urls import reverse
from django.utils.functional import Promise
from django.utils.translation import override, pgettext, pgettext_lazy

from catalog.models import Specialist
from catalog.services.specialist_filtering import specialist_format_match
from catalog.services.specialist_subjects import SUBJECTS, TUTOR_CODES


MIN_INDEXABLE_SPECIALISTS = 3


def specialist_directory_copy(language):
    with override(language if language in ("az", "ru", "en") else "az"):
        return (
            pgettext("Specialist directory", "Педагоги и специалисты для детей в Баку"),
            pgettext("Specialist directory", "Педагоги, репетиторы и детские специалисты в Баку"),
            pgettext(
                "Specialist directory",
                "Подберите преподавателя для ребёнка по предмету, возрасту, языку и цене. Сравните анкеты для "
                "очных занятий в Баку, в других городах Азербайджана и онлайн.",
            ),
        )


def public_specialists():
    return Specialist.objects.filter(status=Specialist.STATUS_PUBLISHED, is_active=True)


def filter_specialist_subject(queryset, subject):
    if not subject:
        return queryset
    if subject not in SUBJECTS:
        return queryset.none()
    return queryset.filter(specializations__code=subject)


def filter_specialist_direction(queryset, specialization):
    if specialization == "tutor":
        return queryset.filter(specializations__code__in=TUTOR_CODES)
    if specialization:
        return queryset.filter(specializations__code=specialization)
    return queryset


@dataclass(frozen=True)
class SpecialistCollection:
    slug: str
    specialization: str
    copy: tuple[Promise, Promise]
    subject: str = ""
    region: str = "baku"
    format: str = ""

    def path(self):
        return reverse("specialist_collection", kwargs={"collection_slug": self.slug})

    def params(self, page):
        filters = {
            "specialization": self.specialization, "subject": self.subject,
            "region": self.region, "format": self.format, "page": page,
        }
        return QueryDict(urlencode({key: value for key, value in filters.items() if value}))

    def localized(self, language):
        title, description = self.copy
        with override(language if language in ("az", "ru", "en") else "az"):
            return str(title), str(description)

    def specialists(self, queryset):
        formats = (self.format,) if self.format else ()
        queryset = queryset.filter(specialist_format_match(formats, region=self.region))
        queryset = filter_specialist_subject(queryset, self.subject)
        return filter_specialist_direction(queryset, self.specialization)


SPECIALIST_COLLECTIONS = {
    item.slug: item for item in (
        SpecialistCollection(
            "tutors-baku", "tutor",
            (
                pgettext_lazy("Specialist collection", "Репетиторы для детей в Баку"),
                pgettext_lazy(
                    "Specialist collection",
                    "Подберите репетитора по школьному предмету, району, языку занятий и стоимости урока.",
                ),
            ),
        ),
        SpecialistCollection(
            "english-teachers-baku", "tutor",
            (
                pgettext_lazy("Specialist collection", "Преподаватели английского языка в Баку"),
                pgettext_lazy(
                    "Specialist collection",
                    "Найдите учителя английского для ребёнка. Сравните опыт, возраст учеников, район и стоимость "
                    "занятия.",
                ),
            ),
            subject="english_teacher",
        ),
        SpecialistCollection(
            "math-tutors-baku", "tutor",
            (
                pgettext_lazy("Specialist collection", "Репетиторы по математике в Баку"),
                pgettext_lazy(
                    "Specialist collection",
                    "Подберите преподавателя математики по классу, языку занятий и району. Сравните стоимость и "
                    "опыт.",
                ),
            ),
            subject="math_tutor",
        ),
        SpecialistCollection(
            "online-tutors", "tutor",
            (
                pgettext_lazy("Specialist collection", "Репетиторы онлайн для детей"),
                pgettext_lazy(
                    "Specialist collection",
                    "Выберите онлайн-репетитора по предмету, языку и стоимости. Занимайтесь из Баку или любого "
                    "другого города.",
                ),
            ),
            region="",
            format="online",
        ),
        SpecialistCollection(
            "school-prep-baku", "school_prep_teacher",
            (
                pgettext_lazy("Specialist collection", "Педагоги по подготовке к школе в Баку"),
                pgettext_lazy(
                    "Specialist collection",
                    "Подберите педагога для дошкольника по возрасту, языку занятий и району.",
                ),
            ),
        ),
        SpecialistCollection(
            "primary-school-teachers-baku", "primary_teacher",
            (
                pgettext_lazy("Specialist collection", "Учителя начальных классов в Баку"),
                pgettext_lazy(
                    "Specialist collection",
                    "Найдите педагога для младшего школьника. Сравните языки занятий, расположение и стоимость "
                    "урока.",
                ),
            ),
        ),
        SpecialistCollection(
            "speech-therapists-baku", "speech_therapist",
            (
                pgettext_lazy("Specialist collection", "Детские логопеды в Баку"),
                pgettext_lazy(
                    "Specialist collection",
                    "Сравните опыт логопедов, язык консультаций, возраст детей и расположение. Свяжитесь со "
                    "специалистом через его анкету.",
                ),
            ),
        ),
        SpecialistCollection(
            "child-psychologists-baku", "child_psychologist",
            (
                pgettext_lazy("Specialist collection", "Детские психологи в Баку"),
                pgettext_lazy(
                    "Specialist collection",
                    "Посмотрите, с каким возрастом работает специалист, на каких языках принимает и где проводит "
                    "консультации.",
                ),
            ),
        ),
    )
}


def indexable_specialist_collections(*, tutor_candidates=None):
    public = public_specialists()
    # IN counts each public profile once, even with multiple subjects or locations.
    annotations = {
        f"collection_{index}": Count("pk", filter=Q(pk__in=collection.specialists(public).order_by().values("pk")))
        for index, collection in enumerate(SPECIALIST_COLLECTIONS.values())
    }
    if tutor_candidates is not None:
        tutor_ids = filter_specialist_direction(tutor_candidates, "tutor").order_by().values("pk")
        annotations["tutors"] = Count("pk", filter=Q(pk__in=tutor_ids))

    counts = public.aggregate(**annotations)
    collections = [
        collection for index, collection in enumerate(SPECIALIST_COLLECTIONS.values())
        if counts[f"collection_{index}"] >= MIN_INDEXABLE_SPECIALISTS
    ]
    return collections, counts.get("tutors")
