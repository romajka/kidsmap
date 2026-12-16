"""The collection editor shares catalogue and afisha visibility with the public pages."""
from django import forms
from django.contrib import admin
from django.contrib.admin.templatetags.admin_urls import add_preserved_filters
from django.contrib.admin.widgets import AutocompleteSelect, AutocompleteSelectMultiple
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import UploadedFile
from django.db.models import Q
from django.forms.models import BaseInlineFormSet
from django.http import HttpResponseRedirect, JsonResponse
from django.urls import path, reverse
from django.utils.translation import override

from catalog.models import Event, GuideBlock, GuideCollection, GuideFolder, Place
from catalog.services.content_quality import public_place_queryset
from catalog.services.event_queries import BAKU, query_public_events
from catalog.services.guide_urls import guide_language, guide_paths
from catalog.services.image_uploads import normalize_uploaded_image
from catalog.services.staff_roles import is_volunteer


LANGUAGES = ('az', 'ru', 'en')


def _text(az, ru, en):
    return {'az': az, 'ru': ru, 'en': en}[guide_language()]


def _public_links(field, *, play=False):
    if field == 'place':
        places = public_place_queryset(Place.objects.all()).order_by('name', 'pk')
        if play:
            from catalog.services.play_center_guide import play_venues

            places = play_venues(places)
        return places
    return query_public_events()


def _label(item):
    name = item.name_i18n(guide_language())
    if isinstance(item, Event):
        when = item.start_datetime
        if when:
            name = f'{when.astimezone(BAKU):%d.%m.%y %H:%M} · {name}'
    return f'{name} · #{item.pk}'


class GuideChoice(AutocompleteSelect):
    play = False

    def get_url(self):
        url = reverse('localized_admin:catalog_guidecollection_choices')
        return url + '?play=1' if self.play else url


class GuideAdditionalChoices(AutocompleteSelectMultiple):
    def get_url(self):
        return reverse('localized_admin:catalog_guidecollection_choices')


class CollectionForm(forms.ModelForm):
    class Meta:
        model = GuideCollection
        fields = '__all__'
        widgets = {f'intro_{lang}': forms.Textarea(attrs={'rows': 3}) for lang in LANGUAGES}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if 'art' in self.fields:
            self.fields['art'].choices = (
                ('family', _text('Ailə', 'Семья', 'Family')),
                ('winter', _text('Yeni il', 'Новый год', 'New Year')),
                ('museums', _text('Muzeylər', 'Музеи', 'Museums')),
                ('parks', _text('Parklar', 'Парки', 'Parks')),
                ('play-centers', _text('Oyun mərkəzləri', 'Игровые центры', 'Play centres')),
                ('sport', _text('İdman', 'Спорт', 'Sports')),
            )
        for lang, base in guide_paths().items():
            field = self.fields.get(f'slug_{lang}')
            if field:
                field.help_text = base
                field.disabled = bool(self.instance.published_at)

    def clean_cover(self):
        cover = self.cleaned_data['cover']
        return normalize_uploaded_image(cover) if isinstance(cover, UploadedFile) else cover

    def copies(self):
        for lang in LANGUAGES:
            yield dict(lang=lang, title=self[f'title_{lang}'], slug=self[f'slug_{lang}'],
                       intro=self[f'intro_{lang}'], seo_title=self[f'seo_title_{lang}'],
                       seo_description=self[f'seo_description_{lang}'])


