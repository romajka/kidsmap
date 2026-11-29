"""Localized, curated entry points into the public specialist directory."""

from dataclasses import dataclass
from urllib.parse import urlencode

from django.db.models import Count, Q
from django.http import QueryDict
from django.urls import reverse

from catalog.models import Specialist
from catalog.services.specialist_filtering import specialist_format_match
from catalog.services.specialist_subjects import SUBJECTS, TUTOR_CODES


MIN_INDEXABLE_SPECIALISTS = 3

DIRECTORY_COPY = {
    "ru": (
        "Педагоги и специалисты для детей в Баку",
        "Педагоги, репетиторы и детские специалисты в Баку",
        "Подберите преподавателя для ребёнка по предмету, возрасту, языку и цене. "
        "Сравните анкеты для очных занятий в Баку, в других городах Азербайджана и онлайн.",
    ),
    "az": (
        "Bakıda uşaqlar üçün müəllimlər və mütəxəssislər",
        "Bakıda müəllimlər, repetitorlar və uşaq mütəxəssisləri",
        "Uşağınıza fənn, yaş, dil və qiymətə görə müəllim seçin. "
        "Bakıda və Azərbaycanın digər şəhərlərində əyani, həmçinin onlayn məşğələlərə baxın.",
    ),
    "en": (
        "Teachers and specialists for children in Baku",
        "Teachers, tutors and child specialists in Baku",
        "Find a teacher for your child by subject, age, language and price. "
        "Compare in-person lessons in Baku and other cities in Azerbaijan, or choose online sessions.",
    ),
}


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
    copy: dict[str, tuple[str, str]]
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
        return self.copy.get(language, self.copy["az"])

    def specialists(self, queryset):
        formats = (self.format,) if self.format else ()
        queryset = queryset.filter(specialist_format_match(formats, region=self.region))
        queryset = filter_specialist_subject(queryset, self.subject)
        return filter_specialist_direction(queryset, self.specialization)


SPECIALIST_COLLECTIONS = {
    item.slug: item for item in (
        SpecialistCollection("tutors-baku", "tutor", {
            "ru": ("Репетиторы для детей в Баку", "Подберите репетитора по школьному предмету, району, языку занятий и стоимости урока."),
            "az": ("Bakıda uşaqlar üçün repetitorlar", "Məktəb fənni, rayon, dərsin dili və qiymətinə görə repetitor seçin."),
            "en": ("Tutors for children in Baku", "Compare local tutors by school subject, area, teaching language and lesson price."),
        }),
        SpecialistCollection("english-teachers-baku", "tutor", {
            "ru": ("Преподаватели английского языка в Баку", "Найдите учителя английского для ребёнка. Сравните опыт, возраст учеников, район и стоимость занятия."),
            "az": ("Bakıda ingilis dili müəllimləri", "Uşağınız üçün ingilis dili müəllimi seçin. Təcrübəni, şagirdlərin yaşını, rayonu və dərsin qiymətini müqayisə edin."),
            "en": ("English tutors in Baku", "Find an English teacher for your child. Compare experience, age groups, location and lesson price."),
        }, subject="english_teacher"),
        SpecialistCollection("math-tutors-baku", "tutor", {
            "ru": ("Репетиторы по математике в Баку", "Подберите преподавателя математики по классу, языку занятий и району. Сравните стоимость и опыт."),
            "az": ("Bakıda riyaziyyat repetitorları", "Sinif, tədris dili və rayona görə riyaziyyat müəllimi seçin. Dərsin qiymətini və müəllimin təcrübəsini müqayisə edin."),
            "en": ("Math tutors in Baku", "Find a math tutor by school grade, teaching language and area. Compare prices and experience."),
        }, subject="math_tutor"),
        SpecialistCollection("online-tutors", "tutor", {
            "ru": ("Репетиторы онлайн для детей", "Выберите онлайн-репетитора по предмету, языку и стоимости. Занимайтесь из Баку или любого другого города."),
            "az": ("Uşaqlar üçün onlayn repetitorlar", "Fənnə, dilə və qiymətə görə onlayn repetitor seçin. Bakıdan və ya başqa şəhərdən dərsə qoşulun."),
            "en": ("Online tutors for children", "Find a tutor for remote lessons from Baku or any other city. Compare subjects, languages and prices."),
        }, region="", format="online"),
        SpecialistCollection("school-prep-baku", "school_prep_teacher", {
            "ru": ("Педагоги по подготовке к школе в Баку", "Подберите педагога для дошкольника по возрасту, языку занятий и району."),
            "az": ("Bakıda məktəbə hazırlıq müəllimləri", "Uşağınızın yaşına, dərsin dilinə və rayona görə məktəbə hazırlıq müəllimi seçin."),
            "en": ("School readiness teachers in Baku", "Find a teacher for your preschooler by age group, lesson language and area."),
        }),
        SpecialistCollection("primary-school-teachers-baku", "primary_teacher", {
            "ru": ("Учителя начальных классов в Баку", "Найдите педагога для младшего школьника. Сравните языки занятий, расположение и стоимость урока."),
            "az": ("Bakıda ibtidai sinif müəllimləri", "İbtidai sinif şagirdi üçün müəllim tapın. Tədris dilini, ünvanı və dərsin qiymətini müqayisə edin."),
            "en": ("Primary school teachers in Baku", "Find a teacher for a primary school pupil. Compare teaching languages, locations and lesson prices."),
        }),
        SpecialistCollection("speech-therapists-baku", "speech_therapist", {
            "ru": ("Детские логопеды в Баку", "Сравните опыт логопедов, язык консультаций, возраст детей и расположение. Свяжитесь со специалистом через его анкету."),
            "az": ("Bakıda uşaq loqopedləri", "Loqopedlərin təcrübəsini, qəbul dilini, yaş qruplarını və ünvanını müqayisə edin. Anketdən mütəxəssislə əlaqə saxlayın."),
            "en": ("Speech therapists for children in Baku", "Compare experience, consultation languages, age groups and locations. Contact the specialist through their profile."),
        }),
        SpecialistCollection("child-psychologists-baku", "child_psychologist", {
            "ru": ("Детские психологи в Баку", "Посмотрите, с каким возрастом работает специалист, на каких языках принимает и где проводит консультации."),
            "az": ("Bakıda uşaq psixoloqları", "Psixoloqun hansı yaş qrupu ilə işlədiyini, qəbul dilini və ünvanını öyrənin."),
            "en": ("Child psychologists in Baku", "See which age groups each specialist works with, the languages they consult in and where they see families."),
        }),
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
