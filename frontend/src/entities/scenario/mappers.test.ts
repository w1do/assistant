import { describe, expect, it } from 'vitest'

import {
  mapScenario,
  mapScenarioApplyResult,
  mapScenarioGeneratedDraft,
  mapScenarioTemplate,
  type ScenarioApplyResultDto,
  type ScenarioDto,
  type ScenarioGeneratedDraftDto,
  type ScenarioTemplateDto,
} from './mappers'

const SCENARIO_DTO: ScenarioDto = {
  id: 's1',
  workspace_id: 'w1',
  name: 'Запись в автосервис',
  status: 'draft',
  current_version: 0,
  priority: 0,
  is_read_only: false,
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
}

const GRAPH_DTO = {
  nodes: [
    {
      id: 'start',
      type: 'message',
      text: 'Здравствуйте! Записать на ТО?',
      buttons: [{ id: 'b1', label: 'Записаться' }],
      action: { kind: 'handoff' },
      position: { x: 10, y: 20 },
    },
  ],
  edges: [
    {
      id: 'e1',
      source: 'start',
      target: 'start',
      mode: 'await_input',
      condition: { button_id: 'b1', intent: null },
    },
  ],
  meta: { schema_version: '1', start_node_id: 'start', fallback_node_id: null },
}

describe('мапперы сценариев', () => {
  it('разбирает ответ AI-генерации: черновик, граф, предупреждения и попытки', () => {
    const dto: ScenarioGeneratedDraftDto = {
      scenario: { ...SCENARIO_DTO, is_read_only: true },
      draft_graph: GRAPH_DTO,
      warnings: [
        {
          code: 'empty_text',
          message: 'У ноды «start» пустой текст ответа',
          node_id: 'start',
          edge_id: null,
        },
      ],
      attempts: 2,
    }

    const result = mapScenarioGeneratedDraft(dto)

    expect(result.scenario).toMatchObject({
      id: 's1',
      name: 'Запись в автосервис',
      isReadOnly: true,
    })
    expect(result.draftGraph.nodes[0]).toMatchObject({
      id: 'start',
      text: 'Здравствуйте! Записать на ТО?',
      buttons: [{ id: 'b1', label: 'Записаться' }],
      action: { kind: 'handoff' },
      position: { x: 10, y: 20 },
    })
    expect(result.draftGraph.edges[0]).toMatchObject({
      id: 'e1',
      mode: 'await_input',
      condition: { buttonId: 'b1', intent: null },
    })
    expect(result.draftGraph.meta.startNodeId).toBe('start')
    expect(result.warnings).toEqual([
      {
        code: 'empty_text',
        message: 'У ноды «start» пустой текст ответа',
        nodeId: 'start',
        edgeId: null,
      },
    ])
    expect(result.attempts).toBe(2)
  })

  it('по умолчанию считает сценарий редактируемым', () => {
    expect(mapScenario({ ...SCENARIO_DTO, is_read_only: undefined })).toMatchObject({
      isReadOnly: false,
    })
    expect(mapScenario({ ...SCENARIO_DTO, is_read_only: true }).isReadOnly).toBe(true)
  })

  it('маппит заготовку с промптом и эталонным графом', () => {
    const dto: ScenarioTemplateDto = {
      id: 'greeting',
      title: 'Приветствие',
      description: 'Знакомство и кнопки',
      prompt: 'Поздоровайся и предложи кнопки',
      graph: GRAPH_DTO,
    }

    const template = mapScenarioTemplate(dto)

    expect(template).toMatchObject({
      id: 'greeting',
      title: 'Приветствие',
      prompt: 'Поздоровайся и предложи кнопки',
    })
    expect(template.graph.nodes).toHaveLength(1)
  })

  it('разбирает результат применения черновика к ассистенту', () => {
    const dto: ScenarioApplyResultDto = {
      scenario: {
        ...SCENARIO_DTO,
        draft_graph: GRAPH_DTO,
        active_graph: null,
        validation: [],
      },
      activation: {
        id: 'a1',
        workspace_id: 'w1',
        assistant_id: 'as1',
        scenario_id: 's1',
        scenario_name: 'Запись в автосервис',
        scenario_status: 'draft',
        position: 0,
        is_enabled: true,
        created_at: '2026-01-01T00:00:00Z',
      },
    }

    const result = mapScenarioApplyResult(dto)

    expect(result.scenario.draftGraph?.nodes[0].id).toBe('start')
    expect(result.activation).toMatchObject({
      assistantId: 'as1',
      scenarioId: 's1',
      isEnabled: true,
    })
  })
})
