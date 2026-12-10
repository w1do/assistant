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
  const validSettingsValues = {
    ...validWizardValues,
    botToken: '',
    strictMode: true,
    topicScope: 'Бьюти-услуги, запись на процедуры и уход',
    blockedTopics: ['код', 'уязвимости'],
  }

  it('разрешает пустой токен при редактировании', () => {
    const result = assistantSettingsSchema.safeParse(validSettingsValues)
    expect(result.success).toBe(true)
  })

  it('допускает пустые тему и список запрещённых тем', () => {
    const result = assistantSettingsSchema.safeParse({
      ...validSettingsValues,
      topicScope: '',
      blockedTopics: [],
    })
    expect(result.success).toBe(true)
  })

  it('отклоняет тему длиннее 500 символов', () => {
    const result = assistantSettingsSchema.safeParse({
      ...validSettingsValues,
      topicScope: 'а'.repeat(501),
    })
    expect(result.success).toBe(false)
  })

  it('не допускает больше 20 запрещённых тем', () => {
    const result = assistantSettingsSchema.safeParse({
      ...validSettingsValues,
      blockedTopics: Array.from({ length: 21 }, (_, index) => `тема-${index}`),
    })
    expect(result.success).toBe(false)
  })

  it('отклоняет запрещённую тему длиннее 64 символов', () => {
    const result = assistantSettingsSchema.safeParse({
      ...validSettingsValues,
      blockedTopics: ['к'.repeat(65)],
    })
    expect(result.success).toBe(false)
  })

  it('принимает системный промпт до 10000 символов', () => {
    const result = assistantSettingsSchema.safeParse({
      ...validSettingsValues,
      systemPrompt: 'п'.repeat(10000),
    })
    expect(result.success).toBe(true)
  })

  it('отклоняет системный промпт длиннее 10000 символов', () => {
    const result = assistantSettingsSchema.safeParse({
      ...validSettingsValues,
      systemPrompt: 'п'.repeat(10001),
    })
    expect(result.success).toBe(false)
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
