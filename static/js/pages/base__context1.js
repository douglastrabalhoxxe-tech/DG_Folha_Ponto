const __page_context_base__context1 = JSON.parse(document.getElementById('js-context-base-1').dataset.values);
const __context_value_base__context1 = (index) => __page_context_base__context1[index];

// Tema escuro - aplicar antes do render para evitar flash
        (function() {
            const theme = localStorage.getItem('theme');
            if (theme === 'dark' || (!theme && window.matchMedia('(prefers-color-scheme: dark)').matches)) {
                document.documentElement.setAttribute('data-theme', 'dark');
            }
        })();

        // Token CSRF para requisições AJAX
        window.csrfToken = __context_value_base__context1(0);
        window.__CHART_JS_URL = __context_value_base__context1(1);
