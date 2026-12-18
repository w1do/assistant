import js from '@eslint/js'
import reactHooks from 'eslint-plugin-react-hooks'
import reactRefresh from 'eslint-plugin-react-refresh'
import globals from 'globals'
import tseslint from 'typescript-eslint'

const deepEntityImport = {
  regex: '^@/entities/[^/]+/',
  message: 'Импортируйте сущность только через её индекс: @/entities/<сущность>.',
}

const boundaryRules = (patterns) => ({
  'no-restricted-imports': ['error', { patterns: [deepEntityImport, ...patterns] }],
})

export default tseslint.config(
  { ignores: ['dist', 'node_modules', 'src/shared/api/generated'] },
  {
    files: ['**/*.{ts,tsx}'],
    extends: [js.configs.recommended, ...tseslint.configs.recommended],
    languageOptions: {
      ecmaVersion: 2023,
      globals: globals.browser,
    },
    plugins: {
      'react-hooks': reactHooks,
      'react-refresh': reactRefresh,
    },
    rules: {
      ...reactHooks.configs.recommended.rules,
      'react-refresh/only-export-components': ['warn', { allowConstantExport: true }],
    },
  },
  {
    files: ['src/shared/ui/**/*.tsx'],
    rules: {
      'react-refresh/only-export-components': 'off',
    },
  },
  {
    files: ['src/**/*.{ts,tsx}'],
    rules: {
      'no-restricted-imports': ['error', { patterns: [deepEntityImport] }],
    },
  },
  {
    files: ['src/shared/**/*.{ts,tsx}'],
    rules: boundaryRules([
      {
        regex: '^@/(entities|features|widgets|pages|app)(/|$)',
        message: 'Слой shared не может импортировать слои выше.',
      },
    ]),
  },
  {
    files: ['src/entities/**/*.{ts,tsx}'],
    rules: boundaryRules([
      {
        regex: '^@/(entities|features|widgets|pages|app)(/|$)',
        message: 'Слой entities не может импортировать другие сущности и слои выше.',
      },
    ]),
  },
  {
    files: ['src/features/**/*.{ts,tsx}'],
    rules: boundaryRules([
      {
        regex: '^@/(features|widgets|pages|app)(/|$)',
        message: 'Слой features не может импортировать другие фичи и слои выше.',
      },
    ]),
  },
  {
    files: ['src/widgets/**/*.{ts,tsx}'],
    rules: boundaryRules([
      {
        regex: '^@/(pages|app)(/|$)',
        message: 'Слой widgets не может импортировать страницы и приложение.',
      },
    ]),
  },
  {
    files: ['src/pages/**/*.{ts,tsx}'],
    rules: boundaryRules([
      {
        regex: '^@/app(/|$)',
        message: 'Слой pages не может импортировать слой app.',
      },
    ]),
  },
  {
    files: ['src/**/*.test.{ts,tsx}', 'src/test/**/*.{ts,tsx}', 'src/modules/**/*.{ts,tsx}'],
    rules: {
      'no-restricted-imports': 'off',
    },
  },
)
