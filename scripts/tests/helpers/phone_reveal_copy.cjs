const copy = {
  show: 'Показать номер',
  loading: 'Загрузка…',
  error: 'Не удалось показать номер. Нажмите, чтобы повторить.',
  limit: 'Слишком много запросов. Попробуйте через минуту.',
  call: 'Позвонить',
  copy: 'Скопировать',
  copied: 'Скопировано!',
};

module.exports = `<script id="km-phone-reveal-copy" type="application/json">${JSON.stringify(copy)}</script>`;
