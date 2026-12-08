import { describe, expect, it } from 'vitest'

import type { ScenarioGraph } from '@/entities/scenario'

import {
  addNodeButton,
  addBuilderNode,
  applyNodeRole,
  createDefaultBuilderGraph,
  removeNodeButton,
  renameNodeButton,
  toBuilderGraph,
  toScenarioGraph,
} from './builder-graph'

const GRAPH: ScenarioGraph = {
  nodes: [
    {
      id: 'start',
      type: 'message',
      text: 'Здравствуйте! Чем помочь?',
      buttons: [
        { id: 'b1', label: 'Записаться' },
        { id: 'b2', label: 'Цены' },
      ],
      action: { kind: 'none' },
      position: { x: 0, y: 0 },
    },
    {
      id: 'n2',
      type: 'message',
      text: 'Передаю оператору',
      buttons: [],
      action: { kind: 'handoff' },
      position: { x: 320, y: 0 },
    },
    {
      id: 'n3',
      type: 'message',
      text: 'Не нашли ответ — уточните вопрос',
      buttons: [],
      action: { kind: 'none' },
      position: { x: 0, y: 240 },
    },
  ],
  edges: [
    {
      id: 'e1',
      source: 'start',
      target: 'n2',
      mode: 'await_input',
      condition: { buttonId: 'b1', intent: null },
    },
    {
      id: 'e2',
      source: 'start',
      target: 'n3',
      mode: 'continue',
      condition: null,
    },
  ],
  meta: { schemaVersion: '1', startNodeId: 'start', fallbackNodeId: 'n3' },
}

describe('builder graph', () => {
  it('собирает ноды разных ролей из meta графа', () => {
    const builder = toBuilderGraph(GRAPH)

    expect(builder.nodes.map((node) => node.type)).toEqual(['start', 'message', 'fallback'])
    expect(builder.startNodeId).toBe('start')
    expect(builder.fallbackNodeId).toBe('n3')
  })

  it('ведёт связь кнопки из её выхода и сохраняет режим', () => {
    const builder = toBuilderGraph(GRAPH)
    const [buttonEdge, continueEdge] = builder.edges

    expect(buttonEdge.sourceHandle).toBe('button:b1')
    expect(buttonEdge.data?.mode).toBe('await_input')
    expect(continueEdge.sourceHandle).toBe('out')
    expect(continueEdge.data?.mode).toBe('continue')
  })

  it('сохраняет граф без потерь и всегда пишет тип message', () => {
    const graph = toScenarioGraph(toBuilderGraph(GRAPH))

    expect(graph).toEqual(GRAPH)
    expect(graph.nodes.every((node) => node.type === 'message')).toBe(true)
  })

  it('создаёт стартовую ноду для нового сценария', () => {
    const builder = toBuilderGraph(null)

    expect(builder.nodes).toHaveLength(1)
    expect(builder.nodes[0]?.type).toBe('start')
    expect(builder.startNodeId).toBe(builder.nodes[0]?.id)
  })

  it('удаляет ветку вместе с кнопкой', () => {
    const builder = removeNodeButton(toBuilderGraph(GRAPH), 'start', 'b1')

    expect(builder.edges.map((edge) => edge.id)).toEqual(['e2'])
    expect(toScenarioGraph(builder).nodes[0]?.buttons.map((button) => button.id)).toEqual(['b2'])
  })

  it('оставляет стартовую ноду единственной при смене роли', () => {
    const builder = applyNodeRole(toBuilderGraph(GRAPH), 'n2', 'start')

    expect(builder.startNodeId).toBe('n2')
    expect(builder.nodes.find((node) => node.id === 'start')?.type).toBe('message')
    expect(builder.nodes.find((node) => node.id === 'n2')?.type).toBe('start')
  })

  it('добавляет кнопку с подписью по умолчанию и не сохраняет пустую', () => {
    const withButton = addNodeButton(toBuilderGraph(GRAPH), 'n2')
    expect(withButton.nodes[1]?.data.buttons[0]?.label).toBe('Кнопка')

    const buttonId = withButton.nodes[1]?.data.buttons[0]?.id ?? ''
    const emptyLabel = renameNodeButton(withButton, 'n2', buttonId, '   ')

    expect(toScenarioGraph(emptyLabel).nodes[1]?.buttons).toHaveLength(0)
  })

  it('сохраняет ноду модуля с произвольным типом и данными без потерь', () => {
    const builder = addBuilderNode(createDefaultBuilderGraph(), 'booking_slot', {
      serviceId: 'haircut',
      slotStepMinutes: 30,
    }).graph

    const graph = toScenarioGraph(builder)
    const moduleNode = graph.nodes.find((node) => node.type === 'booking_slot')

    expect(moduleNode).toBeDefined()
    expect(moduleNode?.data).toEqual({ serviceId: 'haircut', slotStepMinutes: 30 })

    const restored = toBuilderGraph(graph).nodes.find((node) => node.id === moduleNode?.id)

    expect(restored?.type).toBe('booking_slot')
    expect(restored?.data).toMatchObject({ serviceId: 'haircut', slotStepMinutes: 30 })
    expect(restored?.data.text).toBe('')
  })
})
