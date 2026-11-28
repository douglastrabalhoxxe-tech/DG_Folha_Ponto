import js from '@eslint/js';
import globals from 'globals';

export default [
  // Bibliotecas de terceiros e arquivos gerados/minificados nao sao codigo mantido aqui.
  { ignores: ['static/vendor/**', '**/*.min.js', 'node_modules/**'] },
  {
    files: ['static/**/*.js'],
    ...js.configs.recommended,
    languageOptions: {
      ecmaVersion: 'latest',
      sourceType: 'script',
      globals: {
        ...globals.browser,
        ...globals.serviceworker,
      },
    },
    rules: {
      // Prefixo '_' indica parametro/variavel deliberadamente nao utilizada.
      'no-unused-vars': [
        'error',
        {
          argsIgnorePattern: '^_',
          varsIgnorePattern: '^_',
          caughtErrorsIgnorePattern: '^_',
        },
      ],
    },
  },
];
