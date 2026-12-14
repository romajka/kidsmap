"""Indexable afisha collections: today, this weekend, theatre, free, ages 3–6…

A collection is a fixed set of public-event filters with its own localized
URL (/tedbirler/hefte-sonu/, /ru/afisha/vyhodnye/, /en/events/weekend/).
Every page is generated from the same public Event reader as the afisha;
nothing here writes data. Collections with fewer than MIN_INDEXABLE_EVENTS
events stay reachable for people but are noindex and absent from sitemaps.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import asdict, dataclass, replace

from django.core.cache import cache
from django.db.models import Case, Count, Max, Q, When
from django.urls import reverse
from django.utils import timezone
from django.utils.text import Truncator
from django.utils.translation import npgettext, override, pgettext, pgettext_lazy

from catalog.services.afisha_urls import AFISHA_LANGUAGES, afisha_language
from catalog.services.event_queries import (
    BAKU,
    EventPeriod,
    event_filter_condition,
    parse_event_period,
    query_public_events,
)
from catalog.services.slugs import build_ascii_slug

MIN_INDEXABLE_EVENTS = 3
CACHE_SECONDS = 15 * 60
STATS_BATCH_SIZE = 32

DIMENSIONS = ('time', 'category', 'age', 'free', 'district', 'lang')
ALLOWED_PAIRS = frozenset({
    ('time', 'category'), ('time', 'free'), ('category', 'age'), ('category', 'district'),
})
QUICK_TIMES = ('today', 'tomorrow', 'weekend', 'this_week')
MONTHS_AHEAD = 2  # current month + 2 next

TIME_SLUGS = {
    'today': {'az': 'bu-gun', 'ru': 'segodnya', 'en': 'today'},
    'tomorrow': {'az': 'sabah', 'ru': 'zavtra', 'en': 'tomorrow'},
    'weekend': {'az': 'hefte-sonu', 'ru': 'vyhodnye', 'en': 'weekend'},
    'this_week': {'az': 'bu-hefte', 'ru': 'na-nedele', 'en': 'this-week'},
}
MONTH_SLUGS = {
    'az': ('yanvar', 'fevral', 'mart', 'aprel', 'may', 'iyun', 'iyul', 'avqust', 'sentyabr', 'oktyabr', 'noyabr', 'dekabr'),
    'ru': ('yanvar', 'fevral', 'mart', 'aprel', 'may', 'iyun', 'iyul', 'avgust', 'sentyabr', 'oktyabr', 'noyabr', 'dekabr'),
    'en': ('january', 'february', 'march', 'april', 'may', 'june', 'july', 'august', 'september', 'october', 'november', 'december'),
}
MONTH_NAMES = (
    pgettext_lazy("Afisha month name", "Январь"),
    pgettext_lazy("Afisha month name", "Февраль"),
    pgettext_lazy("Afisha month name", "Март"),
    pgettext_lazy("Afisha month name", "Апрель"),
    pgettext_lazy("Afisha month name", "Май"),
    pgettext_lazy("Afisha month name", "Июнь"),
    pgettext_lazy("Afisha month name", "Июль"),
    pgettext_lazy("Afisha month name", "Август"),
    pgettext_lazy("Afisha month name", "Сентябрь"),
    pgettext_lazy("Afisha month name", "Октябрь"),
    pgettext_lazy("Afisha month name", "Ноябрь"),
    pgettext_lazy("Afisha month name", "Декабрь"),
)
RU_MONTH_PREPOSITIONAL = ('январе', 'феврале', 'марте', 'апреле', 'мае', 'июне', 'июле', 'августе', 'сентябре', 'октябре', 'ноябре', 'декабре')
RU_MONTH_GENITIVE = ('января', 'февраля', 'марта', 'апреля', 'мая', 'июня', 'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря')

AGE_BANDS = {'0-3': (0, 3), '3-6': (3, 6), '7-12': (7, 12), '12-plus': (12, 17)}
AGE_SLUGS = {
    '0-3': {'az': '0-3-yas', 'ru': '0-3-goda', 'en': 'ages-0-3'},
    '3-6': {'az': '3-6-yas', 'ru': '3-6-let', 'en': 'ages-3-6'},
    '7-12': {'az': '7-12-yas', 'ru': '7-12-let', 'en': 'ages-7-12'},
    '12-plus': {'az': '12-yasdan-boyuk', 'ru': 'ot-12-let', 'en': 'ages-12-plus'},
}
FREE_SLUGS = {'az': 'pulsuz', 'ru': 'besplatnye', 'en': 'free'}
EVENT_LANGUAGES = ('az', 'ru', 'en')
LANG_SLUGS = {
    'az': {'az': 'azerbaycan-dilinde', 'ru': 'rus-dilinde', 'en': 'ingilis-dilinde'},
    'ru': {'az': 'na-azerbajdzhanskom', 'ru': 'na-russkom', 'en': 'na-anglijskom'},
    'en': {'az': 'in-azerbaijani', 'ru': 'in-russian', 'en': 'in-english'},
}
LANG_PHRASES = {
    "az": pgettext_lazy("Afisha language phrase", "на азербайджанском языке"),
    "ru": pgettext_lazy("Afisha language phrase", "на русском языке"),
    "en": pgettext_lazy("Afisha language phrase", "на английском языке"),
}
LANG_CHIPS = {
    "az": pgettext_lazy("Afisha language chip", "На азербайджанском"),
    "ru": pgettext_lazy("Afisha language chip", "На русском"),
    "en": pgettext_lazy("Afisha language chip", "На английском"),
}
TIME_CHIPS = {
    "today": pgettext_lazy("Afisha time chip", "Сегодня"),
    "tomorrow": pgettext_lazy("Afisha time chip", "Завтра"),
    "weekend": pgettext_lazy("Afisha time chip", "Выходные"),
    "this_week": pgettext_lazy("Afisha time chip", "На неделе"),
}
TIME_PHRASES = {
    "today": pgettext_lazy("Afisha time phrase", "сегодня"),
    "tomorrow": pgettext_lazy("Afisha time phrase", "завтра"),
    "weekend": pgettext_lazy("Afisha time phrase", "на выходные"),
    "this_week": pgettext_lazy("Afisha time phrase", "на этой неделе"),
}
FREE_CHIP = pgettext_lazy("Afisha free collection chip", "Бесплатные")
RESERVED_SLUGS = frozenset({'suggest', 'track'})

EXPIRED = object()  # a month collection whose month is over


@dataclass(frozen=True)
class Collection:
    time: str = ''       # QUICK_TIMES key or 'YYYY-MM'
    category: str = ''   # Category.code
    age: str = ''        # AGE_BANDS key
    free: bool = False
    district: str = ''   # location key (baku_nasimi, xirdalan…)
    lang: str = ''       # language the event is held in

    def dims(self) -> tuple[str, ...]:
        return tuple(dim for dim in DIMENSIONS if getattr(self, dim))

    @property
    def is_month(self) -> bool:
        return bool(self.time) and self.time[:1].isdigit()

    def is_allowed(self) -> bool:
        dims = self.dims()
        return len(dims) == 1 or (len(dims) == 2 and dims in ALLOWED_PAIRS)

    def key(self) -> str:
        return '|'.join(f'{dim}={getattr(self, dim)}' for dim in self.dims())

    def params(self) -> dict:
        params = {}
        if self.time:
            params['upcoming_month' if self.is_month else 'date_filter'] = self.time
        if self.category:
            params['category'] = self.category
        if self.age:
            low, high = AGE_BANDS[self.age]
            params.update(age_from=str(low), age_to=str(high))
        if self.free:
            params['free'] = '1'
        if self.district:
            params['district'] = self.district
        if self.lang:
            params['lang'] = self.lang
        return params

    def without(self, dim: str) -> 'Collection':
        return replace(self, **{dim: False if dim == 'free' else ''})

    def segments(self, language: str, categories=None) -> list[str]:
        language = afisha_language(language)
        out = []
        if self.time:
            out.append(_month_slug(self.time, language) if self.is_month else TIME_SLUGS[self.time][language])
        if self.category:
            out.append(category_slug(self.category, language, categories))
        if self.age:
            out.append(AGE_SLUGS[self.age][language])
        if self.free:
            out.append(FREE_SLUGS[language])
        if self.district:
            out.append(district_slug(self.district))
        if self.lang:
            out.append(LANG_SLUGS[language][self.lang])
        return out

    def path(self, language: str, categories=None) -> str:
        return landing_path(language) + ''.join(f'{segment}/' for segment in self.segments(language, categories))

    def paths(self, categories=None) -> dict[str, str]:
        return {language: self.path(language, categories) for language in AFISHA_LANGUAGES}


def landing_path(language) -> str:
    with override(afisha_language(language)):
        return reverse('events_landing')


# ─── slugs ──────────────────────────────────────────────────────────────────

def _month_slug(value: str, language: str) -> str:
    year, month = value.split('-')
    return f'{MONTH_SLUGS[language][int(month) - 1]}-{year}'


def month_window(now=None) -> list[str]:
    today = (now or timezone.now()).astimezone(BAKU).date()
    months, year, month = [], today.year, today.month
    for _ in range(MONTHS_AHEAD + 1):
        months.append(f'{year:04d}-{month:02d}')
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return months


def category_rows() -> dict:
    from catalog.models import Category
    return {category.code: category for category in Category.objects.filter(deleted_at__isnull=True)}


def category_slug(code: str, language: str, categories=None) -> str:
    categories = categories if categories is not None else category_rows()
    category = categories.get(code)
    fallback = build_ascii_slug(code.replace('_', '-').lower(), fallback='category')
    if category is None:
        return fallback
    name = getattr(category, f'name_{language}', '') or category.name_az or category.name
    return build_ascii_slug(name, fallback=fallback)


def known_districts() -> dict:
    """slug -> location key, for Baku districts and other towns/regions."""
    from catalog.services.locations import AZERBAIJAN_REGIONS_MAP, BAKU_DISTRICTS_MAP
    keys = list(BAKU_DISTRICTS_MAP) + [key for key in AZERBAIJAN_REGIONS_MAP if key != 'baku']
    table = {}
    for key in keys:
        table.setdefault(district_slug(key), key)
    return table


def district_slug(key: str) -> str:
    return build_ascii_slug(key.removeprefix('baku_').replace('_', '-'), fallback='district')


def slug_table(language: str, categories=None) -> dict:
    """slug -> (dimension, value) for one language; months are parsed separately."""
    categories = categories if categories is not None else category_rows()
    table = {}
    for key, slugs in TIME_SLUGS.items():
        table[slugs[language]] = ('time', key)
    for key, slugs in AGE_SLUGS.items():
        table[slugs[language]] = ('age', key)
    table[FREE_SLUGS[language]] = ('free', True)
    for code, slug in LANG_SLUGS[language].items():
        table[slug] = ('lang', code)
    for code in sorted(categories, key=lambda code: (categories[code].order, code)):
        table.setdefault(category_slug(code, language, categories), ('category', code))
    for slug, key in known_districts().items():
        table.setdefault(slug, ('district', key))
    return table


_MONTH_RE = re.compile(r'^([a-z]+)-(\d{4})$')


def _parse_month(segment: str, language: str):
    match = _MONTH_RE.match(segment)
    if not match or match.group(1) not in MONTH_SLUGS[language]:
        return None
    return f'{match.group(2)}-{MONTH_SLUGS[language].index(match.group(1)) + 1:02d}'


def resolve_segments(segments, language, *, now=None, categories=None):
    """URL segments -> Collection, EXPIRED (month is over) or None (404).

    Another language's spelling is accepted; the view compares the canonical
    path and redirects.
    """
    language = afisha_language(language)
    categories = categories if categories is not None else category_rows()
    order = [language] + [code for code in AFISHA_LANGUAGES if code != language]
    tables = {}
    values = {}
    for segment in segments:
        if not segment or segment in RESERVED_SLUGS:
            return None
        hit = None
        for code in order:
            month = _parse_month(segment, code)
            if month:
                hit = ('time', month)
                break
            if code not in tables:
                tables[code] = slug_table(code, categories)
            if segment in tables[code]:
                hit = tables[code][segment]
                break
        if hit is None or hit[0] in values:
            return None
        values[hit[0]] = hit[1]
    if not values:
        return None
    collection = Collection(**values)
    if not collection.is_allowed():
        return None
    if collection.is_month:
        window = month_window(now)
        if collection.time < window[0]:
            return EXPIRED
        if collection.time not in window:
            return None
    return collection


def collection_for_query(params, *, categories=None) -> Collection | None:
    """A clean afisha query that equals one collection (old ?date_filter= links)."""
    get = lambda key: str(params.get(key) or '').strip()
    noise = {'view': {'', 'list'}, 'sort': {'', 'date'}}
    handled = {'date_filter', 'category', 'free', 'district', 'lang', 'age_from', 'age_to', 'page'}
    for key in params:
        value = get(key)
        if key in noise:
            if value not in noise[key]:
                return None
        elif key not in handled and value:
            return None
    values = {}
    if get('date_filter'):
        if get('date_filter') not in QUICK_TIMES:
            return None
        values['time'] = get('date_filter')
    if get('category'):
        values['category'] = get('category')
    if get('free'):
        if get('free') != '1':
            return None
        values['free'] = True
    if get('district'):
        if get('district') not in known_districts().values():
            return None
        values['district'] = get('district')
    if get('lang'):
        if get('lang') not in EVENT_LANGUAGES:
            return None
        values['lang'] = get('lang')
    if get('age_from') or get('age_to'):
        band = next((key for key, (low, high) in AGE_BANDS.items()
                     if (get('age_from'), get('age_to')) == (str(low), str(high))), None)
        if band is None:
            return None
        values['age'] = band
    if not values:
        return None
    collection = Collection(**values)
    if collection.category:
        categories = categories if categories is not None else category_rows()
        if collection.category not in categories:
            return None
    return collection if collection.is_allowed() else None


# ─── counts (cached snapshot of every candidate collection) ─────────────────

def collection_queryset(collection: Collection, *, now=None):
    return query_public_events(collection.params(), now=now)


def _stats(collection, now):
    row = collection_queryset(collection, now=now).order_by().aggregate(n=Count('pk'), last=Max('updated_at'))
    return int(row['n'] or 0), row['last']


def _batched_stats(collections, now):
    """Count with the public list's predicates while bounding the aggregate width."""
    results = {}
    for offset in range(0, len(collections), STATS_BATCH_SIZE):
        batch = collections[offset:offset + STATS_BATCH_SIZE]
        parameters = [collection.params() for collection in batch]
        periods = [parse_event_period(params, now=now) for params in parameters]
        earliest = min(period.start for period in periods) if all(period.start for period in periods) else None
        # Collections use upcoming filters, so their public reader excludes cancellations.
        public = query_public_events(period=EventPeriod(earliest, None), now=now).order_by()
        aggregates = {}
        for index, (params, period) in enumerate(zip(parameters, periods, strict=True)):
            condition = event_filter_condition(params, period)
            aggregates[f'count_{index}'] = Count('pk', filter=condition)
            aggregates[f'updated_{index}'] = Max('updated_at', filter=condition)
        row = public.aggregate(**aggregates)
        results.update({
            collection: (int(row[f'count_{index}'] or 0), row[f'updated_{index}'])
            for index, collection in enumerate(batch)
        })
    return results


