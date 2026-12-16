"""Compare prepared, public venue cards without doing a second catalogue search."""
from django.utils import timezone
from django.utils.translation import override

from catalog.services.age_display import format_age_range
from catalog.services.locations import get_location_translation
from catalog.services.pricing_plans import place_pricing_records, pricing_plan_is_current, serialize_pricing_plan
from catalog.services.pricing_terms import public_tariff_terms


_BANDS = ((1, 3), (4, 6), (7, 12))

_COPY = {
    'az': {
        'heading': 'Oyun mərkəzlərində qiymətlər', 'venue': 'Məkan və rayon', 'age': 'Yaş',
        'price': 'Qiymət', 'unknown_age': 'Yaş göstərilməyib', 'years': 'yaş',
        'filter': 'Uşağın yaşı', 'all': 'Hamısı', 'count': 'Məkan sayı',
        'empty': 'Bu yaş qrupu üçün məkan tapılmadı.', 'reset': 'Bütün yaşlar',
        'expand': 'Hamısını göstər', 'collapse': 'Siyahını yığ',
        'note': 'Qiymət oyun zonasına və həftənin gününə görə dəyişə bilər. Giriş şərtləri üçün məkanın adına toxunun.',
    },
    'ru': {
        'heading': 'Цены в игровых центрах', 'venue': 'Место и район', 'age': 'Возраст',
        'price': 'Цена', 'unknown_age': 'Возраст не указан', 'years': 'лет',
        'filter': 'Возраст ребёнка', 'all': 'Все', 'count': 'Всего мест',
        'empty': 'Для этого возраста мест не нашлось.', 'reset': 'Все возрасты',
        'expand': 'Показать все', 'collapse': 'Свернуть список',
        'note': 'Цена может зависеть от игровой зоны и дня недели. Нажмите на название, чтобы узнать условия входа.',
    },
    'en': {
        'heading': 'Play centre prices', 'venue': 'Venue and district', 'age': 'Age',
        'price': 'Price', 'unknown_age': 'Age not listed', 'years': 'years',
        'filter': 'Child’s age', 'all': 'All', 'count': 'Venues',
        'empty': 'No venues found for this age group.', 'reset': 'All ages',
        'expand': 'Show all', 'collapse': 'Show fewer',
        'note': 'Prices may vary by play area and day of the week. Select a venue to check its admission rules.',
    },
}


def _age_bands(place):
    # A venue may cover only part of a band. Always show its own age limits.
    if place.age_from is None and place.age_to is None:
        return ''
    return ' '.join(
        str(low) for low, high in _BANDS
        if (place.age_to is None or low <= place.age_to)
        and (place.age_from is None or high >= place.age_from)
    )


def _verified_terms(place, prices, language, now):
    """Never attach one tariff's duration to an aggregate or a legacy badge."""
    if prices['source'] != 'pricing_plans' or prices['kind'] not in ('exact', 'from', 'range'):
        return ''
    today = timezone.localdate(now)
    plans = [
        plan for plan in place_pricing_records(place)
        if pricing_plan_is_current(plan, today) and not plan.is_trial
        and (plan.charge_role == 'primary' or plan.is_required)
    ]
    if len(plans) != 1:
        return ''
    plan = plans[0]
    if (plan.product_type not in ('visit', 'admission') or plan.offering_group_id
            or plan.audience_type not in ('all', 'child') or plan.min_people or plan.max_people
            or not plan.source_url.strip() or not plan.verified_at or plan.verified_at > now):
        return ''
    tariff = serialize_pricing_plan(plan, language)
    labels = [tariff['title']]
    if plan.audience_type == 'child':
        labels.append(plan.get_audience_type_display())
    if plan.day_type != 'any':
        labels.append(plan.get_day_type_display())
    if plan.age_from is not None or plan.age_to is not None:
        labels.append(f"{_COPY[language]['age']} {format_age_range(plan.age_from, plan.age_to, language)}")
    labels.extend(public_tariff_terms(tariff, language))
    if tariff['conditions'].strip():
        labels.append(tariff['conditions'].strip())
    return ' · '.join(dict.fromkeys(labels))


def comparison_context(places, language):
    rows = []
    now = timezone.now()
    with override(language):
        for place in places:
            card = place._card_presentation
            prices = card['prices']
            rows.append({
                'id': place.pk, 'name': card['name'], 'name_language': card['name_language'],
                'url': card['url'], 'image': card['image_url'],
                'district': get_location_translation(place.district, language),
                'age': card['age_label'], 'age_hint': card['age_hint'], 'bands': _age_bands(place),
                'price': prices.get('card_label') or prices['label'], 'price_kind': prices['kind'],
                'admission': prices.get('admission_label', ''),
                'terms': _verified_terms(place, prices, language, now),
            })
    return {
        'play_copy': _COPY[language], 'play_rows': rows, 'play_bands': _BANDS,
        'play_examples': [row for row in rows if row['terms']][:2],
    }
