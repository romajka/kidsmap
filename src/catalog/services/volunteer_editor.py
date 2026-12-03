"""Admin presentation for the existing restricted proposal form; no write policy."""
from django.utils.translation import get_language, override
from django.utils.translation import gettext as _

from catalog.services.permanent_place_rules import editor_pgettext as pgettext
from catalog.services.place_readiness import evaluate_form_readiness
from catalog.volunteer_forms import CONTENT_FIELDS


def navigation_copy():
    language = (get_language() or "en").split("-", 1)[0]
    if language not in ("az", "ru", "en"):
        return None
    with override(language):
        return {
            "title": pgettext("Volunteer editor navigation", "Сохранить изменения перед выходом?"),
            "body": pgettext("Volunteer editor navigation", "Можно сохранить черновик и продолжить позже."),
            "stay": pgettext("Volunteer editor navigation", "Продолжить заполнение"),
            "save": pgettext("Volunteer editor navigation", "Сохранить и выйти"),
            "discard": pgettext("Volunteer editor navigation", "Выйти без сохранения"),
            "error": pgettext(
                "Volunteer editor navigation",
                "Не удалось сохранить. Проверьте данные и попробуйте ещё раз.",
            ),
            "checking": pgettext("Volunteer editor navigation", "Проверяем изменения…"),
            "saved": pgettext("Volunteer editor navigation", "Черновик сохранён"),
        }


