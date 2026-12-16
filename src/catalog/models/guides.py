"""Multilingual editorial collections with links to the catalogue and afisha."""
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator, RegexValidator
from django.db import models
from django.urls import reverse
from django.utils import timezone

from catalog.services.guide_urls import BUILTIN_SLUGS, guide_language, validate_guide_slug


slug_rule = RegexValidator(r'^[a-z0-9]+(?:-[a-z0-9]+)*$', 'Используйте латинские строчные буквы, цифры и дефисы.')


class GuideFolder(models.Model):
    key = models.SlugField('Код темы', max_length=48, unique=True, validators=[slug_rule])
    title_az = models.CharField('Название (AZ)', max_length=90)
    title_ru = models.CharField('Название (RU)', max_length=90)
    title_en = models.CharField('Название (EN)', max_length=90)
    icon = models.CharField('Иконка', max_length=48, default='auto_stories',
        validators=[RegexValidator(r'^[a-z0-9_]+$', 'Укажите код иконки Material Symbols.')])
    order = models.PositiveIntegerField('Порядок', default=100)

    class Meta:
        ordering = ('order', 'pk')
        verbose_name = 'Папка подборок'
        verbose_name_plural = 'Папки подборок'

    def __str__(self):
        return getattr(self, 'title_' + guide_language()) or self.key

    def clean(self):
        super().clean()
        if self.key == 'all':
            raise ValidationError({'key': 'Код all зарезервирован для всех тем.'})
        if self.pk and type(self).objects.filter(pk=self.pk).exclude(key=self.key).exists():
            raise ValidationError('Код существующей папки менять нельзя.')


def localized_slug(label):
    return models.SlugField(label, max_length=120, unique=True, null=True, blank=True,
                            validators=[slug_rule])


class GuideCollection(models.Model):
    ART = (('family', 'Семья'), ('winter', 'Новый год'), ('museums', 'Музеи'),
           ('parks', 'Парки'), ('play-centers', 'Игровые центры'), ('sport', 'Спорт'))
    folder = models.ForeignKey(GuideFolder, on_delete=models.PROTECT, related_name='collections', verbose_name='Папка')
    art = models.CharField('Иллюстрация', max_length=24, choices=ART, default='family')
    cover = models.ImageField('Своя обложка', upload_to='collections/%Y/%m/', blank=True,
        validators=[FileExtensionValidator(['jpg', 'jpeg', 'png', 'webp'])])
    featured = models.BooleanField('На обложке раздела', default=False,
        help_text='Если отмечено несколько подборок, первой будет последняя обновлённая.')
    is_published = models.BooleanField('Опубликовано', default=False, db_index=True)
    slug_az = localized_slug('Адрес (AZ)')
    slug_ru = localized_slug('Адрес (RU)')
    slug_en = localized_slug('Адрес (EN)')
    title_az = models.CharField('Заголовок (AZ)', max_length=200, blank=True)
    title_ru = models.CharField('Заголовок (RU)', max_length=200, blank=True)
    title_en = models.CharField('Заголовок (EN)', max_length=200, blank=True)
    intro_az = models.TextField('Вступление (AZ)', blank=True)
    intro_ru = models.TextField('Вступление (RU)', blank=True)
    intro_en = models.TextField('Вступление (EN)', blank=True)
    seo_title_az = models.CharField('SEO-заголовок (AZ)', max_length=200, blank=True)
    seo_title_ru = models.CharField('SEO-заголовок (RU)', max_length=200, blank=True)
    seo_title_en = models.CharField('SEO-заголовок (EN)', max_length=200, blank=True)
    seo_description_az = models.CharField('Описание для поиска (AZ)', max_length=300, blank=True)
    seo_description_ru = models.CharField('Описание для поиска (RU)', max_length=300, blank=True)
    seo_description_en = models.CharField('Описание для поиска (EN)', max_length=300, blank=True)
    created_at = models.DateTimeField('Создано', auto_now_add=True)
    published_at = models.DateTimeField('Первая публикация', null=True, editable=False)
    updated_at = models.DateTimeField('Обновлено', auto_now=True)

    class Meta:
        ordering = ('-updated_at', '-pk')
        verbose_name = 'Подборка'
        verbose_name_plural = 'Подборки'

    def __str__(self):
        return getattr(self, 'title_' + guide_language()) or self.title_ru or self.title_az or self.title_en or 'Черновик'

    def get_absolute_url(self):
        slug = getattr(self, 'slug_' + guide_language())
        if self.is_published and slug:
            return reverse('parent_guide', kwargs={'slug': slug})
        return reverse('collection_preview', kwargs={'pk': self.pk})

    @property
    def is_play_guide(self):
        return all(getattr(self, f'slug_{lang}') == slug
                   for lang, slug in BUILTIN_SLUGS['play-centers'].items())

    def clean(self):
        super().clean()
        original = type(self).objects.filter(pk=self.pk).first() if self.pk else None
        if original and (original.published_at or original.is_play_guide):
            if any(getattr(original, key) != getattr(self, key) for key in ('slug_az', 'slug_ru', 'slug_en')):
                raise ValidationError('После первой публикации ссылки остаются постоянными.')
        # Only the migrated row owns this reserved triplet, even when it is a draft.
        if not (original and original.is_play_guide):
            errors = {}
            for key in ('slug_az', 'slug_ru', 'slug_en'):
                try:
                    validate_guide_slug(getattr(self, key) or '')
                except ValidationError as exc:
                    errors[key] = exc
            if errors:
                raise ValidationError(errors)
        if self.is_published:
            errors = {field: 'Заполните поле перед публикацией.'
                      for language in ('az', 'ru', 'en') for name in ('title', 'intro', 'slug')
                      if not (getattr(self, field := f'{name}_{language}') or '').strip()}
            if errors:
                raise ValidationError(errors)

    def save(self, *args, **kwargs):
        for key in ('slug_az', 'slug_ru', 'slug_en'):
            if not getattr(self, key):
                setattr(self, key, None)
        self.full_clean()
        if self.is_published and not self.published_at:
            self.published_at = timezone.now()
            if kwargs.get('update_fields') is not None:
                kwargs['update_fields'] = {*kwargs['update_fields'], 'published_at', 'updated_at'}
        return super().save(*args, **kwargs)