def _version(now) -> str:
    from catalog.models import Category, Event
    events = Event.objects.order_by().aggregate(n=Count('pk'), last=Max('updated_at'))
    categories = Category.objects.order_by().aggregate(n=Count('pk'), last=Max('updated_at'))
    bucket = int(now.timestamp() // CACHE_SECONDS)
    stamp = lambda value: value.isoformat() if value else '-'
    return (f"{bucket}:{events['n']}:{stamp(events['last'])}:"
            f"{categories['n']}:{stamp(categories['last'])}")


def snapshot(now=None) -> dict:
    """Every candidate collection -> (event count, last update). Cached ~15 min."""
    now = now or timezone.now()
    key = f'afisha-collections:v1:{_version(now)}'
    cached = cache.get(key)
    if cached is not None:
        return {Collection(**values): (count, last) for values, count, last in cached}

    base = query_public_events({}, now=now).order_by()
    category_codes = sorted({code for code in base.values_list('category_id', flat=True) if code})
    known = set(known_districts().values())
    districts = sorted({value for value in base.values_list('venue_snapshot__district', flat=True)
                        if isinstance(value, str) and value in known})
    singles = ([Collection(time=key) for key in QUICK_TIMES]
               + [Collection(time=month) for month in month_window(now)]
               + [Collection(category=code) for code in category_codes]
               + [Collection(age=key) for key in AGE_BANDS]
               + [Collection(free=True)]
               + [Collection(district=key) for key in districts]
               + [Collection(lang=code) for code in EVENT_LANGUAGES])
    result = _batched_stats(singles, now)
    strong = [collection for collection in singles if result[collection][0] >= MIN_INDEXABLE_EVENTS]
    pairs = []
    for first_dim, second_dim in sorted(ALLOWED_PAIRS):
        for first in (c for c in strong if c.dims() == (first_dim,)):
            for second in (c for c in strong if c.dims() == (second_dim,)):
                pairs.append(replace(first, **{second_dim: getattr(second, second_dim)}))
    result.update(_batched_stats(pairs, now))
    cache.set(key, [(asdict(c), count, last) for c, (count, last) in result.items()], CACHE_SECONDS)
    return result


def _hub_total(now):
    return query_public_events({}, now=now).order_by().count()


def _parents(collection):
    """Broader pages this one narrows. Time is a search intent of its own, so a
    date page is never a duplicate of the undated hub."""
    dims = collection.dims()
    if len(dims) == 1:
        return [] if dims == ('time',) else [None]
    return [collection.without(dim) for dim in dims if dim != 'time']


def _is_distinct(collection, count, snap, total) -> bool:
    """A page that lists exactly the same events as a broader one is a duplicate."""
    for parent in _parents(collection):
        parent_count = total if parent is None else (snap.get(parent, (None,))[0])
        if parent_count is not None and count >= parent_count:
            return False
    return True


def count_for(collection, *, now=None, snap=None) -> int:
    snap = snap if snap is not None else snapshot(now)
    if collection in snap:
        return snap[collection][0]
    return _stats(collection, now or timezone.now())[0]


def is_indexable(collection, *, now=None, snap=None) -> bool:
    snap = snap if snap is not None else snapshot(now)
    count = count_for(collection, now=now, snap=snap)
    return count >= MIN_INDEXABLE_EVENTS and _is_distinct(collection, count, snap, _hub_total(now))


def _rank(collection) -> tuple:
    dims = collection.dims()
    return (len(dims), DIMENSIONS.index(dims[0]), collection.is_month)


def indexable_collections(now=None) -> list:
    snap = snapshot(now)
    total = _hub_total(now)
    rows = [(c, count, last) for c, (count, last) in snap.items()
            if count >= MIN_INDEXABLE_EVENTS and _is_distinct(c, count, snap, total)]
    return sorted(rows, key=lambda row: (_rank(row[0]), -row[1], row[0].key()))


# ─── labels and copy ────────────────────────────────────────────────────────

def category_name(code, language, categories=None) -> str:
    categories = categories if categories is not None else category_rows()
    category = categories.get(code)
    if category is None:
        return code
    return (getattr(category, f'name_{language}', '') or category.name_az or category.name or code).strip()


def district_name(key, language) -> str:
    from catalog.services.locations import AZERBAIJAN_REGIONS_MAP, BAKU_DISTRICTS_MAP
    if key in BAKU_DISTRICTS_MAP:
        name = BAKU_DISTRICTS_MAP[key].get(language) or key
        with override(language if language in ('az', 'en') else 'ru'):
            return pgettext('Afisha collection district', '{name} район').format(name=name)
    return AZERBAIJAN_REGIONS_MAP.get(key, {}).get(language, key)


def _age_phrase(band, language):
    low, high = AGE_BANDS[band]
    with override(language if language in ('az', 'en') else 'ru'):
        if band == '12-plus':
            return pgettext('Afisha collection age', 'от 12 лет')
        if band == '0-3' and language not in ('az', 'en'):
            return pgettext('Afisha collection age', 'до 3 лет')
        return pgettext('Afisha collection age', '{low}–{high} лет').format(low=low, high=high)


def _month_parts(value):
    year, month = value.split('-')
    return int(year), int(month)


def _localized_label(label, language):
    with override(language):
        return str(label)


def _time_phrase(time, language):
    if not time:
        return ''
    if time[:1].isdigit():
        year, month = _month_parts(time)
        with override(language):
            name = RU_MONTH_PREPOSITIONAL[month - 1] if language == 'ru' else str(MONTH_NAMES[month - 1])
            return pgettext('Afisha collection month', 'в {month} {year}').format(month=name, year=year)
    return _localized_label(TIME_PHRASES[time], language)


def _capital(text):
    return text[:1].upper() + text[1:]


def short_label(collection, language, categories=None) -> str:
    """Chip / breadcrumb label: «Выходные», «Спорт · 3–6 лет»."""
    language = afisha_language(language)
    parts = []
    if collection.time:
        if collection.is_month:
            year, month = _month_parts(collection.time)
            parts.append(f'{_localized_label(MONTH_NAMES[month - 1], language)} {year}')
        else:
            parts.append(_localized_label(TIME_CHIPS[collection.time], language))
    if collection.category:
        parts.append(category_name(collection.category, language, categories))
    if collection.age:
        parts.append(_capital(_age_phrase(collection.age, language)))
    if collection.free:
        parts.append(_localized_label(FREE_CHIP, language))
    if collection.district:
        parts.append(district_name(collection.district, language))
    if collection.lang:
        parts.append(_localized_label(LANG_CHIPS[collection.lang], language))
    return ' · '.join(parts)


def heading(collection, language, categories=None) -> str:
    """The H1, phrased the way parents search."""
    language = afisha_language(language)
    c = collection
    category = category_name(c.category, language, categories) if c.category else ''
    district = district_name(c.district, language) if c.district else ''
    time = _time_phrase(c.time, language)
    age = _age_phrase(c.age, language) if c.age else ''
    with override(language):
        if language != 'az' and c.dims() == ('time',):
            return pgettext('Afisha collection heading', 'Детская афиша Баку {time}').format(time=time)

        if category and language != 'az':
            if age:
                subject = pgettext('Afisha collection heading', '{category} для детей {age}').format(
                    category=category, age=age,
                )
            else:
                subject = pgettext('Afisha collection heading', '{category} для детей').format(category=category)
        elif c.free and (language == 'az' or not age):
            subject = pgettext('Afisha collection heading', 'Бесплатные детские мероприятия')
        elif age:
            subject = pgettext('Afisha collection heading', 'Мероприятия для детей {age}').format(age=age)
        else:
            subject = pgettext('Afisha collection heading', 'Детские мероприятия')
        place = '' if district else pgettext('Afisha collection heading', 'в Баку')
        event_language = str(LANG_PHRASES[c.lang]) if c.lang else ''

    if language == 'az':
        # «İdman: Bakıda həftə sonu uşaqlar üçün tədbirlər»
        prefix = f'{category}: ' if category else ''
        month = f'{time}: ' if c.is_month else ''
        quick = time if c.time and not c.is_month else ''
        text = _capital(' '.join(part for part in (place, quick, event_language, subject) if part))
        return f'{prefix}{month}{text}' + (f' — {district}' if district else '')

    where = f'— {district}' if district else place
    return ' '.join(part for part in (subject, event_language, where, time) if part)


def seo_title(collection, language, categories=None) -> str:
    from catalog.services.seo import build_branded_seo_title
    return build_branded_seo_title(heading(collection, language, categories))


def listings_word(count, language) -> str:
    with override(language if language in {"az", "en"} else "ru"):
        message = npgettext("Afisha listings count", "%(count)s запись", "%(count)s записей", count)
    return message % {"count": count}


def meta_description(title, language, count) -> str:
    with override(afisha_language(language)):
        if count:
            message = pgettext(
                "Afisha search description",
                "%(title)s. Выберите, куда пойти с ребёнком: в расписании — даты, площадки, возраст и цены.",
            )
        else:
            message = pgettext("Afisha search description", "%(title)s. Сейчас в этой подборке нет событий.")
    return Truncator(message % {'title': title}).chars(158, truncate='…')


def _month_in_date(month, language):
    if language == 'ru':
        return RU_MONTH_GENITIVE[month - 1]
    name = str(MONTH_NAMES[month - 1])
    return name.lower() if language == 'az' else name


def _format_moment(value, language):
    local = value.astimezone(BAKU)
    language = language if language in ('ru', 'en') else 'az'
    with override(language):
        pattern = pgettext('Afisha event time', '{day} {month} в {time}')
        return pattern.format(day=local.day, month=_month_in_date(local.month, language), time=local.strftime('%H:%M'))


def format_day(value, language) -> str:
    local = value.astimezone(BAKU)
    language = language if language in ('ru', 'en') else 'az'
    with override(language):
        pattern = pgettext('Afisha event date', '{day} {month} {year}')
        return pattern.format(day=local.day, month=_month_in_date(local.month, language), year=local.year)


def _schedule_picks(queryset, now, language):
    """Two attendable options, preferring the next start and different titles."""
    options = queryset.filter(end_datetime__gt=now).order_by(
        Case(When(start_datetime__gt=now, then=0), default=1), 'start_datetime', 'pk',
    )
    first = options.first()
    if first is None:
        return []
    name_field = f'name_{language}' if getattr(first, f'name_{language}') else 'name'
    second = options.exclude(**{name_field + '__iexact': getattr(first, name_field)}).first()
    picks = []
    with override(language):
        for event in (first, second):
            if event is None:
                continue
            when = _format_moment(event.start_datetime, language)
            if event.start_datetime <= now:
                end = _format_moment(event.end_datetime, language)
                when = pgettext('Afisha schedule example', 'идёт до {end}').format(end=end)
            snapshot = event.public_venue(language)
            venue = snapshot.get('label') or event.venue_label or snapshot.get('address') or event.address_i18n(language)
            if event.event_format == 'online':
                venue = pgettext('Afisha schedule example', 'Онлайн')
            price = event.price_display if event.price_mode not in ('unknown', 'legacy') or event.is_free else ''
            langs = ', '.join(entry['name'] for entry in event.language_list)
            details = ' · '.join(part for part in (when, venue, event.age_public_label, langs, price) if part)
            picks.append({'name': event.name_i18n(language), 'url': event.get_absolute_url(), 'details': details})
    return picks


def collection_facts(queryset, *, now, language) -> dict:
    """Published schedule facts, including the actual last edit among listed records."""
    from catalog.services.event_presentation import LEGACY_FREE_PATTERN
    language = afisha_language(language)
    base = queryset.order_by()
    free = Q(price_mode='free') | Q(price_mode='legacy', price_text__iregex=LEGACY_FREE_PATTERN)
    ages = Q(age_from__isnull=False) | Q(age_to__isnull=False)
    facts = base.aggregate(total=Count('pk'), free=Count('pk', filter=free),
                           ages_listed=Count('pk', filter=ages), updated=Max('updated_at'),
                           running=Count('pk', filter=Q(start_datetime__lte=now, end_datetime__gt=now)))
    facts['updated'] = format_day(facts['updated'], language) if facts['updated'] else ''
    facts['picks'] = _schedule_picks(base, now, language) if facts['total'] else []
    return facts


def answer_text(title, facts, language) -> str:
    """Count schedule entries, including separate performances of the same show."""
    language = afisha_language(language)
    total, free = facts['total'], facts['free']
    with override(language):
        if not total:
            return pgettext(
                'Afisha schedule answer', 'В подборке «%(title)s» сейчас нет мероприятий.',
            ) % {'title': title}
        count = listings_word(total, language)
        if free == total:
            return pgettext(
                'Afisha schedule answer', 'В расписании %(count)s, все бесплатные.',
            ) % {'count': count}
        if free:
            return pgettext(
                'Afisha schedule answer', 'В расписании %(count)s, из них бесплатных — %(free)s.',
            ) % {'count': count, 'free': free}
        return pgettext('Afisha schedule answer', 'В расписании %(count)s.') % {'count': count}


def faq_items(collection, title, facts, language) -> list:
    """Questions parents ask, answered only from the collection's own data."""
    language = afisha_language(language)
    total, free = facts['total'], facts['free']
    with override(language):
        if collection is None:
            question = pgettext('Afisha collection FAQ', 'Сколько детских мероприятий сейчас в афише Баку?')
        else:
            question = pgettext(
                'Afisha collection FAQ', 'Сколько мероприятий в подборке «%(title)s»?',
            ) % {'title': title}
        items = [{
            'q': question,
            'a': pgettext(
                'Afisha collection FAQ',
                'В расписании %(count)s. Каждый сеанс одной программы учитывается отдельно.',
            ) % {'count': listings_word(total, language)},
        }]
        if collection is None or not collection.free:
            if free:
                free_answer = pgettext(
                    'Afisha collection FAQ',
                    'Да, бесплатных — %(free)s. Все бесплатные события афиши собраны в отдельной подборке.',
                ) % {'free': free}
            else:
                free_answer = pgettext(
                    'Afisha collection FAQ',
                    'В этой подборке сейчас нет событий с подтверждённым бесплатным входом.',
                )
            items.append({'q': pgettext('Afisha collection FAQ', 'Есть ли бесплатные мероприятия?'),
                          'a': free_answer})
        if facts['ages_listed']:
            items.append({
                'q': pgettext('Afisha collection FAQ', 'Для какого возраста эти мероприятия?'),
                'a': pgettext(
                    'Afisha collection FAQ',
                    'Возраст зависит от программы. В карточке указаны рекомендации по возрасту, '
                    'если их предоставил организатор.',
                ),
            })
        items.append({
            'q': pgettext('Afisha collection FAQ', 'Как записаться или купить билет?'),
            'a': pgettext(
                'Afisha collection FAQ',
                'Откройте карточку мероприятия: там указан способ записи — сайт организатора, '
                'WhatsApp или звонок. KidsMap не продаёт билеты и не берёт комиссию; '
                'цену и условия уточняйте у организатора.',
            ),
        })
    return items


# ─── links between collections ──────────────────────────────────────────────

_ICONS = {'category': 'interests', 'age': 'child_care', 'free': 'redeem', 'district': 'location_on', 'lang': 'translate'}
_TIME_ICONS = {'today': 'today', 'tomorrow': 'wb_sunny', 'weekend': 'weekend', 'this_week': 'date_range'}


def _icon(collection):
    dims = collection.dims()
    if dims == ('time',):
        return _TIME_ICONS.get(collection.time, 'calendar_month')
    return _ICONS.get(dims[-1], 'event')


def link(collection, count, language, categories=None) -> dict:
    return {'url': collection.path(language, categories), 'label': short_label(collection, language, categories),
            'count': count, 'icon': _icon(collection), 'key': collection.key()}


def related_links(collection, language, *, now=None, limit=10, categories=None) -> list:
    """Indexable neighbours of a collection, most useful first."""
    categories = categories if categories is not None else category_rows()
    good = {c: count for c, count, _last in indexable_collections(now) if c != collection}
    picks = []

    def add(candidates):
        for c in sorted(candidates, key=lambda c: (-good[c], c.key())):
            if c not in picks:
                picks.append(c)

    if collection.time:
        add([c for c in good if c.time == collection.time and len(c.dims()) == 2])
        add([c for c in good if c.dims() == ('time',) and c.is_month == collection.is_month])
    if collection.category:
        add([c for c in good if c.category == collection.category])
        add([c for c in good if c.dims() == ('category',)])
    for dim in ('age', 'free', 'district', 'lang'):
        if getattr(collection, dim):
            add([c for c in good if c.dims() == (dim,)])
    add([c for c in good if c.dims() == ('time',)])
    add([c for c in good if c.dims() == ('free',)])
    add([c for c in good if c.dims() == ('category',)])
    return [link(c, good[c], language, categories) for c in picks[:limit]]


def hub_links(language, *, now=None, limit=18, categories=None) -> list:
    """Collections linked from the main afisha page (single dimension, indexable)."""
    categories = categories if categories is not None else category_rows()

    now = now or timezone.now()
    # Only single-filter collections appear on the hub. Count the fixed filters
    # together, including events earlier today that belong to a whole-day chip.
    periods = [Collection(time=key) for key in (*QUICK_TIMES, *month_window(now))]
    facets = periods + [Collection(age=band) for band in AGE_BANDS] + [Collection(free=True)]
    facets.extend(Collection(lang=code) for code in EVENT_LANGUAGES)
    predicates = {}
    for index, facet in enumerate(facets):
        params = facet.params()
        period = parse_event_period(params, now=now)
        predicates[f'facet_{index}'] = Count('pk', filter=event_filter_condition(params, period))
    earliest = min(parse_event_period(facet.params(), now=now).start for facet in periods)
    public = query_public_events(period=EventPeriod(earliest, None), now=now).order_by()
    totals = public.aggregate(**predicates, active=Count('pk', filter=Q(end_datetime__gt=now)))
    counts = Counter({facet: totals[f'facet_{index}'] for index, facet in enumerate(facets)})
    districts = set(known_districts().values())
    groups = (public.filter(end_datetime__gt=now).values('category_id', 'venue_snapshot__district')
              .annotate(count=Count('pk')))
    for row in groups:
        if row['category_id']:
            counts[Collection(category=row['category_id'])] += row['count']
        district = row['venue_snapshot__district']
        if isinstance(district, str) and district in districts:
            counts[Collection(district=district)] += row['count']
    rows = [(c, count) for c, count in counts.items()
            if count >= MIN_INDEXABLE_EVENTS and _is_distinct(c, count, counts, totals['active'])]
    rows.sort(key=lambda row: (_rank(row[0]), -row[1], row[0].key()))
    return [link(c, count, language, categories) for c, count in rows[:limit]]


def quick_urls(collection, language, *, now=None, categories=None):
    """Date chips on a collection page keep its other filter when such a page exists."""
    categories = categories if categories is not None else category_rows()
    snap = snapshot(now)
    rest = collection.without('time') if collection.time else collection
    urls = {'all': rest.path(language, categories) if rest.dims() else landing_path(language)}
    counts = {'total': count_for(rest, now=now, snap=snap) if rest.dims() else None}
    for key in QUICK_TIMES:
        target = replace(rest, time=key)
        if not target.is_allowed():
            target = Collection(time=key)
        urls[key] = target.path(language, categories)
        counts[key] = count_for(target, now=now, snap=snap)
    return urls, counts


def landing_quick_urls(language) -> dict:
    urls = {key: Collection(time=key).path(language) for key in QUICK_TIMES}
    urls['all'] = landing_path(language)
    return urls
