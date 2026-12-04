"""Public landing page that invites teachers and child specialists to KidsMap.

The interface copy is translated through gettext. Numbers on the
page come from the database only; nothing is invented. The page follows the
specialists section switch, because its call to action leads into the
specialist workspace, which is unavailable while the section is off.
"""
import json

from django.shortcuts import render
from django.urls import reverse
from django.utils.translation import override, pgettext

from ..controllers.specialist_workspace import SPECIALIZATION_GROUPS
from ..models import Place
from ..services.content_quality import public_place_queryset
from ..services.features import require_specialists_section_enabled
from ..services.specialist_collections import public_specialists
from ..services.public_urls import build_public_absolute_uri
from ..services.share_images import build_webp_share_image

# Show the specialists count only once it is large enough to read as social proof.
SPECIALISTS_COUNT_MIN = 20

TILES = [
    # (image, specialization code used by the public specialists filter)
    ("02-tutor", "tutor"),
    ("02-speech", "speech_therapist"),
    ("02-psychologist", "child_psychologist"),
    ("02-sport", "sports_coach"),
    ("02-music", "music_teacher"),
    ("02-art", "drawing_teacher"),
]

def _localized_content():
    return {
        "seo_title": pgettext("Specialist landing", "Разместить анкету педагога или репетитора в Баку"),
        "meta": pgettext(
            "Specialist landing",
            "Репетиторы, логопеды, психологи, тренеры и педагоги: создайте бесплатную карточку на KidsMap. "
            "Родители Баку находят вас и связываются напрямую.",
        ),
        "crumb": pgettext("Specialist landing", "Для специалистов"),
        "eyebrow": pgettext("Specialist landing", "Для педагогов и специалистов"),
        "title": pgettext("Specialist landing", "Разместите анкету педагога в Баку"),
        "lead": pgettext(
            "Specialist landing",
            "Репетиторы, логопеды, психологи и тренеры могут бесплатно добавить анкету на KidsMap. После "
            "модерации семьи увидят ваш опыт, стоимость занятий и способы связаться с вами.",
        ),
        "badge_free": pgettext("Specialist landing", "Базовая карточка бесплатна"),
        "badge_check": pgettext("Specialist landing", "Проверка модерацией"),
        "cta": pgettext("Specialist landing", "Создать карточку"),
        "cta_example": pgettext("Specialist landing", "Посмотреть анкету специалиста"),
        "cta_more": pgettext("Specialist landing", "Посмотреть каталог"),
        "sample": pgettext("Specialist landing", "Пример карточки"),
        "sample_name": pgettext("Specialist landing", "Ваше имя"),
        "sample_role": pgettext("Specialist landing", "Логопед · 8 лет опыта"),
        "sample_chips": [
            pgettext("Specialist landing", "Онлайн"),
            pgettext("Specialist landing", "Выезд к семье"),
            "AZ · RU",
        ],
        "sample_price": pgettext("Specialist landing", "от 25 ₼"),
        "sample_reviews": pgettext("Specialist landing", "Отзывы родителей"),
        "sample_btn": pgettext("Specialist landing", "Написать в WhatsApp"),
        "stat_places": pgettext("Specialist landing", "мест и кружков уже в каталоге"),
        "stat_specialists": pgettext("Specialist landing", "специалистов на сайте"),
        "stat_directions": pgettext("Specialist landing", "направлений для специалистов"),
        "stat_languages": pgettext("Specialist landing", "языка сайта: AZ, RU, EN"),
        "who_title": pgettext("Specialist landing", "Для кого эта страница"),
        "who_lead": pgettext(
            "Specialist landing",
            "Если вы занимаетесь с детьми — индивидуально или в центре — KidsMap поможет родителям найти вас.",
        ),
        "tiles": [
            (
                pgettext("Specialist landing", "Репетиторы"),
                pgettext("Specialist landing", "Математика, языки, подготовка к школе и экзаменам."),
            ),
            (
                pgettext("Specialist landing", "Логопеды"),
                pgettext("Specialist landing", "Постановка звуков, запуск речи, дефектология."),
            ),
            (
                pgettext("Specialist landing", "Психологи"),
                pgettext("Specialist landing", "Детские и семейные психологи, раннее развитие."),
            ),
            (
                pgettext("Specialist landing", "Тренеры"),
                pgettext("Specialist landing", "Спорт, персональные тренировки, ЛФК."),
            ),
            (
                pgettext("Specialist landing", "Музыка"),
                pgettext("Specialist landing", "Фортепиано, вокал, гитара и другие инструменты."),
            ),
            (
                pgettext("Specialist landing", "Рисование и творчество"),
                pgettext("Specialist landing", "Рисование, актёрское мастерство, робототехника."),
            ),
        ],
        "tile_link": pgettext("Specialist landing", "Смотреть специалистов"),
        "who_more": pgettext(
            "Specialist landing",
            "И ещё {n} направлений: от педиатра и физиотерапевта до программирования.",
        ),
        "steps_title": pgettext("Specialist landing", "Как это работает"),
        "steps": [
            (
                pgettext("Specialist landing", "Заполните карточку"),
                pgettext(
                    "Specialist landing",
                    "Фото, специальность, опыт, форматы занятий, цены и контакты. Всё — в личном кабинете.",
                ),
            ),
            (
                pgettext("Specialist landing", "Пройдите проверку"),
                pgettext(
                    "Specialist landing",
                    "Модерация проверяет, что данные полные и понятные. Можно приложить дипломы и сертификаты.",
                ),
            ),
            (
                pgettext("Specialist landing", "Родители связываются с вами"),
                pgettext(
                    "Specialist landing",
                    "Карточка появляется в каталоге. Семьи звонят и пишут вам напрямую — без посредников.",
                ),
            ),
        ],
        "get_title": pgettext("Specialist landing", "Что будет в вашей карточке"),
        "benefits": [
            (
                "07-profile",
                pgettext("Specialist landing", "Профиль на трёх языках"),
                pgettext("Specialist landing", "Фото, рассказ о себе, образование и опыт — на AZ, RU и EN."),
            ),
            (
                "07-certificate",
                pgettext("Specialist landing", "Дипломы и сертификаты"),
                pgettext(
                    "Specialist landing",
                    "Загрузите документы — это помогает пройти проверку и повышает доверие родителей.",
                ),
            ),
            (
                "07-reviews",
                pgettext("Specialist landing", "Отзывы родителей"),
                pgettext("Specialist landing", "Рейтинг и отзывы семей, с которыми вы уже занимались."),
            ),
            (
                "07-schedule",
                pgettext("Specialist landing", "Форматы и цены"),
                pgettext(
                    "Specialist landing",
                    "Онлайн, у вас или с выездом к семье. Стоимость, длительность и возраст детей.",
                ),
            ),
            (
                "07-direct",
                pgettext("Specialist landing", "Прямой контакт"),
                pgettext(
                    "Specialist landing",
                    "Телефон, WhatsApp и Instagram. Мы не посредники: родители пишут вам напрямую.",
                ),
            ),
            (
                "07-workplace",
                pgettext("Specialist landing", "Места работы"),
                pgettext(
                    "Specialist landing",
                    "Укажите центры и школы, где вы ведёте занятия, — карточки будут связаны.",
                ),
            ),
        ],
        "faq_title": pgettext("Specialist landing", "Частые вопросы"),
        "faq": [
            (
                pgettext("Specialist landing", "Сколько стоит размещение?"),
                pgettext(
                    "Specialist landing",
                    "Создание карточки и размещение основной информации в каталоге бесплатны.",
                ),
            ),
            (
                pgettext("Specialist landing", "Когда карточка появится на сайте?"),
                pgettext(
                    "Specialist landing",
                    "После проверки модерацией. Мы смотрим, что обязательные данные заполнены, информация "
                    "понятна и соответствует правилам KidsMap.",
                ),
            ),
            (
                pgettext("Specialist landing", "Обязательно ли загружать дипломы и сертификаты?"),
                pgettext(
                    "Specialist landing",
                    "Не обязательно, но документы помогают пройти проверку и показывают родителям вашу "
                    "квалификацию.",
                ),
            ),
            (
                pgettext("Specialist landing", "Я работаю в нескольких центрах. Как это показать?"),
                pgettext(
                    "Specialist landing",
                    "В карточке можно указать несколько мест работы, а также занятия онлайн и с выездом к "
                    "семье.",
                ),
            ),
            (
                pgettext("Specialist landing", "Можно ли потом изменить данные?"),
                pgettext(
                    "Specialist landing",
                    "Да. Откройте карточку в личном кабинете, измените нужные поля и отправьте на проверку. "
                    "Изменения могут повторно пройти модерацию.",
                ),
            ),
            (
                pgettext("Specialist landing", "На каких языках будет карточка?"),
                pgettext(
                    "Specialist landing",
                    "Сайт работает на азербайджанском, русском и английском. Рассказ о себе можно заполнить на "
                    "каждом из них.",
                ),
            ),
        ],
        "final_title": pgettext("Specialist landing", "Создайте анкету специалиста"),
        "final_lead": pgettext(
            "Specialist landing",
            "Карточку можно заполнить за один вечер, а изменить в любой момент.",
        ),
        "final_note": pgettext("Specialist landing", "Нужен аккаунт KidsMap — вход или короткая регистрация."),
        "rules": pgettext("Specialist landing", "Правила размещения"),
    }