def editor_context(form):
    from catalog.models import PlacePhoto
    from catalog.services.photo_gallery import gallery_key
    gallery = [dict(id=row['id'],key=gallery_key(row),url=PlacePhoto._meta.get_field('image').storage.url(row['image'])) for row in getattr(form, '_saved_gallery', [])]
    from catalog.services.permanent_place_rules import readiness_presentation_snapshot
    displayed = readiness_presentation_snapshot(form)
    readiness = evaluate_form_readiness(displayed, displayed.instance)
    issues = readiness.issues
    definitions = [
        ('basics', pgettext("Volunteer place editor", "Основное"), 'tune', pgettext(
            "Volunteer place editor",
            "Название, описание и рубрика карточки.",
        )),
        ('pricing', pgettext("Volunteer place editor", "Цена и возраст"), 'payments', pgettext(
            "Volunteer place editor",
            "Возраст детей, стоимость и условия занятий.",
        )),
        ('location', pgettext("Volunteer place editor", "Локация"), 'place', pgettext(
            "Volunteer place editor",
            "Адрес, точка на карте, контакты и расписание.",
        )),
        ('media', pgettext("Volunteer place editor", "Фото"), 'image', pgettext(
            "Volunteer place editor",
            "Главное фото и обложка. Загружайте фотографии самого места.",
        )),
        ('verification', pgettext("Volunteer place editor", "Проверка"), 'check_circle', pgettext(
            "Volunteer place editor",
            "Проверьте данные перед отправкой администратору.",
        )),
    ]
    pricing_names = {'age_from', 'age_to', 'age_open_ended', 'age_varies_by_program', 'offers_adult_classes', 'lesson_duration_minutes', 'lesson_format', 'lessons_per_week', 'lessons_per_month'}
    pricing_names.update(name for name in CONTENT_FIELDS if name.startswith(('custom_price_badge_', 'extra_conditions', 'additional_info')))
    basics = {'name_az','name_ru','name_en','description_az','description_ru','description_en','category','subcategory'}
    special = basics | pricing_names | {'photo','cover_photo','lat','lng','price_mode','schedule','schedule_mode','schedule_note_az','schedule_note_ru','schedule_note_en'}
    sections = []
    for number, (key, title, icon, hint) in enumerate(definitions, 1):
        items = readiness.items if key == 'verification' else [item for item in readiness.items if item.requirement.section == key]
        done = sum(item.is_complete for item in items)
        missing = [str(item.requirement.label) for item in items if not item.is_complete and key != 'verification']
        missing_message = _("Не заполнено: %(items)s") % {"items": ", ".join(missing)} if missing else ""
        field_names = ('region',) + CONTENT_FIELDS if key == 'location' else CONTENT_FIELDS
        fields = [form[name] for name in field_names if (key == 'pricing' and name in pricing_names) or (key == 'location' and name not in special) or (key == 'media' and name in {'photo','cover_photo'}) or (key == 'basics' and name in basics)]
        invalid = any(field.errors for field in fields)
        state = 'error' if invalid else 'done' if items and done == len(items) else 'partial' if done else 'empty'
        sections.append(dict(id=key, title=title, icon=icon, description=hint, step=f'{number:02}', fields=[field for field in fields if not field.name.startswith(('custom_price_badge_', 'extra_conditions', 'additional_info'))],
            optional=[field for field in fields if field.name.startswith(('custom_price_badge_', 'extra_conditions', 'additional_info'))],
            state=dict(state=state, icon={'error':'error','done':'check_circle','partial':'radio_button_checked','empty':'radio_button_unchecked'}[state], label=f'{done} / {len(items)}' if items else '', missing_message=missing_message)))
    return dict(volunteer_sections=sections, editor_readiness=readiness, editor_issues=issues, editor_gallery=gallery,
        km_place_required_fields={item.requirement.field for item in readiness.items},
        km_place_language_tabs=[dict(code=lang, label=lang.upper(), optional=lang != 'az', name_field=form[f'name_{lang}'], description_field=form[f'description_{lang}']) for lang in ('az','ru','en')],
        editor_copy=dict(
            verify_title=pgettext("Volunteer place editor", "Требуется доработка карточки"),
            verify_description=pgettext(
                "Volunteer place editor",
                "Обязательных пунктов осталось: {count}. Нажмите «Исправить», чтобы перейти к полю.",
            ).format(count=len(issues)),
            verify_ready=pgettext("Volunteer place editor", "Все обязательные пункты заполнены"),
            filled=pgettext("Volunteer place editor", "заполнено"),
            photo_detail=pgettext(
                "Volunteer place editor",
                "Необязательно. Отображается в каталоге, на карте и первым на странице места. Рекомендуем фото от"
                " 1200×1200 px.",
            ),
            cover_title=pgettext("Volunteer place editor", "Фото для шапки"),
            cover_detail=pgettext(
                "Volunteer place editor",
                "Широкоформатная обложка для верхней части страницы места.",
            ),
            cover_empty=pgettext("Volunteer place editor", "Обложка не выбрана"),
            current_cover=pgettext("Volunteer place editor", "Текущая обложка"),
            branch_title=pgettext("Volunteer place editor", "Это отдельный филиал"),
            branch_help=pgettext(
                "Volunteer place editor",
                "Подтверждаю, что это другой филиал с отличающимся адресом или координатами. Совпадения всё равно"
                " проверит сервер.",
            ),
            duplicate_title=pgettext("Volunteer place editor", "Похожая карточка уже существует."),
            duplicate_open=pgettext("Volunteer place editor", "Открыть существующую карточку"),
            instruction=pgettext("Volunteer place editor", "Инструкция"),
            instruction_title=pgettext("Volunteer place editor", "Как заполнить карточку места"),
            steps=[
                pgettext(
                    "Volunteer place editor",
                    "Укажите точное название и категорию. В описании расскажите о занятиях и особенностях места; не "
                    "добавляйте непроверенные обещания.",
                ),
                pgettext(
                    "Volunteer place editor",
                    "Уточните возраст, стоимость и что входит в каждый тариф. Если цена неизвестна, выберите "
                    "«По запросу».",
                ),
                pgettext(
                    "Volunteer place editor",
                    "Проверьте адрес, вход на карте, рабочий телефон и расписание. Не ставьте случайную точку "
                    "ради готовности.",
                ),
                pgettext(
                    "Volunteer place editor",
                    "Загрузите главное фото и при необходимости обложку. После ошибки формы новые файлы нужно "
                    "выбрать повторно.",
                ),
                pgettext(
                    "Volunteer place editor",
                    "Сохраните черновик, чтобы продолжить позже. В разделе «Проверка» видны недостающие "
                    "пункты. Готовность обновляется после сохранения.",
                ),
                pgettext(
                    "Volunteer place editor",
                    "Отправьте карточку на проверку. Администратор опубликует её или оставит замечания. Правки"
                    " опубликованного места также проходят проверку.",
                ),
            ],
            saved_readiness=pgettext(
                "Volunteer place editor",
                "Готовность после последнего сохранения",
            ),
            new_readiness=pgettext("Volunteer place editor", "Готовность карточки"),
            update_hint=pgettext(
                "Volunteer place editor",
                "Проверьте заполнение, затем откройте предпросмотр. Отправка на проверку выполняется отдельно.",
            ),
            dirty=pgettext("Volunteer place editor", "Есть несохранённые изменения"),
            initial=pgettext("Volunteer place editor", "Заполните данные и сохраните черновик"),
            translations=pgettext(
                "Volunteer place editor",
                "Добавьте переводы, если они известны. Не выдумывайте данные.",
            ),
        ))
