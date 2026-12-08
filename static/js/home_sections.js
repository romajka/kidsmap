// Home page section behaviour, moved out of home.html (cached between visits).

  (function () {
    const navigation = performance.getEntriesByType("navigation")[0];
    if (navigation && navigation.type !== "navigate") return;
    const hash = window.location.hash;
    const target = document.getElementById(hash.slice(1));
    if (!target?.matches("#home-sp-title, #home-afisha, #home-parent-guide, #how-it-works, #add-place, #faq")) return;

    const sceneStyles = target.matches("#how-it-works, #add-place, #faq") ? ", #home-scene-layout-styles" : "";
    const guideStyles = target.matches("#home-parent-guide, #how-it-works, #add-place, #faq") ? ", #home-guide-styles" : "";
    const styles = document.querySelectorAll(
      "#home-rail-card-refinements, #home-rail-card-styles, #home-specialist-styles,"
      + " #home-event-controls-styles, #home-afisha-card-styles, #home-section-styles, #home-phone-styles"
      + sceneStyles + guideStyles,
    );
    if (!styles.length) return;

    // The native fragment scroll can run before the sections above it have their final height.
    const interaction = new AbortController();
    const cancel = () => interaction.abort();
    for (const event of ["wheel", "touchstart", "pointerdown", "keydown"]) {
      window.addEventListener(event, cancel, { passive: true, signal: interaction.signal });
    }
    document.addEventListener("DOMContentLoaded", async () => {
      try {
        if (interaction.signal.aborted || !window.KidsMapLoadDeferredStyle) return;
        const pageLoaded = document.readyState === "complete" ? undefined : new Promise(resolve => {
          window.addEventListener("load", resolve, { once: true });
        });
        await Promise.all([...Array.from(styles, window.KidsMapLoadDeferredStyle), pageLoaded]);
        await document.fonts?.ready;
        await new Promise(resolve => requestAnimationFrame(resolve));
        if (!interaction.signal.aborted && window.location.hash === hash) {
          target.scrollIntoView({ block: "start", behavior: "instant" });
        }
      } finally {
        interaction.abort();
      }
    }, { once: true });
  })();

  (function () {
    document.querySelectorAll("[data-review-stars]").forEach(function (picker) {
      const input = picker.parentElement.querySelector("[data-rating-input]");
      if (!input) return;
      const stars = Array.from(picker.querySelectorAll(".review-star"));

      function paint(value) {
        stars.forEach((star, idx) => {
          star.classList.toggle("active", idx < value);
        });
      }

      stars.forEach((star) => {
        const value = Number(star.dataset.value || 0);
        star.addEventListener("mouseenter", function () {
          paint(value);
        });
        star.addEventListener("click", function () {
          input.value = String(value);
          paint(value);
        });
      });

      picker.addEventListener("mouseleave", function () {
        paint(Number(input.value || 0));
      });

      paint(Number(input.value || 0));
    });
  })();

  (function () {
    window.kidsMapInitLocationTreeSelect?.();

    function initCategorySelect() {
      const container = document.querySelector('[data-category-select]');
      if (!container) return;
      const trigger = container.querySelector('.km-category-trigger');
      const triggerIcon = container.querySelector('[data-category-trigger-icon]');
      const triggerText = container.querySelector('[data-category-trigger-text]');
      const dropdown = container.querySelector('.km-category-dropdown');
      const targetSelect = document.querySelector('select[name="category"]');
      if (!trigger || !dropdown || !targetSelect) return;

      function toggleDropdown() {
        const isHidden = dropdown.hidden;
        if (isHidden) {
          openDropdown();
        } else {
          closeDropdown();
        }
      }

      function openDropdown() {
        dropdown.hidden = false;
        trigger.setAttribute('aria-expanded', 'true');
        const activeOpt = dropdown.querySelector('.km-category-option.is-active') || dropdown.querySelector('.km-category-option');
        if (activeOpt) {
          activeOpt.setAttribute('tabindex', '0');
          activeOpt.focus();
        }
      }

      function closeDropdown() {
        dropdown.hidden = true;
        trigger.setAttribute('aria-expanded', 'false');
        trigger.focus();
      }

      dropdown.querySelectorAll('.km-category-option').forEach(option => {
        option.setAttribute('tabindex', '-1');
        option.addEventListener('click', function (e) {
          const value = option.dataset.value;
          selectValue(value);
        });
      });

      function selectValue(value) {
        targetSelect.value = value;
        targetSelect.dispatchEvent(new Event('change', { bubbles: true }));
        closeDropdown();
      }

      function updateTrigger() {
        const selectedVal = targetSelect.value;
        dropdown.querySelectorAll('.km-category-option').forEach(opt => {
          if (opt.dataset.value === selectedVal) {
            opt.classList.add('is-active');
            opt.setAttribute('aria-selected', 'true');
          } else {
            opt.classList.remove('is-active');
            opt.setAttribute('aria-selected', 'false');
          }
        });

        const activeOpt = dropdown.querySelector(`.km-category-option[data-value="${selectedVal}"]`) || dropdown.querySelector('.km-category-option[data-value=""]');
        if (activeOpt) {
          triggerText.textContent = activeOpt.querySelector('.km-category-option-text').textContent.trim();
          triggerIcon.innerHTML = activeOpt.querySelector('.km-category-option-icon').innerHTML;
          if (selectedVal !== '') {
            container.classList.add('is-active');
          } else {
            container.classList.remove('is-active');
          }
        }
      }

      trigger.addEventListener('click', function (e) {
        e.stopPropagation();
        toggleDropdown();
      });

      trigger.addEventListener('keydown', function (e) {
        if (e.key === 'ArrowDown' || e.key === 'ArrowUp' || e.key === 'Enter' || e.key === ' ') {
          e.preventDefault();
          openDropdown();
        }
      });

      dropdown.addEventListener('keydown', function (e) {
        const active = document.activeElement;
        if (!active || !active.classList.contains('km-category-option')) return;
        const options = Array.from(dropdown.querySelectorAll('.km-category-option'));
        const index = options.indexOf(active);

        switch (e.key) {
          case 'ArrowDown':
            e.preventDefault();
            if (index < options.length - 1) {
              options.forEach(opt => opt.setAttribute('tabindex', '-1'));
              options[index + 1].setAttribute('tabindex', '0');
              options[index + 1].focus();
            }
            break;
          case 'ArrowUp':
            e.preventDefault();
            if (index > 0) {
              options.forEach(opt => opt.setAttribute('tabindex', '-1'));
              options[index - 1].setAttribute('tabindex', '0');
              options[index - 1].focus();
            }
            break;
          case 'Enter':
          case ' ':
            e.preventDefault();
            active.click();
            break;
          case 'Escape':
            e.preventDefault();
            closeDropdown();
            break;
        }
      });

      document.addEventListener('click', function (e) {
        if (!container.contains(e.target)) {
          dropdown.hidden = true;
          trigger.setAttribute('aria-expanded', 'false');
        }
      });

      targetSelect.addEventListener('change', updateTrigger);
      updateTrigger();
    }

    initCategorySelect();

    function initAgeSelect() {
      const container = document.querySelector('[data-age-select]');
      if (!container) return;
      const trigger = container.querySelector('.km-age-trigger');
      const triggerText = container.querySelector('[data-age-value-text]');
      const dropdown = container.querySelector('.km-age-dropdown');
      const inputFrom = container.querySelector('input[name="age_from"]');
      const inputTo = container.querySelector('input[name="age_to"]');
      const applyBtn = container.querySelector('[data-age-apply-btn]');
      const presetItems = container.querySelectorAll('.km-age-preset-item');
      if (!trigger || !dropdown || !inputFrom || !inputTo) return;

      const allLabel = container.dataset.allLabel || 'Все возрасты';
      const unit = container.dataset.unit || 'лет';

      function toggleDropdown() {
        const isHidden = dropdown.hidden;
        if (isHidden) {
          openDropdown();
        } else {
          closeDropdown();
        }
      }

      function openDropdown() {
        dropdown.hidden = false;
        container.classList.add('is-open');
        trigger.setAttribute('aria-expanded', 'true');
        const activeItem = dropdown.querySelector('.km-age-preset-item.is-active') || dropdown.querySelector('.km-age-preset-item');
        if (activeItem) {
          activeItem.setAttribute('tabindex', '0');
          activeItem.focus();
        }
      }

      function closeDropdown() {
        dropdown.hidden = true;
        container.classList.remove('is-open');
        trigger.setAttribute('aria-expanded', 'false');
        trigger.focus();
      }

      function updateTriggerLabel() {
        const from = inputFrom.value.trim();
        const to = inputTo.value.trim();

        presetItems.forEach(item => {
          const match = (item.dataset.from || '') === from && (item.dataset.to || '') === to;
          item.classList.toggle('is-active', match);
          item.setAttribute('aria-selected', match ? 'true' : 'false');
        });

        if (!from && !to) {
          triggerText.textContent = allLabel;
          container.classList.remove('is-active');
        } else if (from && to) {
          if (from === to) {
            triggerText.textContent = from + ' ' + unit;
          } else {
            triggerText.textContent = from + '–' + to + ' ' + unit;
          }
          container.classList.add('is-active');
        } else if (from) {
          triggerText.textContent = from + '+ ' + unit;
          container.classList.add('is-active');
        } else if (to) {
          triggerText.textContent = to + ' ' + unit + ' max';
          container.classList.add('is-active');
        }
      }

      presetItems.forEach(item => {
        item.setAttribute('tabindex', '-1');
        item.addEventListener('click', function (e) {
          e.preventDefault();
          const from = item.dataset.from || '';
          const to = item.dataset.to || '';
          inputFrom.value = from;
          inputTo.value = to;
          inputFrom.dispatchEvent(new Event('change', { bubbles: true }));
          updateTriggerLabel();
          closeDropdown();
        });
      });

      if (applyBtn) {
        applyBtn.addEventListener('click', function (e) {
          e.preventDefault();
          inputFrom.dispatchEvent(new Event('change', { bubbles: true }));
          updateTriggerLabel();
          closeDropdown();
        });
      }

      [inputFrom, inputTo].forEach(input => {
        input.addEventListener('keydown', function (e) {
          if (e.key === 'Enter') {
            e.preventDefault();
            if (applyBtn) applyBtn.click();
            else {
              updateTriggerLabel();
              closeDropdown();
            }
          }
        });
      });

      trigger.addEventListener('click', function (e) {
        e.stopPropagation();
        toggleDropdown();
      });

      trigger.addEventListener('keydown', function (e) {
        if (e.key === 'ArrowDown' || e.key === 'ArrowUp' || e.key === 'Enter' || e.key === ' ') {
          e.preventDefault();
          openDropdown();
        }
      });

      dropdown.addEventListener('keydown', function (e) {
        const active = document.activeElement;
        if (!active || !active.classList.contains('km-age-preset-item')) return;
        const items = Array.from(presetItems);
        const index = items.indexOf(active);

        switch (e.key) {
          case 'ArrowDown':
            e.preventDefault();
            if (index < items.length - 1) {
              items.forEach(opt => opt.setAttribute('tabindex', '-1'));
              items[index + 1].setAttribute('tabindex', '0');
              items[index + 1].focus();
            }
            break;
          case 'ArrowUp':
            e.preventDefault();
            if (index > 0) {
              items.forEach(opt => opt.setAttribute('tabindex', '-1'));
              items[index - 1].setAttribute('tabindex', '0');
              items[index - 1].focus();
            }
            break;
          case 'Enter':
          case ' ':
            e.preventDefault();
            active.click();
            break;
          case 'Escape':
            e.preventDefault();
            closeDropdown();
            break;
        }
      });

      function dismissOnOutsideInteraction(e) {
        if (!container.contains(e.target)) {
          dropdown.hidden = true;
          container.classList.remove('is-open');
          trigger.setAttribute('aria-expanded', 'false');
        }
      }
      document.addEventListener('pointerdown', dismissOnOutsideInteraction, true);
      document.addEventListener('focusin', dismissOnOutsideInteraction);

      inputFrom.addEventListener('change', updateTriggerLabel);
      inputTo.addEventListener('change', updateTriggerLabel);
      inputFrom.addEventListener('input', updateTriggerLabel);
      inputTo.addEventListener('input', updateTriggerLabel);

      const resetBtn = document.querySelector('[data-home-search-reset]');
      if (resetBtn) {
        resetBtn.addEventListener('click', function () {
          window.setTimeout(updateTriggerLabel, 60);
        });
      }
      updateTriggerLabel();
    }

    initAgeSelect();

    function initAgeChips() {
      const form = document.querySelector('[data-home-map-filter-form]');
      if (!form) return;
      const ageInput = form.querySelector('input[name="age"]');
      const chips = form.querySelectorAll('[data-home-age-chip]');
      if (!ageInput || !chips.length) return;

      function syncChips() {
        const val = (ageInput.value || '').trim();
        chips.forEach(chip => {
          const chipVal = (chip.dataset.ageValue || '').trim();
          const isActive = chipVal !== '' && chipVal === val;
          chip.classList.toggle('is-active', isActive);
          chip.setAttribute('aria-pressed', isActive ? 'true' : 'false');
        });
      }

      chips.forEach(chip => {
        chip.addEventListener('click', function (e) {
          e.preventDefault();
          const chipVal = (chip.dataset.ageValue || '').trim();
          const currentVal = (ageInput.value || '').trim();
          ageInput.value = (currentVal === chipVal) ? '' : chipVal;
          syncChips();
          ageInput.dispatchEvent(new Event('change', { bubbles: true }));
        });
      });

      ageInput.addEventListener('change', syncChips);
      syncChips();
    }

    initAgeChips();

    // Scroll reveal logic
    function initScrollReveal() {
      const revealElements = document.querySelectorAll('.km-reveal, .km-reveal-up');
      if ('IntersectionObserver' in window) {
        const observer = new IntersectionObserver((entries, observer) => {
          entries.forEach(entry => {
            if (entry.isIntersecting) {
              entry.target.classList.add('is-visible');
              observer.unobserve(entry.target);
            }
          });
        }, {
          threshold: 0.1,
          rootMargin: '0px 0px -40px 0px'
        });
        revealElements.forEach(el => observer.observe(el));
      } else {
        revealElements.forEach(el => el.classList.add('is-visible'));
      }
    }

    if (document.readyState === 'loading') {
      document.addEventListener('DOMContentLoaded', initScrollReveal);
    } else {
      initScrollReveal();
    }

    // Interactive "How it works" split-showcase controller
    function initHowItWorksRoute() {
      const section = document.getElementById('how-it-works');
      if (!section) return;

      const steps = Array.from(section.querySelectorAll('[data-hiw-step]'));
      const scenes = Array.from(section.querySelectorAll('[data-hiw-scene]'));
      const chips = Array.from(section.querySelectorAll('[data-hiw-chip]'));
      if (!steps.length || !scenes.length) return;

      const reduceMotion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      let activeIndex = 0;
      let timerId = null;
      let pausedByUser = false;

      function setActive(index) {
        activeIndex = ((index % steps.length) + steps.length) % steps.length;
        section.setAttribute('data-active-step', String(activeIndex));
        steps.forEach((step, idx) => {
          const selected = idx === activeIndex;
          step.classList.toggle('is-active', selected);
          step.setAttribute('aria-selected', selected ? 'true' : 'false');
        });
        scenes.forEach((scene, idx) => {
          const selected = idx === activeIndex;
          scene.classList.toggle('is-active', selected);
          scene.setAttribute('aria-hidden', selected ? 'false' : 'true');
        });
      }

      function stopTour() {
        section.classList.remove('is-touring');
        if (timerId) {
          window.clearInterval(timerId);
          timerId = null;
        }
      }

      function startTour() {
        if (reduceMotion || pausedByUser || timerId) return;
        section.classList.add('is-touring');
        timerId = window.setInterval(() => {
          setActive(activeIndex + 1);
        }, 3600);
      }

      steps.forEach((step, idx) => {
        step.addEventListener('mouseenter', () => {
          pausedByUser = true;
          stopTour();
          setActive(idx);
        });
        step.addEventListener('click', () => {
          pausedByUser = true;
          stopTour();
          setActive(idx);
        });
        step.addEventListener('focusin', () => {
          pausedByUser = true;
          stopTour();
          setActive(idx);
        });
        step.addEventListener('keydown', (e) => {
          if (e.key === 'ArrowDown' || e.key === 'ArrowRight') {
            e.preventDefault();
            pausedByUser = true;
            stopTour();
            const next = (idx + 1) % steps.length;
            setActive(next);
            steps[next].focus();
          } else if (e.key === 'ArrowUp' || e.key === 'ArrowLeft') {
            e.preventDefault();
            pausedByUser = true;
            stopTour();
            const prev = (idx - 1 + steps.length) % steps.length;
            setActive(prev);
            steps[prev].focus();
          }
        });
      });

      chips.forEach((chip) => {
        chip.addEventListener('click', () => {
          pausedByUser = true;
          stopTour();
          const nextSelected = !chip.classList.contains('is-selected');
          chip.classList.toggle('is-selected', nextSelected);
          chip.setAttribute('aria-pressed', nextSelected ? 'true' : 'false');
        });
      });

      section.addEventListener('mouseleave', () => {
        pausedByUser = false;
        startTour();
      });

      if (!reduceMotion && 'IntersectionObserver' in window) {
        const observer = new IntersectionObserver((entries) => {
          entries.forEach((entry) => {
            if (entry.isIntersecting) {
              startTour();
            } else {
              stopTour();
            }
          });
        }, { threshold: 0.25 });
        observer.observe(section);
      }
    }

    if (document.readyState === 'loading') {
      document.addEventListener('DOMContentLoaded', initHowItWorksRoute);
    } else {
      initHowItWorksRoute();
    }

    // Compact FAQ progressive disclosure
    function initFaqCompactToggle() {
      const list = document.querySelector('#faq .home-faq-list[data-faq-compact="true"]');
      const btn = document.querySelector('#faq [data-faq-more-btn]');
      if (!list || !btn) return;
      const items = list.querySelectorAll('.home-faq-item');
      if (items.length <= 3) {
        btn.style.display = 'none';
        return;
      }
      btn.addEventListener('click', () => {
        const expanded = list.classList.toggle('is-expanded');
        btn.setAttribute('aria-expanded', expanded ? 'true' : 'false');
      });
    }

    if (document.readyState === 'loading') {
      document.addEventListener('DOMContentLoaded', initFaqCompactToggle);
    } else {
      initFaqCompactToggle();
    }
  })();