def _directions_count():
    return sum(len(group.get("codes", [])) for group in SPECIALIZATION_GROUPS)


def _faq_schema(request, content):
    payload = {
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}}
            for q, a in content["faq"]
        ],
    }
    # Escape "</" so the JSON can never close the surrounding <script>.
    return json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")


def _webpage_schema(request, content, language):
    payload = {
        "@context": "https://schema.org",
        "@type": "WebPage",
        "name": content["seo_title"],
        "description": content["meta"],
        "inLanguage": language,
        "url": build_public_absolute_uri(request, request.path),
        "audience": {"@type": "Audience", "audienceType": content["eyebrow"]},
        "isPartOf": {"@type": "WebSite", "name": "KidsMap", "url": build_public_absolute_uri(request, "/")},
    }
    return json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")


def specialist_landing(request):
    require_specialists_section_enabled()
    language = request.LANGUAGE_CODE if request.LANGUAGE_CODE in ("az", "ru", "en") else "az"
    with override(language):
        content = _localized_content()
    directions = _directions_count()
    profiles = public_specialists()
    specialists_count = profiles.count()
    example = profiles.order_by("-is_verified", "-created_at", "-pk").first()
    places_count = public_place_queryset(Place.objects.all()).count()
    list_url = reverse("specialist_list")
    tiles = [
        {"image": image, "title": title, "text": text, "url": f"{list_url}?specialization={code}"}
        for (image, code), (title, text) in zip(TILES, content["tiles"])
    ]
    context = {
        "content": content,
        "tiles": tiles,
        "example_url": example.get_absolute_url() if example else "",
        "directory_url": list_url,
        "who_more": content["who_more"].format(n=max(directions - len(TILES), 0)),
        "stats": {
            "places": places_count,
            "specialists": specialists_count if specialists_count >= SPECIALISTS_COUNT_MIN else None,
            "directions": directions,
        },
        "seo_title": f"{content['seo_title']} | KidsMap",
        "meta_description": content["meta"],
        "faq_schema_json": _faq_schema(request, content),
        "webpage_schema_json": _webpage_schema(request, content, language),
        "social_share_image": build_webp_share_image(
            request, f"img/specialist-landing/share-{language}", f"KidsMap — {content['title']}",
        ),
    }
    return render(request, "pages/specialist_landing.html", context)
