import { describe, expect, it } from 'vitest'

import { mapAssistant, type AssistantDto } from './mappers'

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
})
