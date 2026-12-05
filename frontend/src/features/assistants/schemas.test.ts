import { describe, expect, it } from 'vitest'

import {
  assistantReactivationSchema,
  assistantSettingsSchema,
  assistantWizardSchema,
} from './schemas'

const validWizardValues = {
  name: 'Поддержка клиентов',
  botToken: '123456789:AAH-abcdefghijklmnopqrstuvwxyz12345',
  adminIds: [123456789],
  systemPrompt: 'Отвечай по базе знаний',
  tone: 'friendly' as const,
  language: 'ru' as const,
}

describe('assistantWizardSchema', () => {
  it('принимает корректные данные', () => {
    expect(assistantWizardSchema.safeParse(validWizardValues).success).toBe(true)
  })

  it('требует название не короче 2 символов', () => {
    const result = assistantWizardSchema.safeParse({ ...validWizardValues, name: 'Я' })
    expect(result.success).toBe(false)
  })

  it('отклоняет токен неверного формата', () => {
    const result = assistantWizardSchema.safeParse({
      ...validWizardValues,
      botToken: 'not-a-token',
    })
    expect(result.success).toBe(false)
  })

  it('отклоняет отрицательные ID администраторов', () => {
    const result = assistantWizardSchema.safeParse({
      ...validWizardValues,
      adminIds: [-1],
    })
    expect(result.success).toBe(false)
  })

  it('не допускает больше 20 администраторов', () => {
    const result = assistantWizardSchema.safeParse({
      ...validWizardValues,
      adminIds: Array.from({ length: 21 }, (_, index) => index + 1),
    })
    expect(result.success).toBe(false)
  })
})

describe('assistantSettingsSchema', () => {
  it('разрешает пустой токен при редактировании', () => {
    const result = assistantSettingsSchema.safeParse({
      ...validWizardValues,
      botToken: '',
    })
    expect(result.success).toBe(true)
  })
})

describe('assistantReactivationSchema', () => {
  it('требует минимум 1 день', () => {
    const result = assistantReactivationSchema.safeParse({
      enabled: true,
      days: 0,
      text: 'Продолжим диалог?',
    })
    expect(result.success).toBe(false)
  })

  it('требует текст сообщения', () => {
    const result = assistantReactivationSchema.safeParse({
      enabled: true,
      days: 14,
      text: '   ',
    })
    expect(result.success).toBe(false)
  })
})
