import js from '@eslint/js';
import globals from 'globals';

export default [
  {
    files: ['static/js/**/*.js'],
    ...js.configs.recommended,
    languageOptions: {
      globals: globals.browser,
    },
    rules: {
      ...js.configs.recommended.rules,
      'no-var': 'warn',
    },
  },
];