class GuideBlockForm(forms.ModelForm):
    class Meta:
        model = GuideBlock
        fields = '__all__'
        widgets = {f'text_{lang}': forms.Textarea(attrs={'rows': 3}) for lang in LANGUAGES}

    def __init__(self, *args, play=False, **kwargs):
        super().__init__(*args, **kwargs)
        if play:
            self.fields.pop('event', None)
            self.fields.pop('events', None)
            if self.instance.section_key:
                self.fields.pop('place', None)
            if self.instance.fixed_section:
                self.fields['order'].disabled = True
                if self.instance.section_key in ('checklist', 'planning-0', 'planning-1'):
                    for lang in LANGUAGES:
                        self.fields[f'text_{lang}'].widget.attrs['rows'] = 6
            if 'place' in self.fields:
                widget = self.fields['place'].widget
                getattr(widget, 'widget', widget).play = True
        for name in ('place', 'event', 'events'):
            if name not in self.fields:
                continue
            field = self.fields[name]
            field.label_from_instance = _label
            # Old links must remain visible to the editor when a session ends or
            # an item is unpublished. Do not offer them to other collections.
            allowed = _public_links(name, play=play).values('pk')
            current = self.initial.get(name)
            if name == 'events':
                existing_ids = [item.pk for item in current or ()]
            else:
                existing_ids = [current] if current else []
            field.queryset = field.queryset.filter(Q(pk__in=allowed) | Q(pk__in=existing_ids))

    def summary(self):
        if self.instance.place_id:
            return _label(self.instance.place)
        return getattr(self.instance, 'title_' + guide_language()) or self.instance.title_az

    def copies(self):
        for lang in LANGUAGES:
            yield dict(lang=lang, title=self[f'title_{lang}'], text=self[f'text_{lang}'])

    def clean(self):
        cleaned = super().clean()
        extra = {item.pk for item in cleaned.get('events') or ()}
        event = cleaned.get('event')
        if extra and not event:
            self.add_error('events', _text('Əsas seansı seçin.', 'Укажите основной сеанс.', 'Choose a main session.'))
        if event and event.pk in extra:
            self.add_error('events', _text('Əsas seansı təkrarlamayın.', 'Основной сеанс уже выбран.',
                                            'The main session is already selected.'))
        return cleaned


class GuideBlockSet(BaseInlineFormSet):
    def add_fields(self, form, index):
        super().add_fields(form, index)
        if form.instance.fixed_section:
            form.fields.pop('DELETE', None)

    def get_form_kwargs(self, index):
        return {**super().get_form_kwargs(index), 'play': self.instance.is_play_guide}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.is_play_guide:
            self.queryset = self.queryset.select_related('place').prefetch_related('events')
        # An untouched extra form must stay empty on both GET and POST.
        if self.instance.pk:
            self.initial_extra = [{'order': max((b.order for b in self.get_queryset()), default=0) + 10}]

    def clean(self):
        super().clean()
        if any(self.errors):
            return
        if not self.instance.is_published:
            return
        existing = {block.pk for block in self.get_queryset()}
        posted = [form.instance.pk for form in self.initial_forms]
        if existing != set(posted) or len(existing) != len(posted):
            raise ValidationError(_text('Səhifəni yeniləyin.', 'Список блоков изменился. Обновите страницу.',
                                         'The list of blocks changed. Reload this page.'))
        active = [form for form in self.forms if form.cleaned_data and not form.cleaned_data.get('DELETE')]
        if not active:
            raise ValidationError(_text('Ən azı bir blok əlavə edin.', 'Добавьте хотя бы один блок.',
                                         'Add at least one block.'))
        seen = {'event': set(), 'place': set()}
        for form in active:
            data = form.cleaned_data
            linked = data.get('event') or data.get('place')
            if linked:
                kind = 'event' if data.get('event') else 'place'
                keys = {linked.pk} | {item.pk for item in data.get('events') or ()}
                if seen[kind] & keys:
                    form.add_error(kind, _text('Bu seçim artıq var.', 'Этот вариант уже есть в подборке.',
                                               'This entry is already in the collection.'))
                seen[kind].update(keys)
            for prefix in ('title', 'text'):
                names = [f'{prefix}_{code}' for code in LANGUAGES]
                if any(data.get(name) for name in names) or (not linked and (prefix == 'text' or self.instance.is_play_guide)):
                    for name in names:
                        if not data.get(name):
                            form.add_error(name, _text('Tərcüməni əlavə edin.', 'Добавьте перевод.',
                                                       'Add this translation.'))
        play = self.instance.is_play_guide
        if play and not seen['place']:
            raise ValidationError(_text('Ən azı bir oyun mərkəzi seçin.', 'Выберите хотя бы один игровой центр.',
                                         'Select at least one play centre.'))
        for kind, keys in seen.items():
            if keys and _public_links(kind, play=play).filter(pk__in=keys).count() != len(keys):
                raise ValidationError(_text('Əlçatan olmayan məkanı və ya seansı dəyişin.',
                    'Замените скрытые места, завершённые или недоступные сеансы.',
                    'Replace hidden places and expired or unavailable sessions.'))


