"""Presentation for the permanent-place form; shared by create and edit."""

from django.utils.translation import get_language, override, pgettext

from catalog.services.permanent_place_rules import place_editor_language


def localize_fields(form):
    with override(place_editor_language()):
        labels = {
            'category': pgettext("permanent place field", "Категория"),
            'nature': pgettext("permanent place field", "Тип места"),
            'subcategory': pgettext("permanent place field", "Подкатегория"),
            'age_from': pgettext("permanent place field", "Возраст от"),
            'age_to': pgettext("permanent place field", "Возраст до"),
            'offers_adult_classes': pgettext("permanent place field", "Кто может заниматься?"),
            'region': pgettext("permanent place field", "Город / регион"),
            'district': pgettext("permanent place field", "Район Баку"),
            'metro': pgettext("permanent place field", "Метро"),
            'address': pgettext("permanent place field", "Адрес"),
            'phone1': pgettext("permanent place field", "Основной телефон"),
            'phone2': pgettext("permanent place field", "Дополнительный телефон"),
            'phone3': pgettext("permanent place field", "Ещё один телефон"),
            'website': pgettext("permanent place field", "Сайт"),
            'lesson_duration_minutes': pgettext("permanent place field", "Длительность занятия, минут"),
            'lessons_per_week': pgettext("permanent place field", "Занятий в неделю"),
            'lessons_per_month': pgettext("permanent place field", "Занятий в месяц"),
            'photo': pgettext("permanent place field", "Главное фото"),
            'gallery_images': pgettext("permanent place field", "Дополнительные фото (до 10)"),
            'moderation_note': pgettext("permanent place field", "Комментарий модератору"),
            'schedule': pgettext("permanent place field", "Расписание текстом"),
            'extra_conditions': pgettext("permanent place field", "Ранее добавленные условия"),
            'additional_info': pgettext("permanent place field", "Ранее добавленная информация"),
        }
        for prefix, label in {
            'name': pgettext("permanent place field", "Название"),
            'description': pgettext("permanent place field", "Описание"),
            'extra_conditions': pgettext("permanent place field", "Дополнительные условия"),
            'additional_info': pgettext("permanent place field", "Дополнительная информация"),
        }.items():
            for lang in ('az', 'ru', 'en'):
                labels[f'{prefix}_{lang}'] = f'{label} ({lang.upper()})'
        for name, label in labels.items():
            if name in form.fields:
                form.fields[name].label = label
        form.fields['offers_adult_classes'].choices = (
            ('0', pgettext("permanent place field", "Только дети")),
            ('1', pgettext("permanent place field", "Дети и взрослые")),
        )
        form.fields['lesson_format'].choices = (
            ('', '—'),
            ('group', pgettext("permanent place field", "Групповые")),
            ('individual', pgettext("permanent place field", "Индивидуальные")),
        )
        hints = {
            'instagram': pgettext("permanent place field", "Имя профиля или ссылка: @kidsmap либо https://instagram.com/kidsmap."),
            'website': pgettext("permanent place field", "Официальный сайт места. Например: https://example.com. Другую публичную страницу добавьте ниже."),
            'lesson_duration_minutes': pgettext("permanent place field", "Например, 45 минут. Укажите, если длительность одинакова для большинства занятий."),
            'lessons_per_week': pgettext("permanent place field", "Обычная частота, например 2 занятия. Стоимость укажите в тарифе."),
            'lessons_per_month': pgettext("permanent place field", "Количество занятий по обычному расписанию. Пакет из 8 занятий можно добавить отдельным тарифом."),
            'region': pgettext("permanent place field", "Выберите город или регион."),
            'district': pgettext("permanent place field", "Обязательно для Баку."),
            'metro': pgettext("permanent place field", "Необязательно: ближайшая станция."),
            'address': pgettext("permanent place field", "Улица, дом, ориентир."),
            'offers_adult_classes': pgettext("permanent place field", "Возраст выше относится к детским группам."),
            'moderation_note': pgettext("permanent place field", "До 500 символов; посетители не увидят этот комментарий."),
        }
        for language in ('az','ru','en'):
            hints[f'extra_conditions_{language}'] = pgettext("permanent place field", "Правила посещения: нужна ли запись, сменная обувь, сопровождение. Например: «Запись за день, детям до 6 лет — со взрослым».")
            hints[f'additional_info_{language}'] = pgettext("permanent place field", "Полезные детали: парковка, вход с коляской, что взять с собой. Например: «Вход со двора, есть место для колясок».")
        for name, field in form.fields.items():
            if name in hints:
                field.help_text = hints[name]
            elif name not in ('name_az','description_az','photo','gallery_images','phone1','phone2','phone3','phone_country','whatsapp_mode','whatsapp_number','administration_phone','age_varies_by_program'):
                field.help_text = ''
        # Publication rules can bind fields before their localized labels/help exist.
        # A BoundField captures both values, so render fresh bound fields afterwards.
        form._bound_fields_cache.clear()


