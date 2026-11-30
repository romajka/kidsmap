(function () {
  const map = document.querySelector("#detail-map[data-map-embed-url]");
  if (map) {
    const iframe = document.createElement("iframe");
    iframe.className = "detail-map";
    iframe.src = map.dataset.mapEmbedUrl;
    iframe.loading = "lazy";
    iframe.referrerPolicy = "no-referrer-when-downgrade";
    iframe.title = map.dataset.mapEmbedTitle;
    map.replaceWith(iframe);
  }

  // Tariff list: reveal the rows past the third one.
  const plansToggle = document.getElementById("pricing-plans-toggle");
  const plansContainer = document.getElementById("pricing-plans-container");
  if (plansToggle && plansContainer) {
    const label = plansToggle.querySelector(".detail-toggle__text");
    plansToggle.addEventListener("click", function () {
      const expanded = plansToggle.getAttribute("aria-expanded") !== "true";
      plansToggle.setAttribute("aria-expanded", String(expanded));
      plansContainer.querySelectorAll(".detail-plans__row--hidden").forEach(function (row) {
        row.hidden = !expanded;
      });
      if (label) {
        label.textContent = expanded
          ? plansToggle.getAttribute("data-hide-text")
          : plansToggle.getAttribute("data-show-text");
      }
    });
  }

  // Smooth scroll to map from contacts address card
  document.addEventListener('click', function(e) {
    const addressLink = e.target.closest('a.detail-contacts__row--address[href="#map"]');
    if (!addressLink) return;
    const target = document.getElementById('map');
    if (target) {
      e.preventDefault();
      target.scrollIntoView({ behavior: 'smooth', block: 'start' });
      history.pushState(null, '', '#map');
    }
  });

  // Copy address handler
  document.addEventListener('click', function(e) {
    const btn = e.target.closest('[data-copy-address]');
    if (!btn) return;
    e.preventDefault();
    const text = btn.getAttribute('data-copy-address');
    if (!text) return;
    if (navigator.clipboard && window.isSecureContext) {
      navigator.clipboard.writeText(text);
    } else {
      const ta = document.createElement('textarea');
      ta.value = text;
      ta.style.position = 'fixed';
      ta.style.left = '-9999px';
      document.body.appendChild(ta);
      ta.select();
      document.execCommand('copy');
      ta.remove();
    }
    btn.classList.add('is-copied');
    const textSpan = btn.querySelector('.km-copy-text');
    const originalText = textSpan ? textSpan.textContent : '';
    if (textSpan) textSpan.textContent = btn.dataset.copiedLabel;
    setTimeout(function() {
      btn.classList.remove('is-copied');
      if (textSpan) textSpan.textContent = originalText;
    }, 2000);
  });

  // Review composer: rating, prompt chips, length meter and submit gating.
  const form = document.querySelector("[data-review-form]");
  if (form) {
    const starsBox = form.querySelector("[data-review-stars]");
    const starButtons = Array.from(form.querySelectorAll(".detail-stars__btn"));
    const ratingInput = form.querySelector("[data-review-rating-input]");
    const starHint = form.querySelector("[data-review-star-hint]");
    const textarea = form.querySelector("[data-review-text]");
    const counter = form.querySelector("[data-review-counter]");
    const lengthHint = form.querySelector("[data-review-length-hint]");
    const submit = form.querySelector("[data-review-submit]");
    const minLength = parseInt((textarea && textarea.getAttribute("data-min-length")) || "3", 10);
    const maxLength = parseInt((textarea && textarea.getAttribute("maxlength")) || "1000", 10);

    function paintStars(value) {
      starButtons.forEach(function (button, index) {
        const filled = index < value;
        button.classList.toggle("is-filled", filled);
        button.setAttribute("aria-checked", String(index + 1 === value));
      });
      if (starHint) {
        starHint.textContent = value
          ? starsBox.getAttribute("data-hint-" + value)
          : starsBox.getAttribute("data-hint-empty");
        starHint.classList.toggle("is-set", Boolean(value));
      }
    }

    function refresh() {
      const value = parseInt(ratingInput.value || "0", 10);
      const length = textarea ? textarea.value.trim().length : 0;
      const hasRating = value >= 1 && value <= 5;
      const isSending = form.getAttribute("aria-busy") === "true";
      const ready = hasRating && length >= minLength && length <= maxLength && !isSending;
      if (counter) counter.textContent = length + " / " + maxLength;
      if (lengthHint) {
        if (isSending) {
          lengthHint.textContent = lengthHint.getAttribute("data-sending");
        } else if (length === 0) {
          lengthHint.textContent = lengthHint.getAttribute("data-need-text");
        } else if (length < minLength) {
          lengthHint.textContent = lengthHint.getAttribute("data-more-text") + " " + (minLength - length);
        } else if (length > maxLength) {
          lengthHint.textContent = lengthHint.getAttribute("data-too-long");
        } else if (!hasRating) {
          lengthHint.textContent = lengthHint.getAttribute("data-need-rating");
        } else {
          lengthHint.textContent = lengthHint.getAttribute("data-ready-text");
        }
        lengthHint.classList.toggle("is-ready", ready);
      }
      if (submit) submit.disabled = isSending || length < minLength || length > maxLength;
    }

    starButtons.forEach(function (button, index) {
      const value = index + 1;
      button.addEventListener("click", function () {
        ratingInput.value = String(value);
        ratingInput.dispatchEvent(new Event("change", { bubbles: true }));
        paintStars(value);
        refresh();
      });
      button.addEventListener("keydown", function (event) {
        let next = null;
        if (event.key === "ArrowRight" || event.key === "ArrowUp") next = Math.min(5, value + 1);
        if (event.key === "ArrowLeft" || event.key === "ArrowDown") next = Math.max(1, value - 1);
        if (next === null) return;
        event.preventDefault();
        starButtons[next - 1].focus();
        ratingInput.value = String(next);
        ratingInput.dispatchEvent(new Event("change", { bubbles: true }));
        paintStars(next);
        refresh();
      });
    });

    form.querySelectorAll("[data-review-chip]").forEach(function (chip) {
      chip.addEventListener("click", function () {
        if (!textarea) return;
        const phrase = chip.getAttribute("data-review-chip") || "";
        const current = textarea.value.trim();
        textarea.value = (current ? current + " " + phrase : phrase).slice(0, maxLength);
        textarea.focus();
        refresh();
      });
    });

    if (textarea) textarea.addEventListener("input", refresh);
    form.addEventListener("review:state-change", refresh);
    form.addEventListener("reset", function () {
      window.setTimeout(function () { paintStars(parseInt(ratingInput.value || "0", 10)); refresh(); }, 0);
    });
    window.addEventListener("pageshow", function () {
      paintStars(parseInt(ratingInput.value || "0", 10));
      refresh();
    });
    paintStars(parseInt(ratingInput.value || "0", 10));
    refresh();
  }

  // Share panel: copy the canonical page URL.
  const sharePanel = document.querySelector("[data-share-panel]");
  if (sharePanel) {
    const copyButton = sharePanel.querySelector("[data-share-copy]");
    const copyLabel = sharePanel.querySelector("[data-share-copy-label]");
    if (copyButton && copyLabel) {
      let resetTimer = null;
      copyButton.addEventListener("click", function () {
        const url = sharePanel.getAttribute("data-share-url") || window.location.href;
        const done = function () {
          copyButton.classList.add("is-copied");
          copyLabel.textContent = copyButton.getAttribute("data-copied-label");
          clearTimeout(resetTimer);
          resetTimer = setTimeout(function () {
            copyButton.classList.remove("is-copied");
            copyLabel.textContent = copyButton.getAttribute("data-copy-label");
          }, 1800);
        };
        if (navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard.writeText(url).then(done).catch(function () {});
        }
      });
    }
  }
})();
