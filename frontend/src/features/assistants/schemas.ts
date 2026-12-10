import { z } from 'zod'

const BOT_TOKEN_PATTERN = /^\d{6,}:[A-Za-z0-9_-]{20,}$/

/** Лимиты промпта и защиты диалога: те же значения, что в API ассистента. */
export const SYSTEM_PROMPT_MAX_LENGTH = 10000
export const TOPIC_SCOPE_MAX_LENGTH = 500
export const BLOCKED_TOPICS_MAX_COUNT = 20
export const BLOCKED_TOPIC_MAX_LENGTH = 64
export const GUARD_EVENT_SNIPPET_LIMIT = 120

export function isLikelyBotToken(value: string): boolean {
  return BOT_TOKEN_PATTERN.test(value.trim())
}

const nameSchema = z
  .string()
  .trim()
  .min(2, 'Название должно содержать минимум 2 символа')
  .max(80, 'Название слишком длинное')

const botTokenSchema = z
  .string()
  .trim()
  .min(1, 'Введите токен бота')
  .refine(isLikelyBotToken, 'Токен не похож на токен Telegram — проверьте значение у @BotFather')

const adminIdsSchema = z
  .array(z.number().int('ID должен быть целым числом').positive('ID должен быть положительным'))
  .max(20, 'Можно указать не больше 20 администраторов')

const systemPromptSchema = z
  .string()
  .trim()
  .max(
    SYSTEM_PROMPT_MAX_LENGTH,
    `Промпт слишком длинный (максимум ${SYSTEM_PROMPT_MAX_LENGTH} символов)`,
  )

const topicScopeSchema = z
  .string()
  .trim()
  .max(TOPIC_SCOPE_MAX_LENGTH, `Тема слишком длинная (максимум ${TOPIC_SCOPE_MAX_LENGTH} символов)`)

const blockedTopicsSchema = z
  .array(
    z
      .string()
      .trim()
      .min(1, 'Укажите тему')
      .max(BLOCKED_TOPIC_MAX_LENGTH, `Тема длиннее ${BLOCKED_TOPIC_MAX_LENGTH} символов`),
  )
  .max(BLOCKED_TOPICS_MAX_COUNT, `Можно указать не больше ${BLOCKED_TOPICS_MAX_COUNT} тем`)

export const assistantToneSchema = z.enum(['friendly', 'formal', 'neutral', 'playful'])
export const assistantLanguageSchema = z.enum(['ru', 'en', 'auto'])

export const assistantBasicsSchema = z.object({
  name: nameSchema,
})

export const assistantConnectionSchema = z.object({
  botToken: botTokenSchema,
  adminIds: adminIdsSchema,
})

export const assistantPersonalitySchema = z.object({
  systemPrompt: systemPromptSchema,
  tone: assistantToneSchema,
  language: assistantLanguageSchema,
})

export const assistantWizardSchema = assistantBasicsSchema
  .merge(assistantConnectionSchema)
  .merge(assistantPersonalitySchema)

export type AssistantWizardValues = z.infer<typeof assistantWizardSchema>

export const assistantSettingsSchema = z.object({
  name: nameSchema,
  botToken: z
    .string()
    .trim()
    .max(200, 'Токен слишком длинный')
    .refine((value) => value === '' || isLikelyBotToken(value), 'Токен не похож на токен Telegram'),
  adminIds: adminIdsSchema,
  systemPrompt: systemPromptSchema,
  tone: assistantToneSchema,
  language: assistantLanguageSchema,
  strictMode: z.boolean(),
  topicScope: topicScopeSchema,
  blockedTopics: blockedTopicsSchema,
})

export type AssistantSettingsValues = z.infer<typeof assistantSettingsSchema>

export const renameAssistantSchema = z.object({
  name: nameSchema,
})

export type RenameAssistantValues = z.infer<typeof renameAssistantSchema>

export const assistantReactivationSchema = z.object({
  enabled: z.boolean(),
  days: z
    .number({ error: 'Укажите число дней' })
    .int('Количество дней должно быть целым')
    .min(1, 'Минимум 1 день')
    .max(365, 'Максимум 365 дней'),
  text: z
    .string()
    .trim()
    .min(1, 'Введите текст сообщения')
    .max(1000, 'Текст слишком длинный (максимум 1000 символов)'),
})

export type AssistantReactivationValues = z.infer<typeof assistantReactivationSchema>

export const testChatSchema = z.object({
  message: z.string().trim().min(1, 'Введите сообщение').max(4000, 'Сообщение слишком длинное'),
})

export const assistantPromptPresets = [
  {
    id: 'support',
    label: 'Поддержка клиентов',
    prompt:
      'Ты — вежливый ассистент службы поддержки. Отвечай только по информации из базы знаний. Если ответа нет — предложи ближайшую по смыслу информацию и предложи помощь оператора.',
  },
  {
    id: 'sales',
    label: 'Продажи',
    prompt:
      'Ты — консультант по продажам. Помогай выбрать продукт, опираясь на базу знаний, задавай уточняющие вопросы и мягко предлагай оставить заявку.',
  },
  {
    id: 'faq',
    label: 'FAQ',
    prompt:
      'Ты — справочный ассистент. Отвечай коротко и по делу, используя только факты из базы знаний. Структурируй ответ списком, если пунктов несколько.',
  },
  {
    id: 'onboarding',
    label: 'Онбординг',
    prompt:
      'Ты — наставник новых клиентов. Объясняй шаги простыми словами, опираясь на базу знаний, и предлагай следующий шаг после каждого ответа.',
  },
] as const
