const choices = codes => codes.map(code => [code, code]);

// These fixtures model the two JSON scripts rendered by Django. Business tests
// use stable choice codes and only specify wording when a test reads it.
const contract = {
  max_plans: 12,
  product_types: choices(['admission', 'visit', 'lesson', 'membership', 'course', 'addon']),
  billing_modes: choices(['one_time', 'recurring', 'installment']),
  price_kinds: choices(['exact', 'free', 'from', 'range', 'on_request']),
  intervals: [['day', 'День'], ['week', 'Неделя'], ['month', 'Месяц'], ['year', 'Год']],
  quantity_units: choices(['entry', 'visit', 'lesson', 'hour', 'family']),
  audiences: choices(['all', 'adult', 'child']),
  day_types: choices(['any', 'weekday', 'weekend']),
  lesson_formats: choices(['group', 'individual', 'open_visit']),
};

const eventCopy = {
  ru: {description: 'У каждого мероприятия своя цена.', badgeHint: 'Оставьте поля пустыми.'},
  az: {description: 'Qiymət hər tədbir üçün ayrıca göstərilir.', badgeHint: 'Sahələri boş saxlayın.'},
  en: {description: 'The price is specified separately for each event.', badgeHint: 'Leave these fields blank.'},
};

function installPricingConfig(document, language = 'ru', overrides = {}) {
  const defaults = {
    interface: {tariff: 'Тариф', noPrice: 'Цена не указана'},
    labels: {from: 'От', free: 'Бесплатно', onRequest: 'По запросу', conditionsAz: 'Условия (AZ)'},
    special: {monthly: 'Ежемесячная оплата', package: 'Пакет занятий'},
    workflow: {
      once: 'Один платёж', recurring: 'Оплата каждые', installments: 'Количество платежей',
      useWithin: 'Использовать за',
    },
    amounts: {},
    hints: {},
    messages: {
      currency: '{currency} не участвует в фильтре AZN. Автоматической конвертации нет.',
      title: 'название', conditions: 'условия', missing: 'Не заполнены переводы — ',
    },
    policy: {heading: 'Тарифы места', paid: 'Платные услуги', addPaid: 'Добавить платную услугу'},
    events: eventCopy[language],
    periodForms: {month: ['месяц', 'месяца', 'месяцев']},
    titleExamples: {},
    eventExamples: {az: 'Tədbirin qiyməti', ru: 'Цена мероприятия', en: 'Event price'},
  };
  for (const [group, entries] of Object.entries(overrides)) {
    defaults[group] = {...defaults[group], ...entries};
  }
  for (const [id, content] of [['contract', contract], ['copy', defaults]]) {
    const node = document.createElement('script');
    node.id = `km-pricing-editor-${id}`;
    node.type = 'application/json';
    node.textContent = JSON.stringify(content);
    document.body.prepend(node);
  }
}

module.exports = {installPricingConfig};
