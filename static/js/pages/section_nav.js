(function () {
    'use strict';

    function initSectionSwitcher(root) {
        const buttons = [...root.querySelectorAll('[data-section-target]')];
        const panels = [...root.querySelectorAll('[data-section-panel]')];
        const validSections = new Set(buttons.map((button) => button.dataset.sectionTarget));
        if (!buttons.length || !panels.length) return;

        const defaultSection = root.dataset.defaultSection || buttons[0].dataset.sectionTarget;
        const hashPrefix = root.dataset.hashPrefix || '';

        function sectionFromHash() {
            const rawHash = window.location.hash.slice(1);
            if (!rawHash.startsWith(hashPrefix)) return '';
            const section = rawHash.slice(hashPrefix.length);
            return validSections.has(section) ? section : '';
        }

        function selectSection(section, options = {}) {
            const selected = validSections.has(section) ? section : defaultSection;
            panels.forEach((panel) => {
                panel.hidden = panel.dataset.sectionPanel !== selected;
            });
            buttons.forEach((button) => {
                const active = button.dataset.sectionTarget === selected;
                button.classList.toggle('active', active);
                button.setAttribute('aria-pressed', active ? 'true' : 'false');
                button.tabIndex = active ? 0 : -1;
                if (active && options.focus) button.focus();
            });
            if (options.updateHash !== false) {
                const url = new URL(window.location.href);
                url.hash = `${hashPrefix}${selected}`;
                window.history.replaceState(null, '', url);
            }
        }

        buttons.forEach((button, index) => {
            button.addEventListener('click', () => selectSection(button.dataset.sectionTarget));
            button.addEventListener('keydown', (event) => {
                if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
                event.preventDefault();
                let nextIndex = index;
                if (event.key === 'ArrowLeft') nextIndex = (index - 1 + buttons.length) % buttons.length;
                if (event.key === 'ArrowRight') nextIndex = (index + 1) % buttons.length;
                if (event.key === 'Home') nextIndex = 0;
                if (event.key === 'End') nextIndex = buttons.length - 1;
                selectSection(buttons[nextIndex].dataset.sectionTarget, {focus: true});
            });
        });

        selectSection(sectionFromHash() || defaultSection, {updateHash: false});
        window.addEventListener('hashchange', () => {
            const section = sectionFromHash();
            if (section) selectSection(section, {updateHash: false});
        });
    }

    function init() {
        document.querySelectorAll('[data-section-switcher]').forEach(initSectionSwitcher);
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', init, {once: true});
    } else {
        init();
    }
}());