def ui_copy():
    with override(place_editor_language()):
        return dict(

            unsaved_title=pgettext("permanent place editor", "Есть несохранённые изменения"),
            unsaved_body=pgettext("permanent place editor", "Вы изменили карточку, но ещё не сохранили изменения."),
            unsaved_stay=pgettext("permanent place editor", "Остаться"),
            unsaved_save_exit=pgettext("permanent place editor", "Сохранить и выйти"),
            unsaved_discard=pgettext("permanent place editor", "Выйти без сохранения"),

            section_nav=pgettext("permanent place editor", "Раздел формы"),
            not_saved=pgettext("permanent place editor", "Ещё не сохранено"),
            saved_card=pgettext("permanent place editor", "Карточка сохранена"),
            saving_error=pgettext("permanent place editor", "Исправьте ошибки — карточка не сохранена"),
            needs_check=pgettext("permanent place editor", "Вы внесли изменения. Нажмите «Проверить заполнение», когда будете готовы."),
            requirements=pgettext("permanent place editor", "Что осталось заполнить"),
            requirements_hint=pgettext("permanent place editor", "Заполните данные о вашем месте. Неполный текст можно сохранить в черновике и вернуться в любой момент."),
            contact_choice=pgettext("permanent place editor", "Один из контактов — для отправки"),
            contact_optional=pgettext("permanent place editor", "Контакты, если известны. Для парков, бульваров и общественных детских площадок они необязательны."),
            contact_required=pgettext("permanent place editor", "Укажите телефон, WhatsApp или сайт."),
            contact_inherited=pgettext("permanent place editor", "Используются подтверждённые контакты организации. Можно добавить контакты этого места."),
            translations_hint=pgettext("permanent place editor", "Рекомендуем добавить название и описание на русском и английском: семьям будет проще понять, что вы предлагаете. Например, описание RU увидит посетитель русской версии. Переводы необязательны и не создаются автоматически; пока их нет, показываем текст AZ."),
            recommended=pgettext("permanent place editor", "Рекомендуется"),
            translations_help_label=pgettext("permanent place editor", "Зачем добавлять другие языки?"),
            phones_title=pgettext("permanent place editor", "Телефоны"),
            phones_hint=pgettext("permanent place editor", "Основной номер и до двух дополнительных — всего до 3 номеров. Ниже можно добавить мессенджеры и ссылки."),
            add_phone=pgettext("permanent place editor", "Добавить телефон"),
            remove_phone=pgettext("permanent place editor", "Убрать номер"),
            socials_title=pgettext("permanent place editor", "Мессенджеры, соцсети и сайт"),
            socials_hint=pgettext("permanent place editor", "Добавьте доступные способы связи. Для Telegram, Facebook, YouTube или записи используйте «Добавить ссылку» и укажите название."),
            preview_language=pgettext("permanent place editor", "Язык предпросмотра"),
            preview_hint=pgettext("permanent place editor", "Краткий предпросмотр введённых данных. Отправка ещё не публикует место."),
            state_new=pgettext("permanent place editor", "Новая карточка"),
            state_draft=pgettext("permanent place editor", "Черновик"),
            state_pending=pgettext("permanent place editor", "На модерации"),
            state_published=pgettext("permanent place editor", "Опубликовано"),
            state_rejected=pgettext("permanent place editor", "Отказ — исправьте и отправьте снова"),
            review_note_title=pgettext("permanent place editor", "Замечание модератора"),
            map_locating=pgettext("permanent place editor", "Определяем геопозицию…"),
            map_locate_error=pgettext("permanent place editor", "Не удалось определить геопозицию. Введите координаты вручную."),
            map_locate_unsupported=pgettext("permanent place editor", "Геолокация недоступна в этом браузере. Введите координаты вручную."),
            photo_optional=pgettext("permanent place editor", "Для публикации необходимо главное фото самого места, а не только логотип. Выбранный файл проверяется сервером."),
            saved_gallery=pgettext("permanent place editor", "Галерея сохранённой редакции"),
            saved_gallery_hint=pgettext("permanent place editor", "Эти фото уже сохранены. Они появятся в публичной карточке после одобрения. Управление ранее добавленными фото ниже относится к основной карточке."),
            photo_recommendation=pgettext("permanent place editor", "Квадратный кадр рекомендуется для каталога; минимум 1200×1200 не требуется."),
            photo_remove_hint=pgettext("permanent place editor", "Фотография будет удалена после сохранения. Без главного фото карточка не готова к публикации."),
            errors_title=pgettext("permanent place editor", "Исправьте ошибки"),
            section_about=pgettext("permanent place editor", "О месте"),
            section_contact=pgettext("permanent place editor", "Адрес и контакты"),
            section_offer=pgettext("permanent place editor", "Возраст и цены"),
            section_review=pgettext("permanent place editor", "Фото и проверка"),
            standalone=pgettext("permanent place editor", "Место может быть без организации. Связать его можно позже в кабинете."),
            public_space=pgettext("permanent place editor", "Общественное место"),
            business=pgettext("permanent place editor", "Бизнес"),
            common_ticket=pgettext("permanent place editor", "Тарифы места"),
            shared_program=pgettext("permanent place editor", "Общая программа"),
            local_activity=pgettext("permanent place editor", "Местное занятие"),
            category=pgettext("permanent place editor", "Категория занятия"),
            subcategory=pgettext("permanent place editor", "Подкатегория занятия"),
            copy_place_taxonomy=pgettext("permanent place editor", "Скопировать категорию места"),
            taxonomy_reset=pgettext("permanent place editor", "Подкатегория не подходит новой категории и сброшена."),
            structure_conflict=pgettext("permanent place editor", "Права или структура места изменились. Ваш ввод остался на экране. Обновите страницу перед сохранением."),
            local_supplement=pgettext("permanent place editor", "Местное дополнение (AZ)"),
            group_teachers=pgettext("permanent place editor", "Преподаватели"),
            group_conditions=pgettext("permanent place editor", "Условия группы (AZ)"),
            activity_explain=pgettext("permanent place editor", "Тариф — это вариант оплаты. Направление — отдельная услуга, например плавание или рисование, со своими группами и расписанием. Если достаточно цены за урок или абонемент, заполните только тарифы выше."),
            live_version=pgettext("permanent place editor", "Опубликованная версия"),
            candidate_version=pgettext("permanent place editor", "Новая редакция"),
            candidate_help=pgettext("permanent place editor", "Черновик и изменения на проверке не скрывают опубликованное место."),
            server_saving=pgettext("permanent place editor", "Сохраняем черновик…"),
            server_saved=pgettext("permanent place editor", "Текст и тарифы сохранены"),
            server_conflict=pgettext("permanent place editor", "Другой редактор изменил черновик. Ваш ввод сохранён в этой вкладке; сохранение остановлено. Откройте актуальную версию отдельно и сравните изменения."),
            working_copy_conflict=pgettext("permanent place editor", "Есть отдельная рабочая копия. Актуальные данные не заменены. Выберите, с чем продолжить."),
            restore_working_copy=pgettext("permanent place editor", "Восстановить мой ввод как новый черновик"),
            use_current_card=pgettext("permanent place editor", "Открыть актуальные данные"),
            open_current_draft=pgettext("permanent place editor", "Открыть актуальную версию в новой вкладке"),
            state_changes=pgettext("permanent place editor", "Нужны исправления"),
            upload_pending=pgettext("permanent place editor", "Чтобы сохранить выбранные фото, нажмите «Сохранить черновик»."),
            review_summary=pgettext("permanent place editor", "Обязательные данные для отправки на проверку."),
            optional_map=pgettext("permanent place editor", "Точка на карте обязательна для публикации. Без неё можно сохранить черновик."),
            map_required_badge=pgettext("permanent place editor", "Нужна точка на карте"),
            inherited_contact=pgettext("permanent place editor", "Контакт берётся из подтверждённой организации."),
            local_contact=pgettext("permanent place editor", "Местный контакт"),
            title=pgettext("permanent place editor", "Постоянное место"),
            intro=pgettext("permanent place editor", "Расскажите о месте. Заполните 4 простых шага, и мы поможем родителям найти вас!"),
            back=pgettext("permanent place editor", "Назад"), next=pgettext("permanent place editor", "Дальше"),
            next_step=pgettext("permanent place editor", "Далее"),
            prev_step=pgettext("permanent place editor", "Назад"),
            step_done=pgettext("permanent place editor", "Готово"),
            draft=pgettext("permanent place editor", "Сохранить черновик"),
            apply_changes=pgettext("permanent place editor", "Применить изменения"),
            submit=pgettext("permanent place editor", "Отправить на модерацию"),
            places=pgettext("permanent place editor", "Мои места"),
            progress=pgettext("permanent place editor", "Ваше место — шаг за шагом"),
            step=pgettext("permanent place editor", "Шаг"),
            of=pgettext("permanent place editor", "из"),
            photo_choose=pgettext("permanent place editor", "Выберите фотографию"),
            photo_drop=pgettext("permanent place editor", "Перетащите сюда или нажмите для выбора"),
            saved_later=pgettext("permanent place editor", "Можно продолжить позже: сохраните черновик."),
            optional=pgettext("permanent place editor", "Дополнительно"),
            required=pgettext("permanent place editor", "Обязательно для отправки"),
            required_badge=pgettext("permanent place editor", "Обязательно"),
            optional_badge=pgettext("permanent place editor", "Необязательно"),
            one_name=pgettext("permanent place editor", "На одном языке"),
            name_requirement=pgettext("permanent place editor", "Название на азербайджанском"),
            point_requirement=pgettext("permanent place editor", "Точка на карте"),
            price_requirement=pgettext("permanent place editor", "Основной тариф"),
            schedule_requirement=pgettext("permanent place editor", "Дни и часы или текст расписания"),
            fields_ready=pgettext("permanent place readiness", "Готово"),
            fields_remaining=pgettext("permanent place editor", "Осталось"),
            draft_hint=pgettext("permanent place editor", "Для черновика можно заполнить позже. Дополнительные поля отмечены отдельно."),
            translations=pgettext("permanent place editor", "Другие языки · RU / EN"),
            nested_translation_warning=pgettext(
                "Owner offerings warnings",
                "Не заполнены переводы: {languages}",
            ),
            nested_currency_warning=pgettext(
                "Owner offerings warnings",
                "Валюта {currency}: тариф не участвует в фильтре AZN. Автоматической конвертации нет.",
            ),
            range=pgettext("permanent place editor", "Диапазон возраста"),
            open_age=pgettext("permanent place editor", "От указанного возраста"),
            children_age=pgettext("permanent place editor", "Возраст детей"),
            open_age_example=pgettext("permanent place editor", "без верхней границы, например 3+"),
            age_hint=pgettext("permanent place editor", "Выберите возраст ползунками. Если принимаете взрослых, отметьте это рядом; возраст относится к детям."),
            notes_title=pgettext("permanent place editor", "Условия и полезные детали"),
            public_links=pgettext("permanent place editor", "Другие публичные ссылки"),
            public_links_hint=pgettext("permanent place editor", "До 5 ссылок: запись, меню, Facebook или другая страница места. Укажите понятное название — посетители увидят его в контактах."),
            link_name=pgettext("permanent place editor", "Название ссылки"),
            link_url=pgettext("permanent place editor", "Адрес страницы"),
            add_link=pgettext("permanent place editor", "Добавить ссылку"),
            remove_link=pgettext("permanent place editor", "Удалить ссылку"),
            notes_hint=pgettext("permanent place editor", "Необязательно. Эти сведения увидят посетители. Выберите язык текста; переводы можно добавить позже."),
            notes_language=pgettext("permanent place editor", "Язык условий и информации"),
            legacy_notes=pgettext("permanent place editor", "Ранее добавленный текст"),
            directions_title=pgettext("permanent place editor", "Отдельные направления и группы · необязательно"),
            all_ages=pgettext("permanent place editor", "Все возрасты · 0+"),
            add_plan=pgettext("permanent place editor", "Добавить тариф"),
            add_activity=pgettext("permanent place editor", "Добавить направление"),
            activity_name=pgettext("permanent place editor", "Название занятия (AZ)"),
            activity_description=pgettext("permanent place editor", "Описание занятия (AZ)"),
            add_group=pgettext("permanent place editor", "Добавить группу"),
            group_name=pgettext("permanent place editor", "Название группы (AZ)"),
            group_age_from=pgettext("permanent place editor", "Возраст от"),
            group_age_to=pgettext("permanent place editor", "Возраст до"),
            group_language=pgettext("permanent place editor", "Язык занятия"),
            group_schedule=pgettext("permanent place editor", "Расписание группы"),
            plan_title=pgettext("permanent place editor", "Название тарифа (AZ)"),
            plan_type=pgettext("permanent place editor", "Тип тарифа"),
            plan_price_kind=pgettext("permanent place editor", "Тип цены"),
            plan_price=pgettext("permanent place editor", "Цена"),
            plan_price_min=pgettext("permanent place editor", "Цена от"),
            plan_price_max=pgettext("permanent place editor", "Цена до"),
            plan_interval=pgettext("permanent place editor", "Период оплаты"),
            plan_interval_count=pgettext("permanent place editor", "Количество периодов"),
            plan_billing_cycles=pgettext("permanent place editor", "Количество платежей"),
            plan_quantity=pgettext("permanent place editor", "Количество"),
            plan_quantity_unit=pgettext("permanent place editor", "Единица количества"),
            plan_advanced=pgettext("permanent place editor", "Условия тарифа"),
            group_format=pgettext("permanent place editor", "Формат группы"),
            plan_count=pgettext("permanent place editor", "тарифов"),
            plan_count_one=pgettext("permanent place editor", "тариф"),
            plan_count_few=pgettext("permanent place editor", "тарифа"),
            activity_count=pgettext("permanent place editor", "занятий"),
            activity_count_one=pgettext("permanent place editor", "занятие"),
            activity_count_few=pgettext("permanent place editor", "занятия"),
            group_count=pgettext("permanent place editor", "групп"),
            group_count_one=pgettext("permanent place editor", "группа"),
            group_count_few=pgettext("permanent place editor", "группы"),
            plan_currency=pgettext("permanent place editor", "Валюта"),
            plan_role=pgettext("permanent place editor", "Роль тарифа"),
            plan_billing=pgettext("permanent place editor", "Оплата"),
            plan_trial=pgettext("permanent place editor", "Пробный"),
            plan_required=pgettext("permanent place editor", "Обязательная доплата"),
            remove_activity=pgettext("permanent place editor", "Удалить занятие"),
            remove_group=pgettext("permanent place editor", "Удалить группу"),
            remove_plan=pgettext("permanent place editor", "Удалить тариф"),
            plans_hint=pgettext("permanent place editor", "Добавьте варианты оплаты: за один урок, неделю, месяц или пакет из 8 занятий. Для каждого варианта — свой тариф. До 12 тарифов; доплаты и депозит указываются отдельно."),
            manual=pgettext("permanent place editor", "Ввести координаты вручную"),
            map_hint=pgettext("permanent place editor", "Укажите точку самого места. Перед публикацией проверьте её точность."),
            map_changed=pgettext("permanent place editor", "Адрес изменился. Проверьте точку на карте."),
            map_confirm=pgettext("permanent place editor", "Точка верна"),
            map_unavailable=pgettext("permanent place editor", "Карта недоступна. Можно ввести координаты вручную."),
            remove=pgettext("permanent place editor", "Удалить при сохранении"),
            restore=pgettext("permanent place editor", "Отменить удаление"),
            photos_hint=pgettext("permanent place editor", "Главное фото и до 10 дополнительных. Новые фото можно добавлять частями."),
            preview=pgettext("permanent place editor", "Так увидят ваше место"),
            check=pgettext("permanent place editor", "Проверьте перед отправкой"),
            empty=pgettext("permanent place editor", "Не заполнено"),
            ready=pgettext("permanent place editor", "Можно отправлять на модерацию"),
            missing=pgettext("permanent place editor", "Проверьте обязательные поля"),
            invalid=pgettext("permanent place editor", "Проверьте значение"),
            age_range_invalid=pgettext("permanent place editor", "Возраст «до» должен быть не меньше «от» (0–18)."),
            age_invalid=pgettext("permanent place editor", "Укажите возраст от 0 до 18."),
            phone_invalid=pgettext("permanent place editor", "Укажите корректный номер телефона (без букв)."),
            url_invalid=pgettext("permanent place editor", "Укажите корректный адрес сайта. Пример: https://site.com"),
            number_invalid=pgettext("permanent place editor", "Укажите целое положительное число."),
            browser_saved=pgettext("permanent place editor", "Текст и тарифы сохранены в этом браузере. Для сохранения фото нажмите «Сохранить черновик»."),
            restored=pgettext("permanent place editor", "Черновик восстановлен. Незагруженные фотографии выберите заново."),
            save_failed=pgettext("permanent place editor", "Не удалось сохранить. Данные остались в форме; попробуйте ещё раз."),
            storage_error=pgettext("permanent place editor", "Браузер не смог сохранить черновик. Сохраните его кнопкой ниже."),
            offline=pgettext("permanent place editor", "Нет соединения. Текст остаётся в этом браузере; отправка будет доступна после подключения."),
            unsaved=pgettext("permanent place editor", "Есть несохранённые изменения."),
            request=pgettext("permanent place editor", "По запросу"), free=pgettext("permanent place editor", "Бесплатно"),
            from_price=pgettext("permanent place editor", "От"),
            pending=pgettext("permanent place editor", "Карточка появится после одобрения модератором."),
            deletion=pgettext("permanent place editor", "Удалить место"),
            delete_confirm=pgettext("permanent place editor", "Удалить карточку места?"),
            field_error=pgettext("permanent place editor", "Исправьте поле"),
            change_mode=pgettext("permanent place editor", "При смене типа цены или оплаты несовместимые суммы и периоды очищаются."),
            select_subcategory=pgettext("permanent place editor", "Выберите подкатегорию"),
            select_category_first=pgettext("permanent place editor", "Сначала выберите категорию"),
            no_subcategories=pgettext("permanent place editor", "Для этой категории нет подкатегорий"),
            search_subcategory=pgettext("permanent place editor", "Поиск подкатегории..."),
            options_count=pgettext("permanent place editor", "вариантов"),
            clear_selection=pgettext("permanent place editor", "Очистить выбор"),
            leave_modal_title=pgettext("permanent place editor", "Есть несохранённые данные"),
            leave_modal_desc_lang=pgettext("permanent place editor", "Вы переключаете язык страницы. Чтобы не потерять введённые данные, сохраните черновик — заполнение продолжится на выбранном языке."),
            leave_modal_desc_nav=pgettext("permanent place editor", "Вы переходите на другую страницу. Чтобы не потерять введённые данные, сохраните черновик — вы сможете продолжить в любое время."),
            leave_modal_save=pgettext("permanent place editor", "Сохранить черновик и перейти"),
            leave_modal_stay=pgettext("permanent place editor", "Остаться и продолжить"),
            leave_modal_discard=pgettext("permanent place editor", "Не сохранять"),
            draft_saved_toast=pgettext("permanent place editor", "Черновик успешно сохранён"),
        )



