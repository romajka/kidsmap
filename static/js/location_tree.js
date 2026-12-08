(function () {
  window.kidsMapInitLocationTreeSelect = function () {
    const container = document.querySelector('[data-tree-select="district"]');
    if (!container) return;
    const trigger = container.querySelector('.km-tree-trigger');
    const triggerText = container.querySelector('.km-tree-trigger-text');
    const dropdown = container.querySelector('.km-tree-dropdown');
    const targetSelect = document.querySelector('select[name="district"]');
    if (!trigger || !triggerText || !dropdown || !targetSelect) return;

    const defaultLabel = triggerText.textContent.trim();
    const { allBakuLabel, toggleLabel } = dropdown.dataset;
    const selectsParent = container.hasAttribute('data-tree-select-parent');
    const optionsStyles = document.getElementById('location-tree-options-styles');
    const menuStyles = document.querySelector('template[data-catalog-filter-menu-styles]');
    let pendingOpen = null;

    function prepareStyles() {
      return window.KidsMapLoadDeferredStyle?.(optionsStyles);
    }

    function cleanDistrictLabel(label) {
      if (label && label.includes(':')) {
        return label.split(':')[1].trim();
      }
      return label;
    }

    function getOptions() {
      return Array.from(targetSelect.options).map(function (opt) {
        const label = opt.dataset.labelCurrent || opt.textContent.trim();
        const labelWithCount = opt.textContent.trim();
        return {
          value: opt.value,
          label: label,
          labelWithCount: labelWithCount,
          count: opt.value ? parseInt(labelWithCount.split('—')[1] || '0') : null
        };
      });
    }

    function createNodeRow(value, label, labelWithCount, hasChildren, isChild, isBakuAll, isLastChild) {
      const row = document.createElement('div');
      row.className = 'km-tree-row';
      row.setAttribute('role', 'treeitem');
      row.setAttribute('tabindex', '-1');
      row.dataset.value = value;

      if (isChild) {
        row.classList.add('km-tree-row--child');
        if (isBakuAll) {
          row.classList.add('km-tree-row--baku-all');
        }
        if (isLastChild) {
          row.classList.add('km-tree-row--last-child');
        }
      }

      let isSelected = false;
      if (value === 'baku') {
        if (targetSelect.value === 'baku' && isBakuAll) {
          isSelected = true;
        }
      } else {
        if (targetSelect.value === value) {
          isSelected = true;
        }
      }

      if (isSelected) {
        row.classList.add('is-selected');
        row.setAttribute('aria-selected', 'true');
      } else {
        row.setAttribute('aria-selected', 'false');
      }

      if (hasChildren) {
        const toggle = document.createElement('button');
        toggle.type = 'button';
        toggle.className = 'km-tree-chevron';
        toggle.setAttribute('aria-label', toggleLabel);
        toggle.setAttribute('tabindex', '-1');
        toggle.innerHTML = `
            <svg viewBox="0 0 24 24" width="16" height="16" stroke="currentColor" stroke-width="2.5" fill="none" stroke-linecap="round" stroke-linejoin="round" class="km-tree-chevron-icon">
              <polyline points="9 18 15 12 9 6"></polyline>
            </svg>
          `;
        row.appendChild(toggle);
      } else if (!isChild) {
        const spacer = document.createElement('div');
        spacer.className = 'km-tree-spacer';
        row.appendChild(spacer);
      }

      if (isChild) {
        const branch = document.createElement('div');
        branch.className = 'km-tree-branch';
        row.appendChild(branch);
      }

      const labelSpan = document.createElement('span');
      labelSpan.className = 'km-tree-label';

      const countPart = (labelWithCount?.split('—')[1] || '').trim();
      labelSpan.textContent = label;
      if (countPart) {
        const count = document.createElement('span');
        count.className = 'km-tree-count';
        count.textContent = `— ${countPart}`;
        labelSpan.append(' ', count);
      }
      row.appendChild(labelSpan);

      row.addEventListener('click', function (e) {
        if (hasChildren && (!selectsParent || e.target.closest('.km-tree-chevron'))) {
          if (selectsParent) e.stopPropagation();
          toggleNode(row);
        } else {
          selectValue(value);
        }
      });

      return row;
    }

    function toggleNode(row) {
      const parentNode = row.closest('.km-tree-node');
      if (!parentNode) return;
      const children = parentNode.querySelector('.km-tree-children');
      if (!children) return;

      const isExpanded = row.getAttribute('aria-expanded') === 'true';
      row.setAttribute('aria-expanded', isExpanded ? 'false' : 'true');
      children.hidden = isExpanded;
    }

    function selectValue(value) {
      targetSelect.value = value;
      targetSelect.dispatchEvent(new Event('change', { bubbles: true }));
      closeDropdown();
    }

    function buildTreeHTML() {
      dropdown.innerHTML = '';
      const options = getOptions();

      const bakuOption = options.find(o => o.value === 'baku');
      const bakuDistricts = options.filter(o => o.value.startsWith('baku_'));
      const otherRegions = options.filter(o => o.value && o.value !== 'baku' && !o.value.startsWith('baku_'));

      if (bakuOption) {
        const bakuNode = document.createElement('div');
        bakuNode.className = 'km-tree-node km-tree-parent';

        const hasChildren = bakuDistricts.length > 0;
        const bakuRow = createNodeRow(bakuOption.value, bakuOption.label, bakuOption.labelWithCount, hasChildren);
        bakuNode.appendChild(bakuRow);

        if (hasChildren) {
          const childrenContainer = document.createElement('div');
          childrenContainer.className = 'km-tree-children';
          childrenContainer.setAttribute('role', 'group');

          const isBakuSelected = targetSelect.value === 'baku' || targetSelect.value.startsWith('baku_');
          bakuRow.setAttribute('aria-expanded', isBakuSelected ? 'true' : 'false');
          childrenContainer.hidden = !isBakuSelected;

          const bakuCountPart = bakuOption.labelWithCount.split('—')[1] || '';
          const allBakuWithCount = allBakuLabel + (bakuCountPart ? ' — ' + bakuCountPart : '');
          const allBakuRow = createNodeRow('baku', allBakuLabel, allBakuWithCount, false, true, true);
          childrenContainer.appendChild(allBakuRow);

          bakuDistricts.forEach((dist, idx) => {
            const isLast = idx === bakuDistricts.length - 1;
            const distRow = createNodeRow(dist.value, cleanDistrictLabel(dist.label), cleanDistrictLabel(dist.labelWithCount), false, true, false, isLast);
            childrenContainer.appendChild(distRow);
          });

          bakuNode.appendChild(childrenContainer);
        }
        dropdown.appendChild(bakuNode);
      }

      otherRegions.forEach(reg => {
        const regRow = createNodeRow(reg.value, reg.label, reg.labelWithCount, false);
        dropdown.appendChild(regRow);
      });
    }

    function clearPendingOpen() {
      pendingOpen = null;
      trigger.removeAttribute('aria-busy');
    }

    async function openDropdown() {
      if (!dropdown.hidden || pendingOpen) return;
      const styles = prepareStyles();
      const menu = menuStyles && window.KidsMapLoadDeferredStyle?.(menuStyles);
      if (styles || menu) {
        const opening = {};
        pendingOpen = opening;
        trigger.setAttribute('aria-busy', 'true');
        // Base rules keep the dropdown usable if its decorative styles fail to load.
        await Promise.all([styles, menu]);
        if (pendingOpen !== opening) return;
        clearPendingOpen();
      }

      dropdown.hidden = false;
      trigger.setAttribute('aria-expanded', 'true');
      buildTreeHTML();
      focusItem(dropdown.querySelector('.km-tree-row'));
    }

    function closeDropdown(restoreFocus = true) {
      clearPendingOpen();
      dropdown.hidden = true;
      trigger.setAttribute('aria-expanded', 'false');
      if (restoreFocus) trigger.focus();
    }

    function getVisibleItems() {
      const items = [];
      const rows = Array.from(dropdown.querySelectorAll('.km-tree-row'));
      rows.forEach(row => {
        const parentChildren = row.closest('.km-tree-children');
        if (!parentChildren || !parentChildren.hidden) {
          items.push(row);
        }
      });
      return items;
    }

    function focusItem(item) {
      if (!item) return;
      const allRows = dropdown.querySelectorAll('.km-tree-row');
      allRows.forEach(row => {
        row.setAttribute('tabindex', '-1');
      });
      item.setAttribute('tabindex', '0');
      item.focus();
    }

    dropdown.addEventListener('keydown', function (e) {
      const active = document.activeElement;
      if (!active || !active.classList.contains('km-tree-row')) return;

      const visibleItems = getVisibleItems();
      const index = visibleItems.indexOf(active);

      switch (e.key) {
        case 'ArrowDown':
          e.preventDefault();
          if (index < visibleItems.length - 1) {
            focusItem(visibleItems[index + 1]);
          }
          break;
        case 'ArrowUp':
          e.preventDefault();
          if (index > 0) {
            focusItem(visibleItems[index - 1]);
          }
          break;
        case 'ArrowRight':
          e.preventDefault();
          if (active.querySelector('.km-tree-chevron')) {
            const isExpanded = active.getAttribute('aria-expanded') === 'true';
            if (!isExpanded) {
              toggleNode(active);
            } else {
              if (index < visibleItems.length - 1) {
                focusItem(visibleItems[index + 1]);
              }
            }
          }
          break;
        case 'ArrowLeft':
          e.preventDefault();
          if (active.querySelector('.km-tree-chevron')) {
            const isExpanded = active.getAttribute('aria-expanded') === 'true';
            if (isExpanded) {
              toggleNode(active);
            }
          } else if (active.classList.contains('km-tree-row--child')) {
            const parentRow = dropdown.querySelector('.km-tree-node > .km-tree-row');
            if (parentRow) {
              focusItem(parentRow);
            }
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
        case 'Home':
          e.preventDefault();
          if (visibleItems.length > 0) {
            focusItem(visibleItems[0]);
          }
          break;
        case 'End':
          e.preventDefault();
          if (visibleItems.length > 0) {
            focusItem(visibleItems[visibleItems.length - 1]);
          }
          break;
      }
    });

    trigger.addEventListener('pointerenter', prepareStyles);
    trigger.addEventListener('focusin', prepareStyles);
    trigger.addEventListener('click', function (e) {
      e.stopPropagation();
      if (dropdown.hidden && !pendingOpen) openDropdown();
      else closeDropdown();
    });

    trigger.addEventListener('keydown', function (e) {
      if (e.key === 'Escape' && pendingOpen) {
        e.preventDefault();
        e.stopPropagation();
        closeDropdown(false);
      } else if (e.key === 'ArrowDown' || e.key === 'ArrowUp' || e.key === 'Enter' || e.key === ' ') {
        e.preventDefault();
        openDropdown();
      }
    });

    function dismissOnOutsideInteraction(e) {
      if (!container.contains(e.target) && (pendingOpen || !dropdown.hidden)) closeDropdown(false);
    }
    document.addEventListener('pointerdown', dismissOnOutsideInteraction, true);
    document.addEventListener('focusin', dismissOnOutsideInteraction);

    function updateTriggerLabel() {
      const selectedVal = targetSelect.value;
      const options = getOptions();
      const selectedOpt = options.find(o => o.value === selectedVal);
      if (selectedOpt && selectedVal !== '') {
        if (selectedVal.startsWith('baku_')) {
          const bakuOpt = options.find(o => o.value === 'baku');
          const bakuLabel = bakuOpt ? bakuOpt.label : 'Bakı';
          triggerText.textContent = `${bakuLabel} · ${cleanDistrictLabel(selectedOpt.label)}`;
        } else {
          triggerText.textContent = selectedOpt.label;
        }
        container.classList.add('is-active');
      } else {
        triggerText.textContent = defaultLabel;
        container.classList.remove('is-active');
      }
    }

    targetSelect.addEventListener('change', updateTriggerLabel);
    targetSelect.addEventListener('km-sync-ui', updateTriggerLabel);
    updateTriggerLabel();
  };
}());
