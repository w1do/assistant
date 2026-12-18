import type { ApiKeyScope } from '@/entities/api-key'

export const API_KEY_SCOPE_LABELS: Record<ApiKeyScope, string> = {
  query: 'Запросы к ассистенту',
  tasks: 'Создание задач',
  task_status: 'Статус задач',
  modules: 'Модули',
}

export const API_KEY_SCOPE_HINTS: Record<ApiKeyScope, string> = {
  query: 'POST /assistant/query — синхронный ответ ассистента',
  tasks: 'POST /assistant/tasks — постановка асинхронной задачи',
  task_status: 'GET /assistant/tasks/{task_id} — статус и результат задачи',
  modules: 'Публичные маршруты модулей, например «Записи»',
}