def owner_workflow_copy():
    # These surfaces originally had distinct fallbacks in the browser.
    language = get_language() or "az"
    codes = ("az", "ru", "en")
    base_language = language[:2]
    with override(base_language if base_language in codes else "az"):
        messages = {
            "saved_in_drafts": pgettext("Owner place workflow", "Сохранено в черновиках"),
            "price_free": pgettext("Owner place workflow", "Бесплатно"),
            "price_events": pgettext("Owner place workflow", "Цена зависит от мероприятия"),
            "price_free_entry": pgettext("Owner place workflow", "Бесплатный вход + платные услуги"),
            "checking": pgettext("Owner place workflow", "Проверяем изменения…"),
            "correct_fields": pgettext("Owner place workflow", "Исправьте отмеченные поля"),
            "optional": pgettext("Owner place workflow", "Необязательно"),
            "ready": pgettext("Owner place workflow", "Можно отправлять на проверку"),
            "completed": pgettext("Owner place workflow", "Заполнено"),
            "remaining": pgettext("Owner place workflow", "Осталось"),
            "complete": pgettext("Owner place workflow", "Готово"),
            "photo_processing": pgettext(
                "Owner place workflow",
                "Проверьте фотографии: завершите обработку или удалите фото с ошибкой.",
            ),
            "check_failed": pgettext(
                "Owner place workflow",
                "Не удалось проверить заполнение. Попробуем снова после изменения.",
            ),
            "leave_title": pgettext("Owner place workflow", "Сохранить изменения перед выходом?"),
            "leave_message": pgettext(
                "Owner place workflow",
                "Сохраним текст и фотографии в ваших черновиках. Место не будет отправлено на проверку.",
            ),
            "leave_stay": pgettext("Owner place workflow", "Продолжить заполнение"),
            "leave_save": pgettext("Owner place workflow", "Сохранить и выйти"),
            "leave_discard": pgettext("Owner place workflow", "Выйти без новых изменений"),
        }
    with override(base_language if base_language in codes else "ru"):
        messages.update({
            "search": pgettext("Owner place select", "Поиск..."),
            "no_options": pgettext("Owner place select", "Ничего не найдено"),
        })
    with override(language if language in codes else "ru"):
        messages.update({
            "age_from": pgettext("Owner place age", "от %(from)s лет"),
            "age_range": pgettext("Owner place age", "%(from)s–%(to)s лет"),
        })
    return messages


