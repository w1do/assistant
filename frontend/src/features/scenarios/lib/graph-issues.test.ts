import { describe, expect, it } from 'vitest'

import type { EdgeMode } from '@/entities/scenario'

import {
  DEFAULT_SOURCE_HANDLE,
  TARGET_HANDLE,
  buttonHandleId,
  type BuilderEdge,
  type BuilderGraph,
  type BuilderNode,
  type BuilderNodeData,
} from './builder-graph'
import {
  countIssues,
  hasBlockingIssues,
  issueTargetNodeId,
  mergeServerIssues,
  severityForCode,
  validateBuilderGraph,
} from './graph-issues'

function node(id: string, patch: Partial<BuilderNodeData> = {}): BuilderNode {
  return {
    id,
    type: 'message',
    position: { x: 0, y: 0 },
    data: { text: 'Текст ответа', buttons: [], action: 'none', ...patch },
  }
}

function edge(
  id: string,
  source: string,
  target: string,
  buttonId: string | null = null,
  mode: EdgeMode = 'await_input',
): BuilderEdge {
  return {
    id,
    source,
    target,
    type: 'scenario',
    sourceHandle: buttonId ? buttonHandleId(buttonId) : DEFAULT_SOURCE_HANDLE,
    targetHandle: TARGET_HANDLE,
    data: { mode, intent: null },
  }
}

function validGraph(): BuilderGraph {
  return {
    nodes: [
      node('start', { text: 'Здравствуйте!', buttons: [{ id: 'b1', label: 'Записаться' }] }),
      node('n2', { text: 'Передаю оператору' }),
    ],
    edges: [edge('e1', 'start', 'n2', 'b1')],
    startNodeId: 'start',
    fallbackNodeId: null,
  }
}

function codes(graph: BuilderGraph): string[] {
  return validateBuilderGraph(graph).map((issue) => issue.code)
}

describe('validateBuilderGraph', () => {
  it('не находит проблем в готовом графе', () => {
    expect(validateBuilderGraph(validGraph())).toEqual([])
    expect(hasBlockingIssues(validateBuilderGraph(validGraph()))).toBe(false)
  })

  it('требует стартовую ноду в пустом графе', () => {
    const issues = validateBuilderGraph({
      nodes: [],
      edges: [],
      startNodeId: null,
      fallbackNodeId: null,
    })

    expect(issues).toHaveLength(1)
    expect(issues[0]).toMatchObject({ code: 'missing_start_node', severity: 'blocking' })
    expect(issues[0]?.message).toContain('нет ни одной ноды')
  })

  it('сообщает, что стартовая нода не выбрана или отсутствует', () => {
    expect(codes({ ...validGraph(), startNodeId: null })).toContain('missing_start_node')

    const issues = validateBuilderGraph({ ...validGraph(), startNodeId: 'ghost' })
    expect(issues).toContainEqual(
      expect.objectContaining({
        code: 'start_node_not_found',
        nodeId: 'ghost',
        severity: 'blocking',
      }),
    )
  })

  it('находит пустой текст, кнопку без ветки и недостижимую ноду', () => {
    const graph: BuilderGraph = {
      nodes: [
        node('start', { text: '   ', buttons: [{ id: 'b1', label: 'Цены' }] }),
        node('orphan', { text: 'Недостижимая' }),
      ],
      edges: [],
      startNodeId: 'start',
      fallbackNodeId: null,
    }

    const issues = validateBuilderGraph(graph)
    expect(issues.map((issue) => issue.code)).toEqual(
      expect.arrayContaining(['empty_text', 'button_without_branch', 'unreachable_node']),
    )
    expect(issues.find((issue) => issue.code === 'button_without_branch')).toMatchObject({
      nodeId: 'start',
      severity: 'blocking',
    })
    expect(issues.find((issue) => issue.code === 'unreachable_node')).toMatchObject({
      nodeId: 'orphan',
    })
  })

  it('не требует текст ответа у ноды модуля', () => {
    const graph: BuilderGraph = {
      nodes: [
        node('start', { text: 'Здравствуйте!' }),
        {
          ...node('n2', { text: '' }),
          type: 'booking_slot',
          data: { text: '', buttons: [], action: 'none', serviceId: 'cut' },
        },
      ],
      edges: [edge('e1', 'start', 'n2')],
      startNodeId: 'start',
      fallbackNodeId: null,
    }

    expect(codes(graph)).toEqual([])
  })

  it('находит дубли идентификаторов нод, связей и кнопок', () => {
    const graph: BuilderGraph = {
      nodes: [
        node('start', {
          buttons: [
            { id: 'b1', label: 'Да' },
            { id: 'b1', label: 'Нет' },
          ],
        }),
        node('start'),
      ],
      edges: [edge('e1', 'start', 'start', 'b1'), edge('e1', 'start', 'start', 'b1')],
      startNodeId: 'start',
      fallbackNodeId: null,
    }

    expect(codes(graph)).toEqual(
      expect.arrayContaining(['duplicate_node_id', 'duplicate_edge_id', 'duplicate_button_id']),
    )
  })

  it('находит битые связи и несуществующую fallback-ноду', () => {
    const graph: BuilderGraph = {
      ...validGraph(),
      edges: [...validGraph().edges, edge('e2', 'start', 'ghost')],
      fallbackNodeId: 'ghost',
    }

    const issues = validateBuilderGraph(graph)
    expect(issues).toContainEqual(
      expect.objectContaining({ code: 'broken_edge', edgeId: 'e2', severity: 'blocking' }),
    )
    expect(issues).toContainEqual(
      expect.objectContaining({ code: 'invalid_fallback_node', nodeId: 'ghost' }),
    )
  })

  it('считает повторы подписи и пустые подписи только предупреждениями', () => {
    const graph: BuilderGraph = {
      nodes: [
        node('start', {
          text: 'Здравствуйте!',
          buttons: [
            { id: 'b1', label: 'Услуги' },
            { id: 'b2', label: 'услуги' },
            { id: 'b3', label: '   ' },
          ],
        }),
        node('n2'),
        node('n3'),
      ],
      edges: [edge('e1', 'start', 'n2', 'b1'), edge('e2', 'start', 'n3', 'b2')],
      startNodeId: 'start',
      fallbackNodeId: null,
    }

    const issues = validateBuilderGraph(graph)
    expect(issues.every((issue) => issue.severity === 'warning')).toBe(true)
    expect(issues.map((issue) => issue.code)).toEqual(
      expect.arrayContaining(['duplicate_button_label', 'empty_button_label']),
    )
    expect(hasBlockingIssues(issues)).toBe(false)
    expect(countIssues(issues)).toEqual({ blocking: 0, warning: 2 })
  })
})

