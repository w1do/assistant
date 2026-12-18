import type { ApiErrorBody } from './types'

const CODE_MESSAGES: Record<string, string> = {
  invalid_credentials: 'Неверный email или пароль',
  email_already_registered: 'Пользователь с таким email уже зарегистрирован',
  email_taken: 'Пользователь с таким email уже зарегистрирован',
  forbidden: 'Недостаточно прав для этого действия',
  not_found: 'Запись не найдена',
  unauthorized: 'Сессия истекла. Войдите снова',
  validation_error: 'Проверьте заполнение полей',
  invite_not_found: 'Приглашение не найдено или уже недействительно',
  invite_expired: 'Срок действия приглашения истёк',
  invite_already_accepted: 'Приглашение уже принято',
  invite_revoked: 'Приглашение отозвано',
  invalid_confirmation_token: 'Ссылка подтверждения недействительна или устарела',
  email_already_confirmed: 'Email уже подтверждён',
  email_not_confirmed: 'Подтвердите email, чтобы продолжить',
  invalid_bot_token: 'Telegram не принял токен. Проверьте токен у @BotFather',
  unsupported_file: 'Формат файла не поддерживается: нужны PDF, DOCX, TXT, MD, CSV или HTML',
  file_too_large: 'Файл больше 20 МБ',
  documents_limit_reached: 'Достигнут лимит 20 документов на ассистента',
  file_corrupted: 'Не удалось прочитать файл — он повреждён',
  broadcast_rate_limited: 'Рассылка уже запускалась меньше часа назад. Попробуйте позже',
  scenario_invalid: 'Сценарий не прошёл валидацию графа',
  scenario_not_published: 'Активировать можно только опубликованный сценарий',
  scenario_read_only: 'Сценарий доступен только для чтения: лимит тарифа понижен',
  scenario_limit_reached: 'Достигнут лимит сценариев по тарифу',
  scenario_nodes_limit_reached: 'В сценарии больше нод, чем позволяет тариф',
  scenario_generation_limit_reached: 'Достигнут лимит AI-генераций сценариев в этом месяце',
  scenario_generation_failed: 'Модель не вернула сценарий по схеме. Переформулируйте промпт',
  module_not_found: 'Модуль не найден в каталоге платформы',
  module_access_denied: 'Нет доступа к репозиторию модулей: проверьте MODULES_GITLAB_TOKEN',
  module_source_unavailable:
    'Репозиторий модулей недоступен: проверьте адрес GitLab и сеть платформы',
  module_incompatible: 'Версия модуля несовместима с текущей версией платформы',
  module_not_installed: 'Модуль не установлен на проект',
  module_disabled: 'Модуль выключен у ассистента',
  slot_unavailable: 'Слот уже занят — выберите другое время',
  slot_conflict: 'На это время уже есть слот. Обновите календарь и попробуйте снова',
  slot_not_free: 'Слот нельзя изменить: он не свободен. Обновите календарь',
  invalid_status: 'Статус заявки уже изменился — обновите карточку',
  activation_order_mismatch: 'Список сценариев изменился. Обновите страницу и повторите',
  rate_limited: 'Слишком много запросов. Подождите немного и попробуйте снова',
  insufficient_funds: 'На балансе аккаунта недостаточно средств — пополните баланс',
  promo_code_invalid: 'Промокод недействителен или отключён',
  promo_code_expired: 'Срок действия промокода истёк',
  promo_code_exhausted: 'Лимит погашений промокода исчерпан',
  promo_code_already_used: 'Этот промокод уже применён к аккаунту',
  conflict: 'Действие конфликтует с текущим состоянием — обновите данные и повторите',
  bad_request: 'Сервер отклонил запрос: проверьте введённые данные',
  validation_failed: 'Проверьте заполнение полей',
}

export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly details: unknown | null
  readonly traceId: string | null

  constructor(
    status: number,
    code: string,
    message: string,
    details: unknown | null = null,
    traceId: string | null = null,
  ) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.details = details
    this.traceId = traceId
  }
}

export function isApiError(error: unknown): error is ApiError {
  return error instanceof ApiError
}

export function getErrorMessage(
  error: unknown,
  fallback = 'Не удалось выполнить действие. Попробуйте ещё раз',
): string {
  if (isApiError(error)) {
    return CODE_MESSAGES[error.code] ?? error.message ?? fallback
  }

  if (error instanceof TypeError) {
    return 'Сервер не отвечает. Проверьте подключение и попробуйте ещё раз'
  }

  return fallback
}

export function isUnauthorizedError(error: unknown): boolean {
  return isApiError(error) && (error.status === 401 || error.code === 'unauthorized')
}

export function createApiError(
  status: number,
  payload: unknown,
  fallbackTraceId: string | null = null,
): ApiError {
  const body = payload as Partial<ApiErrorBody> | null
  const error = body?.error
  const traceId =
    typeof body?.trace_id === 'string' && body.trace_id.trim().length > 0
      ? body.trace_id
      : fallbackTraceId

  if (error && typeof error.code === 'string' && typeof error.message === 'string') {
    return new ApiError(status, error.code, error.message, error.details ?? null, traceId)
  }

  return new ApiError(status, 'internal', 'Сервер вернул неожиданный ответ', null, traceId)
}
