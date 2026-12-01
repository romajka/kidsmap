/**
 * KidsMap Modern Header & Mobile Drawer Controller
 * Handles mobile slide-over drawer, accessible dropdowns, and scroll elevation.
 */
(function () {
  'use strict';

  function initKidsMapHeader() {
    const header = document.getElementById('km-site-header');
    const drawer = document.getElementById('km-mobile-drawer');
    const burgerOpenBtn = document.getElementById('km-burger-open');
    const burgerCloseBtn = document.getElementById('km-burger-close');
    const drawerBackdrop = document.getElementById('km-drawer-backdrop');

    /* ── 1. Scroll State Elevation ── */
    if (header) {
      let isScrolled = false;
      let ticking = false;

      function onScroll() {
        const scrolled = window.scrollY > 10;
        if (scrolled !== isScrolled) {
          isScrolled = scrolled;
          header.classList.toggle('is-scrolled', isScrolled);
        }
        ticking = false;
      }

      window.addEventListener('scroll', function () {
        if (!ticking) {
          window.requestAnimationFrame(onScroll);
          ticking = true;
        }
      }, { passive: true });

      // Initial check
      onScroll();
    }

    /* ── 2. Mobile Drawer Controls ── */
    if (drawer && burgerOpenBtn) {
      let previousActiveElement = null;
      let pendingOpen = null;
      const drawerStyles = document.querySelector('template[data-mobile-drawer-styles]');

      function prepareDrawerStyles() {
        return window.KidsMapLoadDeferredStyle?.(drawerStyles);
      }

      function cancelPendingOpen() {
        pendingOpen = null;
        burgerOpenBtn.removeAttribute('aria-busy');
      }

      function openDrawer(opener) {
        previousActiveElement = opener;
        drawer.classList.add('is-active');
        drawer.setAttribute('aria-hidden', 'false');
        burgerOpenBtn.setAttribute('aria-expanded', 'true');
        if (header) header.classList.add('is-drawer-open');
        document.body.classList.add('km-drawer-locked');
        document.body.style.overflow = 'hidden';

        // Wait for the animated panel to become focusable; never steal focus
        // after the user has already entered the drawer or closed it.
        if (burgerCloseBtn) {
          let attempts = 0;
          function focusDrawerControl() {
            if (!drawer.classList.contains('is-active') || drawer.contains(document.activeElement)) return;
            const style = window.getComputedStyle(burgerCloseBtn);
            if (style.visibility !== 'hidden' && style.display !== 'none') {
              burgerCloseBtn.focus({ preventScroll: true });
            }
            if (document.activeElement !== burgerCloseBtn && ++attempts < 60) {
              window.requestAnimationFrame(focusDrawerControl);
            }
          }
          window.requestAnimationFrame(focusDrawerControl);
        }
      }

      function closeDrawer() {
        if (!drawer.classList.contains('is-active')) return;

        drawer.classList.remove('is-active');
        drawer.setAttribute('aria-hidden', 'true');
        burgerOpenBtn.setAttribute('aria-expanded', 'false');
        if (header) header.classList.remove('is-drawer-open');
        document.body.classList.remove('km-drawer-locked');
        document.body.style.overflow = '';

        if (previousActiveElement && typeof previousActiveElement.focus === 'function' && !drawer.contains(previousActiveElement)) {
          previousActiveElement.focus();
        } else if (burgerOpenBtn && typeof burgerOpenBtn.focus === 'function') {
          burgerOpenBtn.focus();
        }
      }

      burgerOpenBtn.addEventListener('focus', prepareDrawerStyles);
      burgerOpenBtn.addEventListener('pointerenter', prepareDrawerStyles);
      burgerOpenBtn.addEventListener('click', async function (e) {
        e.preventDefault();
        if (drawer.classList.contains('is-active')) {
          closeDrawer();
          return;
        }
        if (pendingOpen) {
          cancelPendingOpen();
          return;
        }

        const opener = document.activeElement;
        const styles = prepareDrawerStyles();
        if (styles) {
          const request = {};
          pendingOpen = request;
          burgerOpenBtn.setAttribute('aria-busy', 'true');
          // The base header keeps the drawer usable if its extra styles fail.
          await styles;
          if (pendingOpen !== request) return;
          cancelPendingOpen();
        }
        openDrawer(opener);
      });

      document.addEventListener('pointerdown', function (e) {
        if (pendingOpen && !burgerOpenBtn.contains(e.target)) cancelPendingOpen();
      });

      if (burgerCloseBtn) {
        burgerCloseBtn.addEventListener('click', function (e) {
          e.preventDefault();
          closeDrawer();
        });
      }

      if (drawerBackdrop) {
        drawerBackdrop.addEventListener('click', function () {
          closeDrawer();
        });
        drawerBackdrop.addEventListener('touchstart', function (e) {
          e.preventDefault();
          closeDrawer();
        }, { passive: false });
      }

      // Close on ESC key or Trap Focus
      document.addEventListener('keydown', function (e) {
        if (pendingOpen && (e.key === 'Escape' || e.key === 'Tab')) cancelPendingOpen();
        if (!drawer.classList.contains('is-active')) return;

        if (e.key === 'Escape') {
          closeDrawer();
          return;
        }

        if (e.key === 'Tab') {
          const focusable = drawer.querySelectorAll(
            'button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])'
          );
          if (!focusable.length) return;

          const first = focusable[0];
          const last = focusable[focusable.length - 1];

          if (e.shiftKey && document.activeElement === first) {
            e.preventDefault();
            last.focus();
          } else if (!e.shiftKey && document.activeElement === last) {
            e.preventDefault();
            first.focus();
          }
        }
      });
    }

    /* ── 3. Desktop Dropdown Menus ── */
    const dropdownWrappers = document.querySelectorAll('[data-dropdown]');

    dropdownWrappers.forEach(function (wrapper) {
      const trigger = wrapper.querySelector('[data-dropdown-trigger]');
      const menu = wrapper.querySelector('[data-dropdown-menu]');
      if (!trigger || !menu) return;

      function toggleDropdown(open) {
        const shouldOpen = typeof open === 'boolean' ? open : !wrapper.classList.contains('is-open');

        // Close other dropdowns first
        if (shouldOpen) {
          dropdownWrappers.forEach(function (other) {
            if (other !== wrapper) {
              other.classList.remove('is-open');
              const otherTrigger = other.querySelector('[data-dropdown-trigger]');
              if (otherTrigger) otherTrigger.setAttribute('aria-expanded', 'false');
            }
          });
        }

        wrapper.classList.toggle('is-open', shouldOpen);
        trigger.setAttribute('aria-expanded', shouldOpen ? 'true' : 'false');
      }

      trigger.addEventListener('click', function (e) {
        e.preventDefault();
        e.stopPropagation();
        toggleDropdown();
      });

      // Keyboard navigation in menu
      wrapper.addEventListener('keydown', function (e) {
        if (e.key === 'Escape' && wrapper.classList.contains('is-open')) {
          e.preventDefault();
          toggleDropdown(false);
          trigger.focus();
        }
      });
    });

    // Close dropdowns when clicking outside
    document.addEventListener('click', function (e) {
      dropdownWrappers.forEach(function (wrapper) {
        if (wrapper.classList.contains('is-open') && !wrapper.contains(e.target)) {
          wrapper.classList.remove('is-open');
          const trigger = wrapper.querySelector('[data-dropdown-trigger]');
          if (trigger) trigger.setAttribute('aria-expanded', 'false');
        }
      });
    });

    /* ── 4. Animated Language Switcher Slider ── */
    const langSwitcher = document.querySelector('[data-lang-switcher]');
    if (langSwitcher) {
      const langBtns = Array.from(langSwitcher.querySelectorAll('.km-drawer-lang-btn'));
      let isNavigating = false;

      function selectLanguage(targetBtn) {
        if (!targetBtn || isNavigating) return;
        const targetIndex = targetBtn.getAttribute('data-lang-index');
        if (targetIndex === null) return;

        const currentIndex = langSwitcher.style.getPropertyValue('--lang-index').trim();
        if (targetIndex === currentIndex && targetBtn.classList.contains('active')) {
          return;
        }

        isNavigating = true;
        const targetUrl = targetBtn.getAttribute('href');

        // Trigger smooth glide animation
        langSwitcher.classList.add('is-animating');
        langSwitcher.style.setProperty('--lang-index', targetIndex);

        // Update button visual states
        langBtns.forEach(function (btn) {
          const isActive = btn === targetBtn;
          btn.classList.toggle('active', isActive);
          btn.setAttribute('aria-checked', isActive ? 'true' : 'false');
        });

        // Delay navigation slightly so user sees the fluid slider spring animation
        setTimeout(function () {
          if (targetUrl) {
            window.location.href = targetUrl;
          } else {
            isNavigating = false;
            langSwitcher.classList.remove('is-animating');
          }
        }, 260);
      }

      langBtns.forEach(function (btn) {
        btn.addEventListener('click', function (e) {
          e.preventDefault();
          selectLanguage(btn);
        });
      });

      // Touch swipe support across segmented pills
      let touchStartX = 0;
      let touchStartIndex = 0;
      let isTouching = false;

      langSwitcher.addEventListener('touchstart', function (e) {
        if (e.touches.length !== 1 || isNavigating) return;
        touchStartX = e.touches[0].clientX;
        const currentActive = langSwitcher.querySelector('.km-drawer-lang-btn.active');
        touchStartIndex = currentActive ? parseInt(currentActive.getAttribute('data-lang-index') || '0', 10) : 0;
        isTouching = true;
      }, { passive: true });

      langSwitcher.addEventListener('touchmove', function (e) {
        if (!isTouching || isNavigating || e.touches.length !== 1) return;
        const touchCurrentX = e.touches[0].clientX;
        const diffX = touchCurrentX - touchStartX;
        const rect = langSwitcher.getBoundingClientRect();
        const itemWidth = rect.width / 3;

        if (Math.abs(diffX) > itemWidth * 0.45) {
          const step = diffX > 0 ? 1 : -1;
          const nextIndex = Math.max(0, Math.min(2, touchStartIndex + step));
          if (nextIndex !== touchStartIndex) {
            const nextBtn = langBtns[nextIndex];
            if (nextBtn) {
              isTouching = false;
              selectLanguage(nextBtn);
            }
          }
        }
      }, { passive: true });

      langSwitcher.addEventListener('touchend', function () {
        isTouching = false;
      }, { passive: true });
    }

    /* ── 5. Header Language Pickers (desktop + mobile) ── */
    document.querySelectorAll('[data-mlang]').forEach(function (mobileLang) {
      const mlangTrigger = mobileLang.querySelector('[data-dropdown-trigger]');
      const mlangOptions = Array.from(mobileLang.querySelectorAll('.km-mlang__option'));
      const reduceMotion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      let mlangNavigating = false;

      // Keyboard users land on the current language when the menu opens
      if (mlangTrigger) {
        mlangTrigger.addEventListener('click', function (e) {
          if (e.detail !== 0 || !mobileLang.classList.contains('is-open')) return;
          const current = mobileLang.querySelector('.km-mlang__option.is-active') || mlangOptions[0];
          if (current) window.setTimeout(function () { current.focus({ preventScroll: true }); }, 60);
        });
      }

      mobileLang.addEventListener('keydown', function (e) {
        if (!mobileLang.classList.contains('is-open')) return;
        if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp' && e.key !== 'Home' && e.key !== 'End') return;
        e.preventDefault();
        const index = mlangOptions.indexOf(document.activeElement);
        let next = 0;
        if (e.key === 'End') next = mlangOptions.length - 1;
        else if (e.key === 'ArrowDown') next = index < 0 ? 0 : (index + 1) % mlangOptions.length;
        else if (e.key === 'ArrowUp') next = index <= 0 ? mlangOptions.length - 1 : index - 1;
        mlangOptions[next].focus({ preventScroll: true });
      });

      mlangOptions.forEach(function (option) {
        option.addEventListener('click', function (e) {
          if (mlangNavigating) { e.preventDefault(); return; }
          if (option.classList.contains('is-active')) {
            e.preventDefault();
            mobileLang.classList.remove('is-open');
            if (mlangTrigger) {
              mlangTrigger.setAttribute('aria-expanded', 'false');
              mlangTrigger.focus({ preventScroll: true });
            }
            return;
          }
          const href = option.getAttribute('href');
          if (!href || reduceMotion || e.metaKey || e.ctrlKey || e.shiftKey) return;

          e.preventDefault();
          mlangNavigating = true;

          const rect = option.getBoundingClientRect();
          const ripple = document.createElement('span');
          ripple.className = 'km-mlang__ripple';
          ripple.style.left = ((e.clientX || rect.left + rect.width / 2) - rect.left) + 'px';
          ripple.style.top = ((e.clientY || rect.top + rect.height / 2) - rect.top) + 'px';
          option.appendChild(ripple);

          mlangOptions.forEach(function (other) {
            const isTarget = other === option;
            other.classList.toggle('is-active', isTarget);
            other.setAttribute('aria-checked', isTarget ? 'true' : 'false');
          });

          const chipFlag = mobileLang.querySelector('.km-mlang__flag img');
          const chipCode = mobileLang.querySelector('.km-mlang__code');
          const optFlag = option.querySelector('.km-mlang__opt-flag img');
          const optCode = option.querySelector('.km-mlang__opt-code');
          mobileLang.classList.add('is-switching');
          window.setTimeout(function () {
            if (chipFlag && optFlag) chipFlag.src = optFlag.src;
            if (chipCode && optCode) chipCode.textContent = optCode.textContent;
          }, 220);

          window.setTimeout(function () {
            window.location.href = href;
          }, 380);
        });
      });

      // Pages restored from the back/forward cache must be interactive again
      window.addEventListener('pageshow', function (e) {
        if (!e.persisted || !mlangNavigating) return;
        // Language switch was interrupted (back button): restore the real state
        window.location.reload();
      });
    });
  }

  // Initialize once DOM is loaded
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initKidsMapHeader);
  } else {
    initKidsMapHeader();
  }
})();
