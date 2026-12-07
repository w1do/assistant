import { describe, expect, it } from 'vitest'

import { formatMoney, formatRublesInput, parseRublesToMinor } from './money'

describe('money: рубли и копейки', () => {
  it('переводит рубли в копейки с копейками и без', () => {
    expect(parseRublesToMinor('12')).toBe(1200)
    expect(parseRublesToMinor('12,5')).toBe(1250)
    expect(parseRublesToMinor('12.50')).toBe(1250)
    expect(parseRublesToMinor('0')).toBe(0)
  })

  it('игнорирует пробелы в разрядах', () => {
    expect(parseRublesToMinor('1 234,56')).toBe(123456)
    expect(parseRublesToMinor('1\u00a0234,56')).toBe(123456)
  })

  it('отклоняет нечисловой ввод и лишние знаки после запятой', () => {
    expect(parseRublesToMinor('')).toBeNull()
    expect(parseRublesToMinor('12,345')).toBeNull()
    expect(parseRublesToMinor('-5')).toBeNull()
    expect(parseRublesToMinor('12 ₽')).toBeNull()
    expect(parseRublesToMinor('abc')).toBeNull()
  })

  it('показывает копейки в рублях с двумя знаками', () => {
    expect(formatMoney(123456).replace(/[\u00a0\u202f]/g, ' ')).toContain('1 234,56')
    expect(formatMoney(123456)).toContain('₽')
    expect(formatMoney(0)).toContain('0,00')
    expect(formatRublesInput(1250)).toBe('12,50')
  })
})
