// Track switcher
document.querySelectorAll('[data-track-btn]').forEach(btn => {
  btn.addEventListener('click', () => {
    document.querySelectorAll('[data-track-btn]').forEach(b => b.classList.remove('is-active'));
    btn.classList.add('is-active');
    const track = btn.dataset.trackBtn;
    document.querySelectorAll('.faq-section').forEach(sec => {
      if (track === 'all' || sec.dataset.group === track) {
        sec.style.display = 'flex';
      } else {
        sec.style.display = 'none';
      }
    });
  });
});

// Universal Ultra-Smooth Sliding Accordion Engine for all items
(function initFaqAccordion() {
  const isAnimatingMap = new WeakMap();

  const reduceMotion = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches || !wrapAnimationAvailable();
  const wrapAnimationAvailable = () => typeof Element.prototype.animate === 'function';

  function slideDown(item, wrap) {
    if (reduceMotion()) { item.open = true; return; }
    if (isAnimatingMap.get(item)) return;
    isAnimatingMap.set(item, true);

    item.open = true;
    const inner = wrap.firstElementChild || wrap;
    const endHeight = inner.offsetHeight || wrap.scrollHeight;

    wrap.style.overflow = 'hidden';
    const anim = wrap.animate([
      { height: '0px', opacity: 0 },
      { height: endHeight + 'px', opacity: 1 }
    ], {
      duration: 320,
      easing: 'cubic-bezier(0.16, 1, 0.3, 1)'
    });

    anim.onfinish = () => {
      wrap.style.height = '';
      wrap.style.overflow = '';
      isAnimatingMap.set(item, false);
    };
  }

  function slideUp(item, wrap, callback) {
    if (reduceMotion()) { item.open = false; if (callback) callback(); return; }
    if (isAnimatingMap.get(item)) return;
    isAnimatingMap.set(item, true);

    const startHeight = wrap.offsetHeight || wrap.scrollHeight;
    wrap.style.overflow = 'hidden';

    const anim = wrap.animate([
      { height: startHeight + 'px', opacity: 1 },
      { height: '0px', opacity: 0 }
    ], {
      duration: 260,
      easing: 'cubic-bezier(0.16, 1, 0.3, 1)'
    });

    anim.onfinish = () => {
      item.open = false;
      wrap.style.height = '';
      wrap.style.overflow = '';
      isAnimatingMap.set(item, false);
      if (callback) callback();
    };
  }

  document.querySelectorAll('.faq-accordion-item').forEach(item => {
    const summary = item.querySelector('.faq-accordion-btn') || item.querySelector('summary');
    const wrap = item.querySelector('.faq-acc-body-wrap');
    if (!summary || !wrap) return;

    summary.addEventListener('click', (e) => {
      e.preventDefault();

      if (item.open) {
        slideUp(item, wrap);
      } else {
        // Close other open accordions in the same section smoothly
        const parentSec = item.closest('.faq-section') || item.parentElement;
        if (parentSec) {
          parentSec.querySelectorAll('.faq-accordion-item').forEach(other => {
            if (other !== item && other.open) {
              const otherWrap = other.querySelector('.faq-acc-body-wrap');
              if (otherWrap) slideUp(other, otherWrap);
            }
          });
        }
        slideDown(item, wrap);
      }
    });
  });
})();

// Helpful voting
const faqVoteThanksText = JSON.parse(document.getElementById('faq-vote-thanks-text').textContent);
document.querySelectorAll('.faq-vote-box').forEach(box => {
  box.querySelectorAll('button').forEach(b => {
    b.addEventListener('click', () => {
      const thanks = document.createElement('span');
      thanks.className = 'faq-vote-thanks';
      const icon = document.createElement('span');
      icon.className = 'material-symbols-rounded';
      icon.style.cssText = 'font-size:18px; color: #136f38;';
      icon.textContent = 'favorite';
      thanks.append(icon, ' ' + faqVoteThanksText);
      box.replaceChildren(thanks);
    });
  });
});
