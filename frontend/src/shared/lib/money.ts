const rublesFormatter = new Intl.NumberFormat('ru-RU', {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
})

const RUBLE_PATTERN = /^\d+(\.\d{1,2})?$/

export const MINOR_PER_RUBLE = 100

/** Копейки → «1 234,56 ₽». */
export function formatMoney(minor: number): string {
  if (!Number.isFinite(minor)) {
    return '—'
  }

  return `${rublesFormatter.format(minor / MINOR_PER_RUBLE)} ₽`
}

/** Копейки → «1 234,56» без символа валюты: для полей ввода в рублях. */
export function formatRublesInput(minor: number): string {
  if (!Number.isFinite(minor)) {
    return ''
  }

  return rublesFormatter.format(minor / MINOR_PER_RUBLE)
}

/** «1 234,56 ₽» или «1234.56» → 123456 копеек. null — значение не разобрать. */
export function parseRublesToMinor(input: string): number | null {
  const normalized = input.replace(/[\s\u00a0\u202f]/g, '').replace(',', '.')

  if (!RUBLE_PATTERN.test(normalized)) {
    return null
  }

  const [rubles, fraction = ''] = normalized.split('.')

  return Number(rubles) * MINOR_PER_RUBLE + Number(fraction.padEnd(2, '0'))
}
