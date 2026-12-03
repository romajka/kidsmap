// The language links work before the optional switching animation is ready.
(function () {
  'use strict';

  document.querySelectorAll('[data-mlang]').forEach(function (picker) {
    picker.addEventListener('click', function (event) {
      if (event.defaultPrevented || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      if (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) return;
      const option = event.target.closest('.km-mlang__option[href]');
      if (!option || option.classList.contains('is-active')) return;

      event.preventDefault();
      const rect = option.getBoundingClientRect();
      const ripple = document.createElement('span');
      ripple.className = 'km-mlang__ripple';
      ripple.style.left = ((event.clientX || rect.left + rect.width / 2) - rect.left) + 'px';
      ripple.style.top = ((event.clientY || rect.top + rect.height / 2) - rect.top) + 'px';
      option.appendChild(ripple);

      for (const item of picker.querySelectorAll('.km-mlang__option')) {
        item.classList.toggle('is-active', item === option);
        item.setAttribute('aria-checked', item === option ? 'true' : 'false');
      }

      const chipFlag = picker.querySelector('.km-mlang__flag img');
      const chipCode = picker.querySelector('.km-mlang__code');
      const optFlag = option.querySelector('.km-mlang__opt-flag img');
      const optCode = option.querySelector('.km-mlang__opt-code');
      picker.classList.add('is-switching');
      window.setTimeout(function () {
        if (chipFlag && optFlag) chipFlag.src = optFlag.src;
        if (chipCode && optCode) chipCode.textContent = optCode.textContent;
      }, 220);
      window.setTimeout(function () {
        window.location.href = option.href;
      }, 380);
    });
  });

  // Restore the real language if the user interrupted the switch with Back.
  window.addEventListener('pageshow', function (event) {
    if (event.persisted && document.querySelector('[data-mlang].is-switching')) window.location.reload();
  });
})();