class GuideBlockInline(admin.StackedInline):
    model = GuideBlock
    form = GuideBlockForm
    formset = GuideBlockSet
    extra = 1
    max_num = 100

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name in ('event', 'place'):
            kwargs['widget'] = GuideChoice(db_field, self.admin_site)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def formfield_for_manytomany(self, db_field, request, **kwargs):
        if db_field.name == 'events':
            kwargs['widget'] = GuideAdditionalChoices(db_field, self.admin_site)
        return super().formfield_for_manytomany(db_field, request, **kwargs)


class GuideAdmin(admin.ModelAdmin):
    actions = None
    change_list_template = 'admin/catalog/guidecollection/library.html'

    def _url_name(self, request, action):
        # The unprefixed admin can display Russian via a cookie. Keep its URLs
        # unprefixed and retain explicit /ru/ or /en/ when they were requested.
        namespace = 'localized_admin' if request.resolver_match.namespace == 'localized_admin' else 'admin'
        return f'{namespace}:catalog_{self.opts.model_name}_{action}'

    def changelist_view(self, request, extra_context=None):
        return super().changelist_view(request, {
            **(extra_context or {}), 'ui': editor_labels(), 'folders': self.model is GuideFolder,
            'add_url': reverse(self._url_name(request, 'add')), 'edit_name': self._url_name(request, 'change'),
        })

    def response_add(self, request, obj, post_url_continue=None):
        # Django normally reverses admin:… without the active language prefix.
        change = reverse(self._url_name(request, 'change'), args=[obj.pk])
        return super().response_add(request, obj, post_url_continue or change)

    def _response_post_save(self, request, obj):
        if not self.has_view_or_change_permission(request):
            return super()._response_post_save(request, obj)
        location = reverse(self._url_name(request, 'changelist'))
        return HttpResponseRedirect(add_preserved_filters(
            {'preserved_filters': self.get_preserved_filters(request), 'opts': self.opts}, location,
        ))

    def has_view_permission(self, request, obj=None):
        return not is_volunteer(request.user) and super().has_view_permission(request, obj)

    def has_add_permission(self, request):
        return not is_volunteer(request.user) and super().has_add_permission(request)

    def has_change_permission(self, request, obj=None):
        return not is_volunteer(request.user) and super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return not is_volunteer(request.user) and super().has_delete_permission(request, obj)


@admin.register(GuideFolder)
class GuideFolderAdmin(GuideAdmin):
    list_display = ('title_az', 'title_ru', 'title_en', 'key', 'order')
    search_fields = ('title_az', 'title_ru', 'title_en', 'key')

    def get_readonly_fields(self, request, obj=None):
        return ('key',) if obj else ()


