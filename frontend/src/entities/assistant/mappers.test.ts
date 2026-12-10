import { describe, expect, it } from 'vitest'

import { mapAssistant, mapGuardEvent, type AssistantDto, type GuardEventDto } from './mappers'

const ASSISTANT_DTO: AssistantDto = {
  id: 'a-1',
  workspace_id: 'w-1',
  name: 'Ассистент',
  avatar_url: null,
  bot_token_masked: null,
  bot_username: null,
  admin_ids: [],
  system_prompt: '',
  tone: 'neutral',
  language: 'ru',
  is_active: false,
  webhook_status: 'none',
  webhook_error: null,
  reactivation_enabled: false,
  reactivation_days: null,
  reactivation_text: null,
  api_enabled: true,
  documents_count: null,
  created_at: '2026-03-01T10:00:00Z',
  updated_at: '2026-03-01T10:00:00Z',
}

describe('mapAssistant', () => {
  it('считает API включённым, если бэкенд не прислал api_enabled', () => {
    const dto: Record<string, unknown> = { ...ASSISTANT_DTO }
    delete dto.api_enabled

    expect(mapAssistant(dto as unknown as AssistantDto).apiEnabled).toBe(true)
  })

  it('включает строгий режим по умолчанию и чистит пустые запрещённые темы', () => {
    const mapped = mapAssistant({
      ...ASSISTANT_DTO,
      strict_mode: undefined,
      topic_scope: undefined,
      blocked_topics: ['код', '  '],
    } as unknown as AssistantDto)

    expect(mapped.strictMode).toBe(true)
    expect(mapped.topicScope).toBeNull()
    expect(mapped.blockedTopics).toEqual(['код'])
  })

  it('разбирает тему и список запрещённых тем из ответа API', () => {
    const mapped = mapAssistant({
      ...ASSISTANT_DTO,
      strict_mode: false,
      topic_scope: 'Бьюти-услуги',
      blocked_topics: ['код', 'уязвимости'],
    })

    expect(mapped.strictMode).toBe(false)
    expect(mapped.topicScope).toBe('Бьюти-услуги')
    expect(mapped.blockedTopics).toEqual(['код', 'уязвимости'])
  })
})

describe('mapGuardEvent', () => {
  it('приводит поля срабатывания к модели панели', () => {
    const dto: GuardEventDto = {
      id: 'g-1',
      kind: 'out',
      reason: 'Код в ответе',
      snippet: '```php',
      created_at: '2026-03-01T10:00:00Z',
    }

    expect(mapGuardEvent(dto)).toEqual({
      id: 'g-1',
      kind: 'out',
      reason: 'Код в ответе',
      snippet: '```php',
      createdAt: '2026-03-01T10:00:00Z',
    })
  })
})