class GuideBlock(models.Model):
    # Stable in-page anchors and fixed editorial slots survive edits and reordering.
    section_key = models.CharField(max_length=48, null=True, editable=False)
    collection = models.ForeignKey(GuideCollection, on_delete=models.CASCADE, related_name='blocks')
    order = models.PositiveIntegerField('Порядок', default=10)
    title_az = models.CharField('Подзаголовок (AZ)', max_length=200, blank=True)
    title_ru = models.CharField('Подзаголовок (RU)', max_length=200, blank=True)
    title_en = models.CharField('Подзаголовок (EN)', max_length=200, blank=True)
    text_az = models.TextField('Текст (AZ)', blank=True)
    text_ru = models.TextField('Текст (RU)', blank=True)
    text_en = models.TextField('Текст (EN)', blank=True)
    place = models.ForeignKey('Place', verbose_name='Место', null=True, blank=True, on_delete=models.PROTECT)
    event = models.ForeignKey('Event', verbose_name='Основной сеанс', null=True, blank=True, on_delete=models.PROTECT)
    events = models.ManyToManyField('Event', related_name='additional_guide_blocks',
                                    verbose_name='Другие сеансы', blank=True)

    class Meta:
        ordering = ('order', 'pk')
        verbose_name = 'Блок'
        verbose_name_plural = 'Блоки подборки'
        constraints = [models.CheckConstraint(condition=models.Q(place=None) | models.Q(event=None),
                                               name='guide_block_single_source')]

    @property
    def fixed_section(self):
        return bool(self.section_key and not self.section_key.startswith('faq-'))

    def clean(self):
        super().clean()
        if self.place_id and self.event_id:
            raise ValidationError('Выберите место или сеанс. Для второго объекта добавьте отдельный блок.')

    def __str__(self):
        return getattr(self, 'title_' + guide_language()) or f'Блок {self.order}'