@admin.register(GuideCollection)
class GuideCollectionAdmin(GuideAdmin):
    form = CollectionForm
    inlines = (GuideBlockInline,)
    list_display = ('__str__', 'folder', 'is_published', 'featured', 'updated_at')
    list_select_related = ('folder',)
    search_fields = tuple(f'{prefix}_{code}' for prefix in ('title', 'slug') for code in LANGUAGES)
    list_filter = ('is_published', 'folder', 'featured')

    def has_add_permission(self, request):
        return super().has_add_permission(request) and request.user.has_perm('catalog.add_guideblock')

    def has_change_permission(self, request, obj=None):
        return super().has_change_permission(request, obj) and request.user.has_perm('catalog.change_guideblock')

    def has_delete_permission(self, request, obj=None):
        if obj and obj.is_play_guide:
            return False
        return super().has_delete_permission(request, obj)

    def get_urls(self):
        return [path('choices/', self.admin_site.admin_view(self.choices),
                     name='catalog_guidecollection_choices'), *super().get_urls()]

    def choices(self, request):
        field = request.GET.get('field_name')
        if field not in ('place', 'event', 'events') or not (
                self.has_add_permission(request) or self.has_change_permission(request)):
            raise PermissionDenied
        term = request.GET.get('term', '').strip()[:120]
        items = _public_links(field, play=request.GET.get('play') == '1')
        if term:
            condition = (Q(name__icontains=term) | Q(name_ru__icontains=term) |
                         Q(name_az__icontains=term) | Q(name_en__icontains=term))
            if term.isascii() and term.isdigit() and len(term) <= 18:
                condition |= Q(pk=int(term))
            items = items.filter(condition)
        page = request.GET.get('page', '1')
        offset = 20 * max(0, int(page) - 1) if page.isascii() and page.isdigit() and len(page) <= 5 else 0
        values = list(items[offset:offset + 21])
        return JsonResponse({'results': [{'id': obj.pk, 'text': _label(obj)} for obj in values[:20]],
                             'pagination': {'more': len(values) > 20}})

    def render_change_form(self, request, context, add=False, change=False, form_url='', obj=None):
        editing = self.has_change_permission(request, obj) if obj else self.has_add_permission(request)
        if editing:
            context['editor_language'] = guide_language()
            context['library_url'] = reverse(self._url_name(request, 'changelist'))
            context['editor_previews'] = {}
            if obj and self.has_change_permission(request, obj):
                for lang in LANGUAGES:
                    with override(lang):
                        context['editor_previews'][lang] = reverse('collection_preview', kwargs={'pk': obj.pk})
            context['ui'] = editor_labels()
        response = super().render_change_form(request, context, add, change, form_url, obj)
        if editing:
            response.template_name = 'admin/catalog/guidecollection/editor.html'
        return response


