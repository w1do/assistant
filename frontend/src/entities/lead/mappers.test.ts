import { describe, expect, it } from 'vitest'

import { mapLeadStatus } from './mappers'

describe('mapLeadStatus', () => {
  it('оставляет известные статусы как есть', () => {
    expect(mapLeadStatus('new')).toBe('new')
    expect(mapLeadStatus('done')).toBe('done')
  })

  it('переводит разобранные заявки старой модели в «Обработана»', () => {
    expect(mapLeadStatus('confirmed')).toBe('done')
    expect(mapLeadStatus('declined')).toBe('done')
  })

  it('неизвестный статус считает новой заявкой', () => {
    expect(mapLeadStatus('archived')).toBe('new')
    expect(mapLeadStatus('')).toBe('new')
  })
})
