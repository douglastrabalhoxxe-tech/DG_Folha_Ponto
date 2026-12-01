// ESLint 9 (flat config) — JS vanilla no navegador, sem bundler.
const globals = require('globals');

module.exports = [
  { ignores: ['static/js/vendor/**', 'node_modules/**', '.opencode/**'] },
  {
    files: ['static/js/**/*.js'],
    languageOptions: {
      ecmaVersion: 2022,
      sourceType: 'script',
      globals: {
        ...globals.browser,
        FolhaDomSafe: 'readonly',
        FolhaLifecycle: 'readonly',
        escHtml: 'writable',
        showToast: 'readonly',
        robustFetch: 'readonly',
        Chart: 'readonly',
        // Contratos reais de app-core.js e do layout compartilhado.
        appFetch: 'readonly',
        appReadJson: 'readonly',
        appEmptyState: 'readonly',
        showConfirm: 'readonly',
        showPrompt: 'readonly',
        loadChartJs: 'readonly',
        // Vendor Bootstrap e API nativa verificada por feature detection.
        bootstrap: 'readonly',
        FaceDetector: 'readonly',
        // Funções globais de filtros e ações usadas entre template e script.
        construirUrlAnalytics: 'readonly',
        editFunc: 'writable',
        editVale: 'writable',
      },
    },
    rules: {
      'no-undef': 'error',
      'no-unused-vars': ['warn', { args: 'none', caughtErrors: 'none' }],
      eqeqeq: ['warn', 'smart'],
      'no-implied-eval': 'error',
      'no-eval': 'error',
      'no-new-func': 'error',
      'no-script-url': 'error',
      'no-redeclare': ['error', { builtinGlobals: false }],
      'no-console': ['warn', { allow: ['warn', 'error'] }],
      'no-restricted-properties': [
        'error',
        {
          object: 'window',
          property: '__nativeFetch',
          message: 'use window.fetch (robustFetch)',
        },
      ],
    },
  },
];
