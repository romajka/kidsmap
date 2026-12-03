(() => {
  'use strict';
  const copyElement = document.getElementById('km-working-draft-copy');
  if (!copyElement) return;
  const copy = JSON.parse(copyElement.textContent);
  document.addEventListener('click', async event => {
    const button = event.target.closest('[data-working-draft-delete]');
    if (!button || button.disabled || !window.kmModal?.confirm) return;
    event.preventDefault();
    const card = button.closest('[data-working-draft-id]');
    const error = card?.querySelector('[data-working-draft-error]');
    const confirmed = await window.kmModal.confirm({
      title: copy.title,
      message: copy.message,
      confirmText: copy.confirmText,
      cancelText: copy.cancelText
    });
    if (!confirmed || button.disabled) return;
    button.disabled = true;
    if (error) error.hidden = true;
    try {
      const response = await fetch(button.dataset.url, {
        method: 'DELETE', credentials: 'same-origin',
        headers: {'Content-Type': 'application/json', 'X-CSRFToken': document.querySelector('[name=csrfmiddlewaretoken]')?.value || ''},
        body: JSON.stringify({expected_version: Number(button.dataset.version)})
      });
      if (!response.ok) throw Object.assign(new Error('discard'), {status: response.status});
      location.reload();
    } catch (failure) {
      if (error) {
        error.textContent = failure.status === 409 ? copy.conflict : copy.failure;
        error.hidden = false;
      }
      button.disabled = false;
    }
  });
})();
