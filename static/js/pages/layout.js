// Previne o "Flash Branco" antes da montagem completa do layout.
(function applyStoredTheme() {
    const theme = localStorage.getItem('theme');
    if (
        theme === 'dark'
        || (!theme && window.matchMedia('(prefers-color-scheme: dark)').matches)
    ) {
        document.documentElement.setAttribute('data-theme', 'dark');
    }
})();
