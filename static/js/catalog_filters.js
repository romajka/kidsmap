    (function () {
      function initCatalogRange(root) {
        const min = Number(root.dataset.min || 0);
        const max = Number(root.dataset.max || 100);
        const unit = root.dataset.unit || "";
        const openPriceCaption = root.dataset.openPriceCaption
          || `${root.dataset.fromLabel || ""}{price}${root.dataset.fromSuffix || ""}`;
        const fromInput = root.querySelector("[data-range-from-input]");
        const toInput = root.querySelector("[data-range-to-input]");
        const fromRange = root.querySelector("[data-range-from-range]");
        const toRange = root.querySelector("[data-range-to-range]");
        const caption = root.querySelector("[data-range-caption]");
        if (!fromInput || !toInput || !fromRange || !toRange) return;

        function clamp(v) {
          const n = Number(v);
          if (!Number.isFinite(n)) return min;
          return Math.min(max, Math.max(min, n));
        }

        function updateCaption(a, b) {
          if (!caption) return;
          const openPriceRange = root.hasAttribute("data-price-range") && a > min && b >= max;
          caption.textContent = openPriceRange
            ? openPriceCaption.replace("{price}", `${a} ${unit}`)
            : (unit ? `${a}–${b} ${unit}` : `${a}–${b}`);
          if (root.hasAttribute("data-price-range")) {
            toRange.setAttribute("aria-valuetext", openPriceRange ? caption.textContent : `${b} ${unit}`);
          }
          const fromPct = max > min ? ((a - min) / (max - min)) * 100 : 0;
          const toPct = max > min ? ((b - min) / (max - min)) * 100 : 100;
          root.style.setProperty("--from-pct", fromPct + "%");
          root.style.setProperty("--to-pct", toPct + "%");
        }

        function syncFromInput() {
          let a = clamp(fromInput.value || fromRange.value);
          let b = clamp(toInput.value || toRange.value);
          if (a > b) b = a;
          fromInput.value = a;
          toInput.value = b;
          fromRange.value = a;
          toRange.value = b;
          updateCaption(a, b);
        }

        function syncFromRange() {
          let a = clamp(fromRange.value);
          let b = clamp(toRange.value);
          if (a > b) {
            if (document.activeElement === fromRange) b = a;
            else a = b;
          }
          fromInput.value = a;
          toInput.value = b;
          fromRange.value = a;
          toRange.value = b;
          updateCaption(a, b);
        }

        ["input", "change"].forEach((evt) => {
          fromInput.addEventListener(evt, syncFromInput);
          toInput.addEventListener(evt, syncFromInput);
          fromRange.addEventListener(evt, syncFromRange);
          toRange.addEventListener(evt, syncFromRange);
        });

        syncFromInput();
      }
      document.querySelectorAll("[data-range]").forEach(initCatalogRange);
      window.kidsMapInitCatalogRange = initCatalogRange;
    })();

    /* ─── Unified Custom Selects Interactivity ─── */
    (function () {
      const menuStyles = document.querySelector("template[data-catalog-filter-menu-styles]");
      const triggers = ".km-custom-select__trigger, .km-tree-trigger, [data-sort-trigger], [data-quick-filter-toggle]";

      function prepareMenuStyles() {
        return menuStyles && window.KidsMapLoadDeferredStyle?.(menuStyles);
      }

      function preloadMenuStyles(event) {
        if (!event.target.closest?.(triggers)) return;
        document.removeEventListener("focusin", preloadMenuStyles);
        prepareMenuStyles()?.then(ready => {
          if (ready) document.removeEventListener("click", preloadMenuStyles, true);
        });
      }

      if (menuStyles) {
        document.addEventListener("focusin", preloadMenuStyles);
        document.addEventListener("click", preloadMenuStyles, true);
      }

      function closeAllCustomSelects(except) {
        document.querySelectorAll('.km-custom-select.is-open').forEach(function (other) {
          if (other !== except) {
            other.classList.remove('is-open');
            const otherTrig = other.querySelector('.km-custom-select__trigger');
            if (otherTrig) otherTrig.setAttribute('aria-expanded', 'false');
          }
        });
      }

      function initCustomSelect(cs) {
        if (!cs || cs.dataset.customSelectInit === "true") return;
        cs.dataset.customSelectInit = "true";

        const trigger = cs.querySelector('.km-custom-select__trigger');
        const menu = cs.querySelector('.km-custom-select__menu');
        const valueSpan = cs.querySelector('.km-custom-select__value');
        const options = Array.from(cs.querySelectorAll('.km-custom-select__option'));
        const nativeSelect = cs.querySelector('select');
        if (!trigger || !menu || !options.length) return;

        function closeMenu() {
          cs.classList.remove('is-open');
          trigger.setAttribute('aria-expanded', 'false');
        }

        function openMenu() {
          closeAllCustomSelects(cs);
          cs.classList.add('is-open');
          trigger.setAttribute('aria-expanded', 'true');
        }

        trigger.addEventListener('click', function (e) {
          e.preventDefault();
          e.stopPropagation();
          if (cs.classList.contains('is-open')) {
            closeMenu();
          } else {
            openMenu();
          }
        });

        options.forEach(function (opt) {
          opt.tabIndex = -1;
          opt.addEventListener('click', function (e) {
            const val = opt.getAttribute('data-select-value') || opt.getAttribute('data-value') || '';
            const optText = opt.querySelector('.km-custom-select__opt-text');
            const label = optText ? optText.textContent.trim() : opt.textContent.trim();
            const optCount = opt.querySelector('.km-custom-select__opt-count');

            options.forEach(function (o) {
              const isSel = (o === opt);
              o.classList.toggle('is-selected', isSel);
              o.classList.toggle('is-active', isSel);
              o.setAttribute('aria-selected', isSel ? 'true' : 'false');
            });

            if (valueSpan) {
              const optIcon = opt.querySelector('.km-custom-select__opt-icon');
              if (optIcon && val) {
                valueSpan.innerHTML = '<span class="km-custom-select__opt-icon km-custom-select__trigger-icon" style="' + (optIcon.getAttribute('style') || '') + '">' + optIcon.innerHTML + '</span>' +
                  '<span class="km-custom-select__trigger-text">' + label + '</span>' +
                  (optCount ? '<span class="km-custom-select__opt-count">' + optCount.textContent.trim() + '</span>' : '');
              } else if (optCount && val) {
                valueSpan.textContent = label + ' (' + optCount.textContent.trim() + ')';
              } else {
                valueSpan.textContent = label;
              }
            }

            if (nativeSelect) {
              nativeSelect.value = val;
              if (!opt.hasAttribute('data-select-target')) {
                nativeSelect.dispatchEvent(new Event('change', { bubbles: true }));
              }
            }

            closeMenu();
            trigger.focus();
          });
        });

        function focusOption(option) {
          let attempts = 0;
          function focusWhenVisible() {
            if (!cs.classList.contains('is-open')) return;
            if (document.activeElement !== trigger && !menu.contains(document.activeElement)) return;
            option.focus();
            if (document.activeElement !== option && ++attempts < 30) {
              window.requestAnimationFrame(focusWhenVisible);
            }
          }
          focusWhenVisible();
        }

        // Keyboard navigation
        trigger.addEventListener('keydown', function (e) {
          if (e.key === 'ArrowDown' || e.key === 'Enter' || e.key === ' ') {
            e.preventDefault();
            openMenu();
            const firstOpt = menu.querySelector('.km-custom-select__option.is-selected') || options[0];
            if (firstOpt) {
              // WebKit can drop focus while the newly inserted stylesheet blocks rendering.
              const ready = prepareMenuStyles();
              if (ready) ready.then(() => focusOption(firstOpt));
              else focusOption(firstOpt);
            }
          } else if (e.key === 'Escape' && cs.classList.contains('is-open')) {
            e.preventDefault();
            e.stopPropagation();
            closeMenu();
          }
        });

        menu.addEventListener('keydown', function (e) {
          const cur = document.activeElement;
          const curIndex = options.indexOf(cur);
          if (e.key === 'ArrowDown') {
            e.preventDefault();
            const nextIndex = curIndex < options.length - 1 ? curIndex + 1 : 0;
            options[nextIndex].focus();
          } else if (e.key === 'ArrowUp') {
            e.preventDefault();
            const prevIndex = curIndex > 0 ? curIndex - 1 : options.length - 1;
            options[prevIndex].focus();
          } else if (e.key === 'Enter' || e.key === ' ') {
            e.preventDefault();
            if (cur && cur.classList.contains('km-custom-select__option')) {
              cur.click();
            }
          } else if (e.key === 'Escape') {
            e.preventDefault();
            e.stopPropagation();
            closeMenu();
            trigger.focus();
          }
        });

        // Sync when native select changes
        if (nativeSelect) {
          nativeSelect.addEventListener('change', function () {
            const curVal = nativeSelect.value || '';
            let matched = null;
            options.forEach(function (opt) {
              const v = opt.getAttribute('data-select-value') || opt.getAttribute('data-value') || '';
              const isMatch = (v === curVal);
              opt.classList.toggle('is-selected', isMatch);
              opt.classList.toggle('is-active', isMatch);
              opt.setAttribute('aria-selected', isMatch ? 'true' : 'false');
              if (isMatch) matched = opt;
            });
            if (matched && valueSpan) {
              const optText = matched.querySelector('.km-custom-select__opt-text');
              const label = optText ? optText.textContent.trim() : matched.textContent.trim();
              const optCount = matched.querySelector('.km-custom-select__opt-count');
              if (optCount && curVal) {
                valueSpan.textContent = label + ' (' + optCount.textContent.trim() + ')';
              } else {
                valueSpan.textContent = label;
              }
            }
          });
        }
      }

      function initCustomSelects(root) {
        (root || document).querySelectorAll('.km-custom-select').forEach(initCustomSelect);
      }

      window.kidsMapInitCustomSelects = initCustomSelects;
      initCustomSelects(document);

      // Delegated fallback for dynamic nodes
      document.addEventListener('click', function (e) {
        const trigger = e.target.closest('.km-custom-select__trigger');
        if (trigger) {
          const cs = trigger.closest('.km-custom-select');
          if (cs && cs.dataset.customSelectInit !== "true") {
            initCustomSelect(cs);
            trigger.click();
            return;
          }
        }
        if (!e.target.closest('.km-custom-select')) {
          closeAllCustomSelects();
        }
      });
    })();


    (function () {
      const quickMenuButtons = Array.from(document.querySelectorAll("[data-quick-filter-toggle]"));
      const quickMenus = Array.from(document.querySelectorAll("[data-quick-menu]"));
      if (!quickMenuButtons.length || !quickMenus.length) return;
      let activeQuickMenuButton = null;

      function setQuickMenuState(activeName) {
        quickMenus.forEach(function (menu) {
          menu.hidden = menu.dataset.quickMenu !== activeName;
        });
        quickMenuButtons.forEach(function (button) {
          const isActive = button.dataset.quickMenuTarget === activeName;
          button.setAttribute("aria-expanded", isActive ? "true" : "false");
        });
      }

      function closeQuickMenus(restoreFocus) {
        setQuickMenuState("");
        if (restoreFocus && activeQuickMenuButton) {
          activeQuickMenuButton.focus();
        }
        activeQuickMenuButton = null;
      }

      function submitMobileFilters() {
        const filtersForm = document.getElementById("filters-form");
        if (!filtersForm) return;
        filtersForm.requestSubmit ? filtersForm.requestSubmit() : filtersForm.submit();
      }

      window.kidsMapCloseQuickMenus = closeQuickMenus;
      window.kidsMapSubmitMobileFilters = submitMobileFilters;

      document.addEventListener("click", function (event) {
        const toggleButton = event.target.closest("[data-quick-filter-toggle]");
        if (toggleButton) {
          event.preventDefault();
          const targetName = toggleButton.dataset.quickMenuTarget || "";
          const isOpen = toggleButton.getAttribute("aria-expanded") === "true";
          activeQuickMenuButton = isOpen ? null : toggleButton;
          setQuickMenuState(isOpen ? "" : targetName);
          return;
        }

        if (event.target.closest("[data-quick-menu-close]")) {
          event.preventDefault();
          closeQuickMenus(true);
          return;
        }

        if (event.target.closest("[data-quick-menu]")) {
          return;
        }

        closeQuickMenus();
      });

      document.addEventListener("keydown", function (event) {
        if (event.key === "Escape") {
          closeQuickMenus(true);
        }
      });
    })();

    (function () {
      const openButtons = Array.from(document.querySelectorAll("[data-filters-open]"));
      const closeBtn = document.querySelector("[data-filters-close]");
      const backdrop = document.querySelector("[data-filters-backdrop]");
      const drawer = document.querySelector("[data-filters-drawer]");

      if (!openButtons.length || !closeBtn || !backdrop || !drawer) return;

      const mobileMedia = window.matchMedia("(max-width: 820px)");
      const drawerStyles = document.querySelector("template[data-catalog-filter-sheet-styles]");
      let pendingOpen = null;
      let pendingFilterFocus = "";
      let activeOpenButton = null;
      let drawerOpen = false;
      let lastDrawerFocus = null;
      const backgroundState = new Map();

      function isolateBackground(isolate) {
        if (!isolate) {
          backgroundState.forEach(function (value, element) {
            if (value === null) element.removeAttribute("inert");
            else element.setAttribute("inert", value);
          });
          backgroundState.clear();
          return;
        }
        // Keep the form's ancestor chain and its clickable backdrop active.
        for (let branch = drawer; branch.parentElement; branch = branch.parentElement) {
          Array.from(branch.parentElement.children).forEach(function (element) {
            if (element === branch || element === backdrop || backgroundState.has(element)) return;
            backgroundState.set(element, element.getAttribute("inert"));
            element.inert = true;
          });
          if (branch.parentElement === document.body) break;
        }
      }

      function focusDrawer() {
        let attempts = 0;
        function focusWhenVisible() {
          if (!drawerOpen || drawer.contains(document.activeElement)) return;
          closeBtn.focus({ preventScroll: true });
          if (document.activeElement !== closeBtn && ++attempts < 60) {
            window.requestAnimationFrame(focusWhenVisible);
          }
        }
        window.requestAnimationFrame(focusWhenVisible);
      }

      function setDrawerOpen(isOpen, restoreFocus) {
        drawerOpen = isOpen && mobileMedia.matches;
        isOpen = drawerOpen;
        drawer.inert = mobileMedia.matches && !isOpen;
        isolateBackground(isOpen);
        if (isOpen) {
          drawer.setAttribute("role", "dialog");
          drawer.setAttribute("aria-modal", "true");
          drawer.setAttribute("aria-labelledby", "mobile-filters-title");
        } else {
          drawer.removeAttribute("role");
          drawer.removeAttribute("aria-modal");
          drawer.removeAttribute("aria-labelledby");
        }
        document.body.classList.toggle("filters-drawer-open", isOpen);
        openButtons.forEach(function (button) {
          button.setAttribute("aria-expanded", isOpen ? "true" : "false");
        });
        drawer.setAttribute("aria-hidden", isOpen || !mobileMedia.matches ? "false" : "true");
        backdrop.hidden = !isOpen;
        if (isOpen) {
          focusDrawer();
        } else if (restoreFocus && activeOpenButton) {
          activeOpenButton.focus();
          activeOpenButton = null;
        }
        if (isOpen && pendingFilterFocus) {
          window.setTimeout(function () {
            const target = drawer.querySelector(`[data-mobile-filter-section="${pendingFilterFocus}"]`) ||
              drawer.querySelector(`.filter-${pendingFilterFocus}`) ||
              drawer.querySelector(`.filter-${pendingFilterFocus}-range`) ||
              drawer.querySelector(`[name="${pendingFilterFocus}"]`);
            if (target && typeof target.scrollIntoView === "function") {
              target.scrollIntoView({ block: "start", behavior: "smooth" });
            }
            pendingFilterFocus = "";
          }, 80);
        }
      }

      window.kidsMapCloseFiltersDrawer = function (restoreFocus) {
        if (drawerOpen) setDrawerOpen(false, !!restoreFocus);
      };

      function prepareDrawerStyles() {
        if (mobileMedia.matches) return window.KidsMapLoadDeferredStyle?.(drawerStyles);
      }

      function cancelPendingOpen() {
        pendingOpen?.trigger.removeAttribute("aria-busy");
        pendingOpen = null;
      }

      document.addEventListener("pointerdown", function (event) {
        if (event.target.closest("[data-filters-open]")) prepareDrawerStyles();
        else cancelPendingOpen();
      });

      document.addEventListener("click", async function (event) {
        const openTrigger = event.target.closest("[data-filters-open]");
        if (openTrigger && mobileMedia.matches) {
          event.preventDefault();
          const canceled = pendingOpen?.trigger === openTrigger;
          cancelPendingOpen();
          if (canceled) return;

          const styles = prepareDrawerStyles();
          if (styles) {
            const request = { trigger: openTrigger };
            pendingOpen = request;
            openTrigger.setAttribute("aria-busy", "true");
            // The base stylesheet keeps the form usable if these enhancements fail.
            await styles;
            if (pendingOpen !== request) return;
            cancelPendingOpen();
            if (!openTrigger.isConnected) return;
          }

          window.kidsMapCloseQuickMenus?.();
          pendingFilterFocus = openTrigger.dataset.filterFocus || "";
          activeOpenButton = openTrigger;
          setDrawerOpen(true);
          return;
        }

        if (event.target.closest("[data-filters-close]") || event.target.closest("[data-filters-backdrop]")) {
          event.preventDefault();
          setDrawerOpen(false, true);
        }
      });

      document.addEventListener("focusin", function (event) {
        if (event.target.closest("[data-filters-open]")) prepareDrawerStyles();
        else cancelPendingOpen();
        lastDrawerFocus = drawer.contains(event.target) ? event.target : null;
        if (drawerOpen && !drawer.contains(event.target)) focusDrawer();
      });

      function drawerControls() {
        return Array.from(drawer.querySelectorAll(
          'button, [href], input, select, textarea, [tabindex]'
        )).filter(function (element) {
          return element.tabIndex >= 0 && !element.matches(":disabled") &&
            !element.closest("[inert]") && element.getClientRects().length > 0 &&
            window.getComputedStyle(element).visibility !== "hidden";
        });
      }

      document.addEventListener("keydown", function (event) {
        if (event.key === "Escape" && (pendingOpen || drawerOpen)) {
          event.preventDefault();
          cancelPendingOpen();
          setDrawerOpen(false, true);
          return;
        }
        if (!drawerOpen || event.key !== "Tab") return;
        const controls = drawerControls();
        const first = controls[0] || closeBtn;
        const last = controls[controls.length - 1] || closeBtn;
        if (!drawer.contains(document.activeElement) ||
            (event.shiftKey && document.activeElement === first) ||
            (!event.shiftKey && document.activeElement === last)) {
          event.preventDefault();
          (event.shiftKey ? last : first).focus();
        }
      });

      function handleViewportChange() {
        cancelPendingOpen();
        // A media change can hide the focused control before this callback;
        // Chromium then focuses BODY without another focusin event.
        const focusWasInside = drawer.contains(document.activeElement) ||
          (document.activeElement === document.body && lastDrawerFocus !== null);
        setDrawerOpen(false);
        if (focusWasInside) {
          const target = mobileMedia.matches ? openButtons.find(function (button) {
            return button.getClientRects().length > 0;
          }) : drawerControls()[0];
          if (target) target.focus({ preventScroll: true });
        }
        activeOpenButton = null;
      }

      if (typeof mobileMedia.addEventListener === "function") {
        mobileMedia.addEventListener("change", handleViewportChange);
      } else if (typeof mobileMedia.addListener === "function") {
        mobileMedia.addListener(handleViewportChange);
      }

      if (mobileMedia.matches) {
        setDrawerOpen(false);
      } else {
        drawer.setAttribute("aria-hidden", "false");
      }

      const earlyTrigger = window.kidsMapTakeEarlyFilterClick?.();
      if (earlyTrigger && mobileMedia.matches && earlyTrigger.isConnected) {
        if (!window.KidsMapLoadDeferredStyle && document.readyState !== "complete") {
          // The public shell installs the deferred style loader before DOMContentLoaded.
          const request = {trigger: earlyTrigger};
          pendingOpen = request;
          earlyTrigger.setAttribute("aria-busy", "true");
          document.addEventListener("DOMContentLoaded", function () {
            if (pendingOpen !== request) return;
            cancelPendingOpen();
            earlyTrigger.click();
          }, {once: true});
        } else {
          earlyTrigger.click();
        }
      }
    })();

    (function () {
      document.querySelectorAll(".event-type-filter").forEach(function (group) {
        const sync = function () {
          group.querySelectorAll(".event-type-option").forEach(function (option) {
            const input = option.querySelector('input[type="radio"]');
            option.classList.toggle("is-active", !!(input && input.checked));
          });
        };
        group.addEventListener("change", sync);
        sync();
      });
    })();

    (function () {
      function getSelect(name) {
        return document.querySelector(`select[name="${name}"]`);
      }

      function getFilterField(name) {
        return getSelect(name) || document.querySelector(`input[name="${name}"]`);
      }

      function syncTargetButtons(targetName, targetValue) {
        document.querySelectorAll(`[data-select-target="${targetName}"]`).forEach(function (item) {
          const isActive = (item.dataset.selectValue || "") === targetValue;
          item.classList.toggle("is-active", isActive);
          if (item.classList.contains("km-custom-select__option")) {
            item.classList.toggle("is-selected", isActive);
            item.setAttribute("aria-selected", isActive ? "true" : "false");
            if (isActive) {
              const cs = item.closest(".km-custom-select");
              const valueSpan = cs ? cs.querySelector(".km-custom-select__value") : null;
              if (valueSpan) {
                const optText = item.querySelector(".km-custom-select__opt-text");
                const label = optText ? optText.textContent.trim() : item.textContent.trim();
                const optCount = item.querySelector(".km-custom-select__opt-count");
                const optIcon = item.querySelector(".km-custom-select__opt-icon");
                if (optIcon && targetValue) {
                  valueSpan.innerHTML = '<span class="km-custom-select__opt-icon km-custom-select__trigger-icon" style="' + (optIcon.getAttribute('style') || '') + '">' + optIcon.innerHTML + '</span>' +
                    '<span class="km-custom-select__trigger-text">' + label + '</span>' +
                    (optCount ? '<span class="km-custom-select__opt-count">' + optCount.textContent.trim() + '</span>' : '');
                } else if (optCount && targetValue) {
                  valueSpan.textContent = label + ' (' + optCount.textContent.trim() + ')';
                } else {
                  valueSpan.textContent = label;
                }
              }
            }
          }
        });
      }

      // Список подкатегорий строится от выбранной категории, поэтому при её
      // смене старое значение обнуляем: иначе фильтр ушёл бы в запрос вместе
      // с новой категорией и выдача оказалась бы пустой.
      function resetSubcategoryField() {
        const subField = getFilterField("subcategory");
        if (!subField || !subField.value) return;
        subField.value = "";
        syncTargetButtons("subcategory", "");
      }

      const categorySelectField = getSelect("category");
      if (categorySelectField) {
        categorySelectField.addEventListener("change", resetSubcategoryField);
      }

      // Блок подкатегорий пересобирается при AJAX-фильтрации, поэтому привязку
      // вынесли в функцию: новые кнопки нужно подключать заново, а старые —
      // не по второму разу (отсюда флаг selectBound).
      function bindSelectTargetButtons(root) {
        (root || document).querySelectorAll("[data-select-target]").forEach(function (button) {
        if (button.dataset.selectBound === "true") return;
        button.dataset.selectBound = "true";
        button.addEventListener("click", function () {
          const targetName = button.dataset.selectTarget;
          const targetValue = button.dataset.selectValue || "";
          const targetField = getFilterField(targetName);
          if (!targetField) return;

          targetField.value = targetValue;
          if (targetName === "category") {
            resetSubcategoryField();
          }
          targetField.dispatchEvent(new Event("change", { bubbles: true }));
          syncTargetButtons(targetName, targetValue);
          if (button.closest("[data-quick-menu]")) {
            if (window.kidsMapCloseQuickMenus) {
              window.kidsMapCloseQuickMenus();
            }
          }
        });
        });
      }

      bindSelectTargetButtons(document);
      window.kidsMapBindSelectTargets = bindSelectTargetButtons;

    })();

    (function() {
      const filtersForm = document.getElementById("filters-form");
      const mobileMedia = window.matchMedia("(max-width: 820px)");
      let activeRequest = null;
      let requestSequence = 0;
      let resultsLoadingTimer = null;

      const phoneCards = window.matchMedia("(max-width: 820px)");
      const cardMotion = window.matchMedia("(max-width: 820px) and (prefers-reduced-motion: no-preference)");
      const revealObserver = "IntersectionObserver" in window && new IntersectionObserver((entries, observer) => {
        for (const entry of entries) {
          if (entry.intersectionRatio >= 0.15) {
            entry.target.classList.add("is-revealed");
            observer.unobserve(entry.target);
          }
        }
      }, { threshold: 0.15 });

      function observePlaceCards(root) {
        if (!revealObserver) return;
        revealObserver.disconnect();
        if (cardMotion.matches) {
          root.querySelectorAll(".grid > .place-card:not(.is-revealed)").forEach(card => revealObserver.observe(card));
        }
      }
      observePlaceCards(document);
      cardMotion.addEventListener("change", () => observePlaceCards(document));

      // On touch, :active can arrive on release. Give feedback as soon as the finger lands.
      function updateDetailsPress(event) {
        if (!event.isPrimary || event.pointerType !== "touch") return;
        const link = event.target.closest(".place-card .card-go-btn");
        if (link) link.classList.toggle("is-touch-pressed", event.type === "pointerdown");
      }
      for (const type of ["pointerdown", "pointerup", "pointercancel", "lostpointercapture"]) {
        document.addEventListener(type, updateDetailsPress, { passive: true });
      }

      function syncOfferDetails(root) {
        root.querySelectorAll(".card-offer-details").forEach(function (details) {
          details.open = !phoneCards.matches;
          details.querySelector("summary").hidden = !phoneCards.matches;
        });
      }
      syncOfferDetails(document);
      phoneCards.addEventListener("change", () => syncOfferDetails(document));

      document.addEventListener("focusin", function (event) {
        if (event.target.matches(".active-filter-chip:focus-visible")) {
          event.target.scrollIntoView({ block: "nearest", inline: "nearest", behavior: "instant" });
        }
      });

      function buildFormUrl(form) {
        const formData = new FormData(form);
        const params = new URLSearchParams();
        const neutralAgeRange = formData.get("age_from") === "0" && formData.get("age_to") === "18";
        const priceRange = form.querySelector(".filter-price-range");
        const priceMax = priceRange ? Number(priceRange.dataset.max) : NaN;
        const priceTo = String(formData.get("price_to") || "").trim();
        const openPriceRange = !priceTo || (Number.isFinite(priceMax) && Number(priceTo) >= priceMax);
        const neutralPriceRange = (!formData.get("price_from") || Number(formData.get("price_from")) === 0) && openPriceRange;

        formData.forEach(function (value, key) {
          const cleanValue = String(value || "").trim();
          if (!cleanValue || key === "page" || (key === "sort" && cleanValue === "new")) return;
          if (neutralAgeRange && (key === "age_from" || key === "age_to")) return;
          if (neutralPriceRange && (key === "price_from" || key === "price_to")) return;
          if (openPriceRange && key === "price_to") return;
          params.append(key, cleanValue);
        });

        const action = form.getAttribute("action") || window.location.pathname;
        const url = new URL(action, window.location.origin);
        url.search = params.toString();
        return url;
      }

      function buildFiltersUrl() {
        return buildFormUrl(filtersForm);
      }

      window.kidsMapBuildCatalogFiltersUrl = buildFormUrl;

      function startResultsLoading() {
        window.clearTimeout(resultsLoadingTimer);
        const status = document.querySelector("[data-catalog-loading]");
        if (!status || status.textContent) return;
        resultsLoadingTimer = window.setTimeout(function () {
          status.textContent = status.dataset.catalogLoading;
          document.querySelector(".catalog-main-column .grid")?.setAttribute("aria-busy", "true");
        }, 200);
      }

      function stopResultsLoading() {
        window.clearTimeout(resultsLoadingTimer);
        const status = document.querySelector("[data-catalog-loading]");
        if (status) status.textContent = "";
        document.querySelector(".catalog-main-column .grid")?.removeAttribute("aria-busy");
      }

      window.addEventListener("pagehide", stopResultsLoading);

      function syncSubcategoryFilter(nextDocument) {
        const current = document.querySelector("[data-subcategory-filter]");
        const next = nextDocument.querySelector("[data-subcategory-filter]");

        if (current && next) {
          current.replaceWith(next);
        } else if (current) {
          current.remove();          // категорию сняли — подкатегориям неоткуда взяться
          return;
        } else if (next) {
          const categoryBlock = document.querySelector(".filter-item.filter-category");
          if (!categoryBlock) return;
          categoryBlock.insertAdjacentElement("afterend", next);
        } else {
          return;
        }

        const block = document.querySelector("[data-subcategory-filter]");
        if (block) {
          if (window.kidsMapInitCustomSelects) {
            window.kidsMapInitCustomSelects(block);
          }
          if (window.kidsMapBindSelectTargets) {
            window.kidsMapBindSelectTargets(block);
          }
        }
      }

      function syncSidebarFromDocument(nextDocument) {
        if (!filtersForm) return;
        const nextForm = nextDocument.getElementById("filters-form");
        if (!nextForm) return;

        const nextQ = nextForm.querySelector('#filters-form-q')?.value || "";
        const curQ = filtersForm.querySelector('#filters-form-q');
        if (curQ) curQ.value = nextQ;

        const nextCat = nextForm.querySelector('select[name="category"]')?.value || "";
        const curCatSelect = filtersForm.querySelector('select[name="category"]');
        if (curCatSelect && curCatSelect.value !== nextCat) {
          curCatSelect.value = nextCat;
        }
        document.querySelectorAll('[data-select-target="category"]').forEach(function (item) {
          const isActive = (item.dataset.selectValue || "") === nextCat;
          item.classList.toggle("is-active", isActive);
          if (item.getAttribute("role") === "radio") {
            item.setAttribute("aria-checked", isActive ? "true" : "false");
          }
          if (item.classList.contains("km-custom-select__option")) {
            item.classList.toggle("is-selected", isActive);
            item.setAttribute("aria-selected", isActive ? "true" : "false");
          }
        });
        const catCustomVal = filtersForm.querySelector("#custom-select-cat-val");
        const nextCatCustomVal = nextForm.querySelector("#custom-select-cat-val");
        if (catCustomVal && nextCatCustomVal) {
          catCustomVal.innerHTML = nextCatCustomVal.innerHTML;
        }

        const nextEventRadio = nextForm.querySelector('input[name="event_type"]:checked');
        const nextEventType = nextEventRadio ? nextEventRadio.value : "";
        filtersForm.querySelectorAll('input[name="event_type"]').forEach(function (radio) {
          const checked = radio.value === nextEventType;
          radio.checked = checked;
          radio.closest(".event-type-option")?.classList.toggle("is-active", checked);
        });

        const nextDistrict = nextForm.querySelector('select[name="district"]')?.value || "";
        const curDistrict = filtersForm.querySelector('select[name="district"]');
        if (curDistrict) {
          curDistrict.value = nextDistrict;
          curDistrict.dispatchEvent(new Event("km-sync-ui"));
        }
        document.querySelectorAll('[data-select-target="district"]').forEach(function (item) {
          item.classList.toggle("is-active", (item.dataset.selectValue || "") === nextDistrict);
        });

        const nextAgeRoot = nextForm.querySelector(".filter-age-range");
        const curAgeRoot = filtersForm.querySelector(".filter-age-range");
        if (nextAgeRoot && curAgeRoot) {
          const fromVal = nextAgeRoot.querySelector("[data-range-from-input]")?.value ?? "0";
          const toVal = nextAgeRoot.querySelector("[data-range-to-input]")?.value ?? "18";
          const curFromRange = curAgeRoot.querySelector("[data-range-from-range]");
          const curToRange = curAgeRoot.querySelector("[data-range-to-range]");
          if (curFromRange && curToRange && (curFromRange.value !== fromVal || curToRange.value !== toVal)) {
            curFromRange.value = fromVal;
            curToRange.value = toVal;
            curToRange.dispatchEvent(new Event("input", { bubbles: true }));
          }
        }

        const nextRating = nextForm.querySelector('input[name="min_rating"]')?.value || "";
        const curRating = filtersForm.querySelector('input[name="min_rating"]');
        if (curRating) curRating.value = nextRating;
        document.querySelectorAll('[data-select-target="min_rating"]').forEach(function (item) {
          item.classList.toggle("is-active", (item.dataset.selectValue || "") === nextRating);
        });
      }

      function syncHeroHiddenInputs(nextDocument) {
        const curHeroForm = document.getElementById("catalog-hero-search-form");
        const nextHeroForm = nextDocument.getElementById("catalog-hero-search-form");
        if (!curHeroForm || !nextHeroForm) return;
        curHeroForm.querySelectorAll('input[type="hidden"]').forEach(function (el) { el.remove(); });
        const submitBtn = curHeroForm.querySelector('button[type="submit"]');
        nextHeroForm.querySelectorAll('input[type="hidden"]').forEach(function (hidden) {
          const clone = hidden.cloneNode(true);
          if (submitBtn) curHeroForm.insertBefore(clone, submitBtn);
          else curHeroForm.appendChild(clone);
        });
      }

      function syncMobileControlsFromDocument(nextDocument) {
        const curMobile = document.querySelector(".mobile-catalog-controls");
        const nextMobile = nextDocument.querySelector(".mobile-catalog-controls");
        if (!curMobile || !nextMobile) return;

        // Sync hidden filter inputs in mobile search form
        const curMobileForm = curMobile.querySelector(".mobile-catalog-search");
        const nextMobileForm = nextMobile.querySelector(".mobile-catalog-search");
        if (curMobileForm && nextMobileForm) {
          curMobileForm.querySelectorAll('input[type="hidden"]').forEach(function (el) { el.remove(); });
          const firstChild = curMobileForm.firstElementChild;
          nextMobileForm.querySelectorAll('input[type="hidden"]').forEach(function (hidden) {
            curMobileForm.insertBefore(hidden.cloneNode(true), firstChild);
          });
          const curMobileQ = curMobileForm.querySelector('[name="q"]');
          const nextMobileQ = nextMobileForm.querySelector('[name="q"]');
          if (curMobileQ && nextMobileQ) {
            curMobileQ.value = nextMobileQ.value;
            syncSearchClearButton(curMobileQ);
          }
          // Sync filter count badge on mobile Filters button
          const curFilterBtn = curMobileForm.querySelector("[data-filters-open]");
          const nextFilterBtn = nextMobileForm.querySelector("[data-filters-open]");
          if (curFilterBtn && nextFilterBtn) {
            const curBadge = curFilterBtn.querySelector(".mobile-search-filter__count");
            const nextBadge = nextFilterBtn.querySelector(".mobile-search-filter__count");
            if (curBadge && nextBadge) curBadge.replaceWith(nextBadge.cloneNode(true));
            else if (curBadge) curBadge.remove();
            else if (nextBadge) curFilterBtn.appendChild(nextBadge.cloneNode(true));
          }
        }

        // Sync quick-filter active states
        curMobile.querySelectorAll(".mobile-quick-filter").forEach(function (btn, idx) {
          const nextBtn = nextMobile.querySelectorAll(".mobile-quick-filter")[idx];
          if (!nextBtn) return;
          btn.hidden = nextBtn.hidden;
          btn.classList.toggle("is-active", nextBtn.classList.contains("is-active"));
        });

        // Sync mobile active chips
        const curChips = curMobile.querySelector(".mobile-active-chips");
        const nextChips = nextMobile.querySelector(".mobile-active-chips");
        if (curChips && nextChips) curChips.replaceWith(nextChips.cloneNode(true));
        else if (curChips) curChips.remove();
        else if (nextChips) curMobile.appendChild(nextChips.cloneNode(true));
      }

      function updateApplyButtonCount() {
        if (!filtersForm) return;
        const labelEl = filtersForm.querySelector(".km-btn-apply .filter-submit-label");
        if (!labelEl) return;
        if (!labelEl.dataset.baseLabel) {
          labelEl.dataset.baseLabel = labelEl.textContent.trim();
        }
        const countText = document.querySelector(".results-count-text")?.textContent || "";
        const count = countText.match(/\d+(?:[\u00a0\u202f]\d{3})*/)?.[0];
        labelEl.textContent = count ? `${labelEl.dataset.baseLabel} (${count})` : labelEl.dataset.baseLabel;
      }

      function replaceCatalogFragment(nextDocument, scrollTop, url, options) {
        const opts = options || {};
        const currentTopStack = document.querySelector(".catalog-top-stack");
        const nextTopStack = nextDocument.querySelector(".catalog-top-stack");
        const currentMainColumn = document.querySelector(".catalog-main-column");
        const nextMainColumn = nextDocument.querySelector(".catalog-main-column");
        const wasMapOpen = !!document.querySelector("[data-catalog-map-panel]:not([hidden])");

        if (!currentTopStack || !nextTopStack || !currentMainColumn || !nextMainColumn) {
          window.location.href = url.href;
          return;
        }

        // Keep the Google canvas and its camera/markers alive across AJAX.
        const currentMapPanel = currentMainColumn.querySelector('[data-catalog-map-panel]');
        const nextMapPanel = nextMainColumn.querySelector('[data-catalog-map-panel]');
        if (currentMapPanel && nextMapPanel) {
          currentMapPanel.querySelector('[data-catalog-map-fullscreen][open]')?.close();
          ['.catalog-map-meta', '[data-map-pagination]'].forEach(selector => {
            const current = currentMapPanel.querySelector(selector);
            const next = nextMapPanel.querySelector(selector);
            if (current && next) current.replaceWith(next);
          });
          nextMapPanel.replaceWith(currentMapPanel);
        }
        // The banner's copy is locale-specific but does not depend on the filters.
        const currentBanner = currentMainColumn.querySelector('.catalog-expansion-banner');
        const nextBanner = nextMainColumn.querySelector('.catalog-expansion-banner');
        if (currentBanner && nextBanner) nextBanner.replaceWith(currentBanner);
        currentTopStack.replaceWith(nextTopStack);
        currentMainColumn.replaceWith(nextMainColumn);
        if (window.kidsMapRefreshTemporaryEventTimers) {
          window.kidsMapRefreshTemporaryEventTimers();
        } else if (nextMainColumn.querySelector("[data-temporary-event-timer]")) {
          window.KidsMapLoadDeferredScript?.(document.getElementById("catalog-event-timer"));
        }
        observePlaceCards(nextMainColumn);
        syncOfferDetails(nextMainColumn);
        window.kidsMapBindSelectTargets(nextTopStack);
        if (window.kidsMapInitCategoryStrip) window.kidsMapInitCategoryStrip();

        const priceQuickFilter = document.querySelector('.mobile-quick-filter[data-filter-focus="price"]');
        const nextPriceQuickFilter = nextDocument.querySelector('.mobile-quick-filter[data-filter-focus="price"]');
        if (priceQuickFilter && nextPriceQuickFilter) {
          priceQuickFilter.hidden = nextPriceQuickFilter.hidden;
          priceQuickFilter.classList.toggle("is-active", nextPriceQuickFilter.classList.contains("is-active"));
        }

        // Сайдбар при AJAX-фильтрации не переписывается, а список подкатегорий
        // зависит от выбранной категории — иначе после её смены в блоке
        // остались бы подкатегории прошлой категории.
        syncSubcategoryFilter(nextDocument);
        const priceSlot = filtersForm.querySelector("[data-price-filter-slot]");
        const nextSlot = nextDocument.querySelector("[data-price-filter-slot]");
        if (priceSlot && nextSlot) {
          const current = priceSlot.querySelector("[data-price-range]");
          const next = nextSlot.querySelector("[data-price-range]");
          if (current && next && current.dataset.max === next.dataset.max && current.dataset.step === next.dataset.step) {
            const upper = current.querySelector("[data-range-to-range]");
            current.querySelector("[data-range-from-range]").value = next.querySelector("[name=price_from]").value;
            upper.value = next.querySelector("[name=price_to]").value;
            upper.dispatchEvent(new Event("input", {bubbles: true}));
          } else if (current || next) {
            priceSlot.replaceWith(nextSlot);
            if (next) window.kidsMapInitCatalogRange(next);
          }
        }

        const currentHeroSearch = document.getElementById("catalog-hero-search-input");
        const nextHeroSearch = nextDocument.getElementById("catalog-hero-search-input");
        const currentTopSearch = document.querySelector('.top-search-field[name="q"]');
        const nextTopSearch = nextDocument.querySelector('.top-search-field[name="q"]');
        if (currentHeroSearch && nextHeroSearch) {
          currentHeroSearch.value = nextHeroSearch.value;
          syncSearchClearButton(currentHeroSearch);
        }
        if (currentTopSearch && nextTopSearch) {
          currentTopSearch.value = nextTopSearch.value;
        }
        const currentHeroHeading = document.querySelector(".hero-text h1");
        const nextHeroHeading = nextDocument.querySelector(".hero-text h1");
        const currentHeroIntro = document.querySelector(".hero-text > p");
        const nextHeroIntro = nextDocument.querySelector(".hero-text > p");
        if (currentHeroHeading && nextHeroHeading) {
          currentHeroHeading.textContent = nextHeroHeading.textContent;
        }
        if (currentHeroIntro && nextHeroIntro) {
          currentHeroIntro.textContent = nextHeroIntro.textContent;
        }
        if (nextDocument.title) {
          document.title = nextDocument.title;
        }

        if (wasMapOpen) {
          const panel = document.querySelector("[data-catalog-map-panel]");
          if (panel) panel.hidden = false;
        }

        if (opts.syncSidebar) {
          syncSidebarFromDocument(nextDocument);
        }
        syncHeroHiddenInputs(nextDocument);
        syncMobileControlsFromDocument(nextDocument);
        updateApplyButtonCount();

        bindDynamicCatalogControls();
        if (!opts.skipHistory) {
          window.history.pushState({ catalogUrl: url.href }, "", url.href);
        }
        if (window.kidsMapRefreshCatalogResultsMap) {
          window.kidsMapRefreshCatalogResultsMap();
        }
        requestAnimationFrame(function () {
          window.scrollTo(0, scrollTop);
        });
      }

      function submitFiltersAjax(urlOverride, options) {
        // New Places uses full navigation because its timeline has no AJAX results column.
        if (!filtersForm || !document.querySelector(".catalog-main-column")) return false;
        const url = urlOverride || buildFiltersUrl();
        const scrollTop = window.scrollY;

        if (activeRequest) {
          activeRequest.abort();
        }
        const requestId = ++requestSequence;
        const controller = new AbortController();
        activeRequest = controller;
        if (window.kidsMapCancelCatalogMapTransition) window.kidsMapCancelCatalogMapTransition();
        startResultsLoading();

        fetch(url.href, {
          headers: { "X-Requested-With": "XMLHttpRequest" },
          signal: controller.signal,
        })
          .then(function (response) {
            if (!response.ok) throw new Error("Filter request failed");
            return response.text();
          })
          .then(async function (html) {
            if (requestId !== requestSequence || controller.signal.aborted) return;
            const nextDocument = new DOMParser().parseFromString(html, "text/html");
            const results = ".catalog-main-column .grid > .card:not(.card-placeholder)";
            if (nextDocument.querySelector(results)) {
              const hasPlaces = nextDocument.querySelector(results + ".place-card") !== null;
              const hasEvents = nextDocument.querySelector(results + ".event-card") !== null;
              const anchors = [...document.querySelectorAll("template[data-catalog-card-styles]")].filter(anchor => {
                if (anchor.dataset.catalogCardStyles === "place") return hasPlaces;
                if (anchor.dataset.catalogCardStyles === "event") return hasEvents;
                return true;
              });
              const ready = await Promise.all(anchors.map(anchor => window.KidsMapLoadDeferredStyle?.(anchor)));
              if (requestId !== requestSequence || controller.signal.aborted) return;
              if (!ready.every(Boolean)) {
                window.location.href = url.href;
                return;
              }
            }
            const emptyResults = nextDocument.querySelector(".catalog-main-column .catalog-empty-state");
            if (emptyResults) {
              const presentation = document.querySelector("template[data-catalog-empty-results-styles]");
              const mappy = emptyResults.classList.contains("mappy-empty-state")
                ? document.querySelector("template[data-catalog-empty-styles]") : null;
              const loadStyle = window.KidsMapLoadDeferredStyle;
              if ((presentation || mappy) && !loadStyle) {
                window.location.href = url.href;
                return;
              }
              const [ready] = await Promise.all([loadStyle?.(presentation), loadStyle?.(mappy)]);
              if (requestId !== requestSequence || controller.signal.aborted) return;
              if (presentation && !ready) {
                window.location.href = url.href;
                return;
              }
            }
            replaceCatalogFragment(nextDocument, scrollTop, url, options);
          })
          .catch(function (error) {
            if (error.name === "AbortError" || requestId !== requestSequence) return;
            window.location.href = url.href;
          })
          .finally(function () {
            if (requestId === requestSequence) {
              activeRequest = null;
              stopResultsLoading();
            }
          });

        return true;
      }

      function triggerSubmit() {
        if (filtersForm) {
          if (!submitFiltersAjax()) {
            filtersForm.requestSubmit ? filtersForm.requestSubmit() : filtersForm.submit();
          }
        }
      }

      function initCustomSortDropdown() {
        document.querySelectorAll("[data-catalog-sort-wrap]").forEach(function (wrap) {
          if (wrap.dataset.sortInit === "true") return;
          wrap.dataset.sortInit = "true";

          const trigger = wrap.querySelector("[data-sort-trigger]");
          const menu = wrap.querySelector("[data-sort-menu]");
          const label = wrap.querySelector("[data-sort-label]");
          const select = wrap.querySelector("select[name='sort']");
          const options = wrap.querySelectorAll("[data-sort-value]");
          if (!trigger || !menu || !select) return;

          function toggleSortMenu(open) {
            const shouldOpen = typeof open === "boolean" ? open : !wrap.classList.contains("is-open");
            wrap.classList.toggle("is-open", shouldOpen);
            trigger.setAttribute("aria-expanded", shouldOpen ? "true" : "false");
          }

          trigger.addEventListener("click", function (e) {
            e.preventDefault();
            e.stopPropagation();
            toggleSortMenu();
          });

          options.forEach(function (opt) {
            opt.addEventListener("click", function (e) {
              e.preventDefault();
              e.stopPropagation();
              const val = opt.getAttribute("data-sort-value");
              const textNode = opt.querySelector(".km-sort-option-text");
              const text = textNode ? textNode.textContent.trim() : opt.textContent.trim();

              label.textContent = text;
              options.forEach(function (o) {
                const isSel = o === opt;
                o.classList.toggle("is-selected", isSel);
                o.setAttribute("aria-selected", isSel ? "true" : "false");
              });

              select.value = val;
              toggleSortMenu(false);
              select.dispatchEvent(new Event("change", { bubbles: true }));
            });
          });

          document.addEventListener("click", function (e) {
            if (wrap.classList.contains("is-open") && !wrap.contains(e.target)) {
              toggleSortMenu(false);
            }
          });

          wrap.addEventListener("keydown", function (e) {
            if (e.key === "Escape" && wrap.classList.contains("is-open")) {
              e.preventDefault();
              toggleSortMenu(false);
              trigger.focus();
            }
          });
        });
      }

      function bindDynamicCatalogControls() {
        document.querySelectorAll("[data-sort-submit]").forEach(function (select) {
          if (select.dataset.ajaxBound === "true") return;
          select.dataset.ajaxBound = "true";
          select.addEventListener("change", function () {
            if (filtersForm && !submitFiltersAjax()) {
              filtersForm.requestSubmit ? filtersForm.requestSubmit() : filtersForm.submit();
            }
          });
        });

        initCustomSortDropdown();
        if (window.kidsMapInitCustomSelects) {
          window.kidsMapInitCustomSelects(document);
        }
      }

      let liveFilterTimer = null;

      if (filtersForm) {
        filtersForm.addEventListener("submit", function (event) {
          event.preventDefault();
          const hadPending = liveFilterTimer !== null;
          window.clearTimeout(liveFilterTimer);
          liveFilterTimer = null;
          const activeQueryInput = mobileMedia.matches
            ? (document.getElementById("catalog-mobile-search") || document.getElementById("catalog-hero-search-input"))
            : document.getElementById("catalog-hero-search-input");
          const filtersQ = document.getElementById("filters-form-q");
          if (activeQueryInput && filtersQ) {
            filtersQ.value = activeQueryInput.value;
          }
          const targetUrl = buildFiltersUrl();
          if (mobileMedia.matches) {
            if (hadPending || targetUrl.search !== window.location.search) {
              if (!submitFiltersAjax(targetUrl)) window.location.assign(targetUrl.href);
            }
            if (window.kidsMapCloseFiltersDrawer) {
              window.kidsMapCloseFiltersDrawer(true);
            }
            return;
          }
          if (!submitFiltersAjax(targetUrl)) {
            window.location.assign(targetUrl.href);
          }
        });
        filtersForm.addEventListener("change", function (event) {
          if (event.target?.matches('[name="q"], [data-sort-submit]')) return;
          window.clearTimeout(liveFilterTimer);
          if (event.target?.matches("select.filter-select")) {
            liveFilterTimer = null;
            triggerSubmit();
            return;
          }
          const delay = event.target?.matches('input[type="range"]') ? 120 : 40;
          liveFilterTimer = window.setTimeout(function () {
            liveFilterTimer = null;
            triggerSubmit();
          }, delay);
        });
      }

      document.addEventListener("click", function (event) {
        if (!filtersForm) return;
        if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
        const link = event.target.closest(
          ".active-filter-chip, .mobile-active-chip, .active-filter-reset, .km-filter-head-reset, .km-btn-reset, .catalog-empty-reset"
        );
        if (!link || !link.getAttribute("href")) return;
        const targetUrl = new URL(link.getAttribute("href"), window.location.origin);
        if (targetUrl.origin !== window.location.origin || targetUrl.pathname !== window.location.pathname) return;
        if (!submitFiltersAjax(targetUrl, { syncSidebar: true })) return;
        event.preventDefault();
        window.clearTimeout(liveFilterTimer);
        liveFilterTimer = null;
      });

      window.addEventListener("popstate", function () {
        if (!filtersForm) return;
        window.clearTimeout(liveFilterTimer);
        liveFilterTimer = null;
        if (!submitFiltersAjax(new URL(window.location.href), { syncSidebar: true, skipHistory: true })) window.location.reload();
      });

      const heroSearchForm = document.querySelector(".catalog-hero-search");
      if (heroSearchForm) {
        heroSearchForm.addEventListener("submit", function (event) {
          if (!filtersForm) return;
          const heroQuery = heroSearchForm.querySelector('[name="q"]');
          const filtersQ = document.getElementById("filters-form-q");
          const filtersQuery = document.querySelector('.top-search-field[name="q"][form="filters-form"]');
          if (heroQuery && filtersQ) {
            filtersQ.value = heroQuery.value;
          }
          if (heroQuery && filtersQuery) {
            filtersQuery.value = heroQuery.value;
          }
          window.clearTimeout(liveFilterTimer);
          liveFilterTimer = null;
          if (submitFiltersAjax(buildFiltersUrl())) {
            event.preventDefault();
          }
        });
      }

      function syncSearchClearButton(input) {
        if (!input || !input.id) return;
        const button = document.querySelector('[data-search-clear][data-search-target="' + input.id + '"]');
        if (button) {
          button.hidden = !input.value;
        }
      }

      document.querySelectorAll("[data-search-input]").forEach(syncSearchClearButton);

      document.addEventListener("input", function (event) {
        if (event.target.matches("[data-search-input]")) {
          syncSearchClearButton(event.target);
        }
      });

      document.addEventListener("click", function (event) {
        const button = event.target.closest("[data-search-clear]");
        if (!button) return;

        const input = document.getElementById(button.dataset.searchTarget);
        if (!input) return;

        input.value = "";
        input.dispatchEvent(new Event("input", { bubbles: true }));
        input.focus();

        const form = input.form || button.closest("form");
        if (form) {
          if (form.classList.contains("mobile-catalog-search")) {
            window.location.href = buildFormUrl(form).href;
            return;
          }
          form.requestSubmit ? form.requestSubmit() : form.submit();
        }
      });

      window.kidsMapInitLocationTreeSelect?.();

      bindDynamicCatalogControls();

      document.querySelectorAll("[data-category-overflow]").forEach(function(section) {
        const extras = Array.from(section.querySelectorAll(".is-category-extra"));
        const toggle = section.querySelector("[data-category-overflow-toggle]");
        if (!extras.length || !toggle) return;

        let expanded = extras.some(function(item) {
          return item.classList.contains("is-active");
        });
        const label = toggle.querySelector("[data-category-overflow-label]");

        function renderCategoryOverflow() {
          extras.forEach(function(item) {
            item.hidden = !expanded;
          });
          toggle.setAttribute("aria-expanded", expanded ? "true" : "false");
          toggle.classList.toggle("is-expanded", expanded);
          if (label) {
            label.textContent = expanded ? toggle.dataset.lessLabel : toggle.dataset.moreLabel;
          }
        }

        toggle.addEventListener("click", function() {
          expanded = !expanded;
          renderCategoryOverflow();
        });
        renderCategoryOverflow();
      });

      document.querySelectorAll("[data-age-from][data-age-to]").forEach(function(btn) {
        btn.addEventListener("click", triggerSubmit);
      });
    })();
    /* ── Card contact toggle ── */
    (function () {
      document.addEventListener("click", function (e) {
        var btn = e.target.closest("[data-contact-toggle]");
        if (!btn) return;
        var stack = btn.closest(".card-action-stack");
        if (!stack) return;
        var drawer = stack.querySelector("[data-contact-drawer]");
        if (!drawer) return;
        var open = drawer.hidden;
        drawer.hidden = !open;
        btn.setAttribute("aria-expanded", open ? "true" : "false");
      });
      document.addEventListener("keydown", function (e) {
        if (e.key !== "Escape") return;
        document.querySelectorAll("[data-contact-toggle][aria-expanded='true']").forEach(function (btn) {
          const stack = btn.closest(".card-action-stack");
          const drawer = stack && stack.querySelector("[data-contact-drawer]");
          if (drawer) drawer.hidden = true;
          btn.setAttribute("aria-expanded", "false");
          btn.focus();
        });
      });
    })();

      (function () {
        const heroInput = document.getElementById("catalog-hero-search-input");
        const heroForm = document.getElementById("catalog-hero-search-form");
        document.querySelectorAll("[data-search-preset]").forEach(function (btn) {
          btn.addEventListener("click", function () {
            if (heroInput) {
              heroInput.value = btn.dataset.searchPreset;
              heroInput.dispatchEvent(new Event("input", { bubbles: true }));
              if (heroForm) {
                if (window.matchMedia("(max-width: 760px)").matches) {
                  heroForm.submit();
                } else {
                  const filtersQ = document.getElementById("filters-form-q");
                  if (filtersQ) filtersQ.value = heroInput.value;
                  heroForm.requestSubmit ? heroForm.requestSubmit() : heroForm.submit();
                }
              }
            }
          });
        });
      })();


      /* ── Age & Price Presets Handler ── */
      (function () {
        function syncAgePresets() {
          const fromInput = document.querySelector('.filter-age-range [data-range-from-input]');
          const toInput = document.querySelector('.filter-age-range [data-range-to-input]');
          if (!fromInput || !toInput) return;

          const currentFrom = fromInput.value;
          const currentTo = toInput.value;

          document.querySelectorAll('.age-preset-chip').forEach(function (chip) {
            const pFrom = chip.dataset.agePresetFrom;
            const pTo = chip.dataset.agePresetTo;
            const isMatch = (currentFrom === pFrom && currentTo === pTo) ||
                            (!currentFrom && !currentTo && pFrom === '0' && pTo === '18') ||
                            (currentFrom === '0' && currentTo === '18' && pFrom === '0' && pTo === '18');
            chip.classList.toggle('is-active', isMatch);
          });
        }

        document.addEventListener('click', function (e) {
          const ageChip = e.target.closest('.age-preset-chip');
          if (ageChip) {
            const fromInput = document.querySelector('.filter-age-range [data-range-from-input]');
            const toInput = document.querySelector('.filter-age-range [data-range-to-input]');
            const fromRange = document.querySelector('.filter-age-range [data-range-from-range]');
            const toRange = document.querySelector('.filter-age-range [data-range-to-range]');
            if (!fromInput || !toInput || !fromRange || !toRange) return;

            const pFrom = ageChip.dataset.agePresetFrom || '0';
            const pTo = ageChip.dataset.agePresetTo || '18';

            fromInput.value = pFrom;
            toInput.value = pTo;
            fromRange.value = pFrom;
            toRange.value = pTo;
            fromInput.dispatchEvent(new Event('input', { bubbles: true }));
            toInput.dispatchEvent(new Event('input', { bubbles: true }));
            toInput.dispatchEvent(new Event('change', { bubbles: true }));
            syncAgePresets();
            return;
          }

        });
      })();