def editor_labels():
    return {
        'folders': _text('Qovluqlar', 'Папки подборок', 'Collection folders'),
        'empty': _text('Nəticə tapılmadı.', 'Ничего не найдено.', 'No results.'),
        'add': _text('Əlavə et', 'Добавить', 'Add'),
        'collections': _text('Seçmələr', 'Подборки', 'Collections'),
        'draft': _text('Qaralama', 'Черновик', 'Draft'),
        'live': _text('Dərc edilib', 'Опубликовано', 'Published'),
        'preview': _text('Önizləmə', 'Предпросмотр', 'Preview'),
        'new': _text('Yeni seçmə', 'Новая подборка', 'New collection'),
        'cover': _text('Mövzu və üz qabığı', 'Тема и обложка', 'Topic and cover'),
        'folder': _text('Qovluq', 'Папка', 'Folder'),
        'art': _text('İllüstrasiya', 'Иллюстрация', 'Artwork'),
        'upload': _text('Öz şəkliniz', 'Своя обложка', 'Upload a cover'),
        'new_folder': _text('Qovluq yarat', 'Создать папку', 'New folder'),
        'copies': _text('Mətn və ünvan', 'Текст и адрес', 'Copy and URL'),
        'language': _text('Mətnin dili', 'Язык редактирования', 'Editing language'),
        'title': _text('Başlıq', 'Заголовок', 'Title'),
        'slug': _text('Səhifənin ünvanı', 'Адрес страницы', 'Page URL'),
        'intro': _text('Giriş', 'Вступление', 'Introduction'),
        'seo': _text('Axtarışda görünüş', 'Вид в поиске', 'Search appearance'),
        'seo_title': _text('Axtarış başlığı', 'Заголовок в поиске', 'Search title'),
        'seo_description': _text('Təsvir', 'Описание', 'Description'),
        'blocks': _text('Məzmun', 'Содержание', 'Content'),
        'block': _text('Blok', 'Блок', 'Block'),
        'order': _text('Sıra', 'Порядок', 'Order'),
        'place': _text('Məkan', 'Место', 'Place'),
        'event': _text('Əsas seans', 'Основной сеанс', 'Main session'),
        'events': _text('Digər seanslar', 'Другие сеансы', 'Other sessions'),
        'hint': _text('Məkan və ya seans seçin. Sadə mətn üçün bu xanaları boş saxlayın.',
                      'Выберите место или сеанс. Для текстового блока оставьте оба поля пустыми.',
                      'Choose a place or a session. Leave both blank for a text block.'),
        'tips_hint': _text(
            'Birinci sətirdə girişi, sonra hər sətirdə bir məsləhət yazın.',
            'Первая строка — вступление. Каждый следующий пункт пишите с новой строки.',
            'Use the first line for the introduction and a new line for each tip.'),
        'jump_to': _text('Bölməyə keç', 'Перейти к разделу', 'Jump to section'),
        'venues': _text('Məkanlar', 'Места', 'Venues'),
        'sections': _text('Bölmələr', 'Разделы', 'Sections'),
        'section': _text('Bölmə', 'Раздел', 'Section'),
        'play_hint': _text(
            'Müqayisə cədvəli üçün Bakıdakı oyun mərkəzlərini seçin. Sıranı rəqəmlə göstərin. Yaş və qiymət avtomatik yenilənir.',
            'Выберите игровые центры Баку и задайте порядок числом. Возраст и цены в сравнении обновляются из карточек.',
            'Choose Baku play centres and set the order by number. Ages and prices come from each listing.'),
        'play_tip': _text(
            'Məkanı ayrıca göstərmək üçün başlıq və ya mətn yazın. Sual-cavab üçün məkan seçmədən başlıqda sualı, mətndə cavabı yazın.',
            'Добавьте подзаголовок или текст, чтобы выделить место отдельной карточкой. Для FAQ оставьте место пустым, впишите вопрос в подзаголовок и ответ в текст.',
            'Add a heading or text to feature a venue. For an FAQ leave the venue blank, use the heading for the question and the text for the answer.'),
        'format_hint': _text(
            'Abzaslar arasında boş sətir saxlayın. Siyahı üçün sətri “- ”, məsləhət üçün “> ” ilə başlayın.',
            'Разделяйте абзацы пустой строкой. Начните строку с «- » для списка или с «> » для совета.',
            'Leave a blank line between paragraphs. Start a line with “- ” for a list item or “> ” for a tip.'),
        'subheading': _text('Alt başlıq', 'Подзаголовок', 'Subheading'),
        'text': _text('Mətn', 'Текст', 'Text'),
        'featured': _text('Bölmədə önə çıxar', 'На обложку раздела', 'Feature on the collections page'),
        'publish': _text('Dərc et', 'Опубликовать', 'Publish'),
        'guide': _text('Qaralamanı saxladıqdan sonra hər üç dildə baxa bilərsiniz.',
                       'Сохраните черновик, чтобы посмотреть его на всех трёх языках.',
                       'Save a draft to preview all three languages.'),
        'save': _text('Yadda saxla', 'Сохранить', 'Save'),
        'stay': _text('Saxla və davam et', 'Сохранить и продолжить', 'Save and continue'),
        'error': _text('Qeyd olunan sahələri yoxlayın.', 'Проверьте выделенные поля.', 'Check highlighted fields.'),
    }
