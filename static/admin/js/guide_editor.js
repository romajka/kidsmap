(() => {
    const form = document.getElementById('guidecollection_form');
    if (!form) return;
    const folder = form.querySelector('.ge-folder');
    const addFolder = folder.querySelector('a.add-related');
    if (addFolder) addFolder.textContent = '+ ' + folder.dataset.newFolder;
    // Suggest a readable path only for a new, empty slug. Never rewrite a saved or edited one.
    const letters = {
        а:'a', б:'b', в:'v', г:'g', д:'d', е:'e', ё:'yo', ж:'zh', з:'z', и:'i', й:'y',
        к:'k', л:'l', м:'m', н:'n', о:'o', п:'p', р:'r', с:'s', т:'t', у:'u', ф:'f',
        х:'kh', ц:'ts', ч:'ch', ш:'sh', щ:'shch', ъ:'', ы:'y', ь:'', э:'e', ю:'yu', я:'ya',
        ə:'e', ı:'i',
    };
    function suggest(title, limit) {
        const text = Array.from(title.toLowerCase(), char => letters[char] ?? char).join('');
        return text.normalize('NFD').replace(/[\u0300-\u036f'’]/g, '').replace(/[^a-z0-9]+/g, '-')
            .slice(0, limit).replace(/^-|-$/g, '');
    }
    for (const language of ['az', 'ru', 'en']) {
        const title = form.elements.namedItem('title_' + language);
        const slug = form.elements.namedItem('slug_' + language);
        if (!title || !slug || slug.value || slug.disabled) continue;
        const update = () => { slug.value = suggest(title.value, slug.maxLength); };
        title.addEventListener('input', update);
        slug.addEventListener('input', () => title.removeEventListener('input', update), { once: true });
    }
    const jumps = form.querySelector('.ge-jumps');
    if (jumps) {
        for (const link of jumps.querySelectorAll('[data-jump]')) {
            const item = form.querySelector('.inline-related:not(.empty-form) [data-block="' + link.dataset.jump + '"]');
            if (item) link.href = '#' + item.closest('.inline-related').id;
            else link.hidden = true;
        }
        jumps.hidden = false;
    }
    const buttons = form.querySelectorAll('[data-edit]');
    const error = form.querySelector('[data-copy] .errorlist');
    let language = error?.closest('[data-copy]').dataset.copy || form.dataset.lang;

    function showLanguage(code) {
        language = code;
        for (const panel of form.querySelectorAll('[data-copy]')) {
            panel.hidden = panel.dataset.copy !== code;
        }
        for (const button of buttons) {
            button.setAttribute('aria-pressed', String(button.dataset.edit === code));
        }
    }
    for (const button of buttons) {
        if (form.querySelector('[data-copy="' + button.dataset.edit + '"] .errorlist')) {
            button.textContent += ' !';
        }
        button.addEventListener('click', () => showLanguage(button.dataset.edit));
    }
    form.querySelector('.ge-languages').hidden = false;
    form.addEventListener('formset:added', (event) => {
        showLanguage(language);
        const inputs = Array.from(form.querySelectorAll('.inline-related:not(.empty-form) input[name$="-order"]'));
        const previous = inputs.filter(input => !event.target.contains(input));
        const next = event.target.querySelector('input[name$="-order"]');
        if (next) next.value = Math.max(0, ...previous.map(input => Number(input.value))) + 10;
    });
    showLanguage(language);
})();
