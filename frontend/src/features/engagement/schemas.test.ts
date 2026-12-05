import { describe, expect, it } from 'vitest'

import { broadcastSchema, normalizeManualTags } from './schemas'

describe('broadcastSchema', () => {
  it('принимает текст в пределах лимита', () => {
    const result = broadcastSchema.safeParse({ tag: 'vip', text: 'Привет!' })
    expect(result.success).toBe(true)
  })

  it('принимает рассылку по всем пользователям', () => {
    const result = broadcastSchema.safeParse({ tag: null, text: 'Всем привет' })
    expect(result.success).toBe(true)
  })

  it('разрешает ровно 4096 символов', () => {
    const result = broadcastSchema.safeParse({ tag: null, text: 'а'.repeat(4096) })
    expect(result.success).toBe(true)
  })

  it('отклоняет текст длиннее 4096 символов', () => {
    const result = broadcastSchema.safeParse({ tag: null, text: 'а'.repeat(4097) })
    expect(result.success).toBe(false)
  })

  it('отклоняет пустой текст', () => {
    const result = broadcastSchema.safeParse({ tag: null, text: '   ' })
    expect(result.success).toBe(false)
  })
})

describe('normalizeManualTags', () => {
  it('обрезает, приводит к нижнему регистру и убирает дубли', () => {
    expect(normalizeManualTags([' VIP ', 'vip', 'Новый, клиент'])).toEqual([
      'vip',
      'новый',
      'клиент',
    ])
  })

  it('ограничивает тег 32 символами', () => {
    const [tag] = normalizeManualTags(['я'.repeat(50)])
    expect(tag).toHaveLength(32)
  })
})