def build_steps(form):
    def fields(names):
        return [form[name] for name in names.split() if name in form.fields]
    def step(number, title, hint, names='', optional=''):
        return dict(number=number, title=title, hint=hint, fields=fields(names), optional=fields(optional))
    with override(place_editor_language()):
        return [
            step(1, pgettext("permanent place editor", "О месте"), pgettext("permanent place editor", "Начните с названия, категории и описания."), 'name_az description_az nature category subcategory', 'name_ru description_ru name_en description_en'),
            step(2, pgettext("permanent place editor", "Для кого"), pgettext("permanent place editor", "Возраст относится к детским группам."), 'age_from age_to age_varies_by_program offers_adult_classes', 'lesson_duration_minutes lesson_format lessons_per_week lessons_per_month'),
            step(3, pgettext("permanent place editor", "Тарифы"), pgettext("permanent place editor", "Что входит и сколько стоит.")),
            step(4, pgettext("permanent place editor", "Адрес и карта"), pgettext("permanent place editor", "Помогите семьям найти вход."), 'region district address', 'metro'),
            step(5, pgettext("permanent place editor", "Контакты и расписание"), pgettext("permanent place editor", "Как связаться и когда можно прийти."), 'phone_country phone1 whatsapp_mode whatsapp_number', 'phone2 phone3 administration_name administration_phone instagram website public_links extra_conditions_az extra_conditions_ru extra_conditions_en additional_info_az additional_info_ru additional_info_en extra_conditions additional_info'),
            step(6, pgettext("permanent place editor", "Фотографии"), pgettext("permanent place editor", "Покажите само место и занятия."), 'photo gallery_images'),
            step(7, pgettext("permanent place editor", "Проверка"), pgettext("permanent place editor", "Проверьте все разделы и отправьте на модерацию."), '', 'moderation_note'),
        ]


def continuous_sections(form):
    """Four owner sections; legacy volunteer steps remain untouched."""
    steps = build_steps(form)
    titles = ui_copy()
    steps[0]['fields'] = [field for field in steps[0]['fields'] if field.name != 'nature']
    steps[3]['optional'] = []
    return [
        dict(number=1, title=titles['section_about'], parts=[steps[0]]),
        dict(number=2, title=titles['section_contact'], parts=[steps[3], steps[4]]),
        dict(number=3, title=titles['section_offer'], parts=[steps[1], steps[2]]),
        dict(number=4, title=titles['section_review'], parts=[steps[5], steps[6]]),
    ]