describe('severityForCode', () => {
  it('блокирует неизвестные коды на всякий случай', () => {
    expect(severityForCode('empty_text')).toBe('blocking')
    expect(severityForCode('empty_button_label')).toBe('warning')
    expect(severityForCode('server_only_code')).toBe('blocking')
  })
})

describe('mergeServerIssues', () => {
  it('добавляет только то, чего нет в локальном списке', () => {
    const graph = validGraph()
    graph.nodes[0]!.data = { ...graph.nodes[0]!.data, text: '' }
    const local = validateBuilderGraph(graph)
    const merged = mergeServerIssues(local, [
      {
        code: 'empty_text',
        message: 'У ноды «start» пустой текст ответа',
        nodeId: 'start',
        edgeId: null,
      },
      {
        code: 'schema_violation',
        message: 'Схема не прошла проверку',
        nodeId: null,
        edgeId: null,
      },
    ])

    expect(merged.map((issue) => issue.code)).toEqual(['empty_text', 'schema_violation'])
    expect(merged[1]).toMatchObject({ code: 'schema_violation', severity: 'blocking' })
  })

  it('сохраняет предупреждение сервера предупреждением', () => {
    const merged = mergeServerIssues(
      [],
      [
        {
          code: 'duplicate_button_label',
          message: 'Повтор подписи',
          nodeId: 'start',
          edgeId: null,
        },
      ],
    )

    expect(merged[0]?.severity).toBe('warning')
    expect(hasBlockingIssues(merged)).toBe(false)
  })
})

describe('issueTargetNodeId', () => {
  it('ведёт к ноде проблемы или к источнику проблемной связи', () => {
    expect(
      issueTargetNodeId(
        { code: 'empty_text', message: '', nodeId: 'n2', edgeId: null },
        validGraph().edges,
      ),
    ).toBe('n2')

    expect(
      issueTargetNodeId({ code: 'broken_edge', message: '', nodeId: null, edgeId: 'e1' }, [
        edge('e1', 'start', 'ghost'),
      ]),
    ).toBe('start')

    expect(
      issueTargetNodeId(
        { code: 'missing_start_node', message: '', nodeId: null, edgeId: null },
        [],
      ),
    ).toBeNull()
  })
})
