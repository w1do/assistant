import { describe, expect, it } from 'vitest'

import { ApiError } from '@/shared/api/errors'

import { getScenarioErrorDescription } from './scenario-errors'

describe('getScenarioErrorDescription', () => {
  it('показывает лимит AI-генераций из details', () => {
    const error = new ApiError(409, 'scenario_generation_limit_reached', 'Лимит', {
      limit: 5,
      current: 5,
    })

    expect(getScenarioErrorDescription(error)).toContain('5 AI-генераций в месяц')
  })

  it('показывает лимит нод и лимит сценариев из details', () => {
    expect(
      getScenarioErrorDescription(
        new ApiError(409, 'scenario_nodes_limit_reached', 'Лимит', { limit: 100 }),
      ),
    ).toContain('100 нод')
    expect(
      getScenarioErrorDescription(
        new ApiError(409, 'scenario_limit_reached', 'Лимит', { limit: 10 }),
      ),
    ).toContain('10 сценариев')
  })

  it('объясняет режим только чтения', () => {
    const error = new ApiError(409, 'scenario_read_only', 'Лимит тарифа понижен', null)

    expect(getScenarioErrorDescription(error)).toBe(
      'Сценарий доступен только для чтения: лимит тарифа понижен',
    )
  })

  it('добавляет причину отказа модели к ошибке генерации', () => {
    const error = new ApiError(422, 'scenario_generation_failed', 'Модель не вернула сценарий', {
      attempts: 2,
      reason: 'ответ не является JSON-объектом',
    })

    expect(getScenarioErrorDescription(error)).toContain('Причина: ответ не является JSON-объектом')
  })
})
