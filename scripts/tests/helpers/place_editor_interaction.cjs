const messages = {
  fields: {
    phone: 'В телефоне используйте цифры, пробелы, скобки, дефис и + в начале.',
    title: 'Проверьте отмеченные поля',
    chars: 'символов',
    lines: 'строк',
    required: 'Заполните это поле.',
    invalid: 'Проверьте формат значения.',
    long: 'Сократите текст до указанного ограничения.',
  },
  check: {
    busy: 'Проверяем данные…',
    ready: 'Обязательные данные заполнены. Откройте предпросмотр перед отправкой.',
    changed: 'Данные изменились во время проверки. Проверьте заполнение ещё раз.',
    failed: 'Проверка не завершилась. Введённые данные остались в форме. Повторите попытку.',
  },
  recovery: {
    notice: 'Часть фотографий не успела загрузиться до закрытия страницы. Уже загруженные фото восстановлены. Добавьте недостающие заново или сохраните только доступные.',
    keep: 'Сохранить доступные фотографии',
  },
};

function installMessages(document, copy = messages) {
  const node = document.createElement('script');
  node.id = 'km-place-editor-interaction';
  node.type = 'application/json';
  node.textContent = JSON.stringify(copy);
  document.head.append(node);
}

module.exports = {messages, installMessages};
