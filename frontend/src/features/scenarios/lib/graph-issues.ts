import type { ValidationIssue } from '@/entities/scenario'

import {
  buttonIdFromHandle,
  isCoreBuilderNodeType,
  type BuilderEdge,
  type BuilderGraph,
  type BuilderNode,
} from './builder-graph'

export type IssueSeverity = 'blocking' | 'warning'

export interface GraphIssue extends ValidationIssue {
  severity: IssueSeverity
}

/**
 * Правила повторяют серверный валидатор графа, чтобы оператор видел проблемы ещё до сохранения.
 * Сервер блокирует публикацию при любой своей проблеме, поэтому все его коды — блокирующие.
 * Предупреждения проверяются только в UI: они не мешают публикации.
 */
const ISSUE_SEVERITIES: Record<string, IssueSeverity> = {
  missing_start_node: 'blocking',
  start_node_not_found: 'blocking',
  duplicate_node_id: 'blocking',
  duplicate_edge_id: 'blocking',
  broken_edge: 'blocking',
  empty_text: 'blocking',
  duplicate_button_id: 'blocking',
  button_without_branch: 'blocking',
  invalid_fallback_node: 'blocking',
  unreachable_node: 'blocking',
  empty_button_label: 'warning',
  duplicate_button_label: 'warning',
}

export function severityForCode(code: string): IssueSeverity {
  return ISSUE_SEVERITIES[code] ?? 'blocking'
}

function createIssue(
  code: string,
  message: string,
  nodeId: string | null = null,
  edgeId: string | null = null,
): GraphIssue {
  return { code, message, nodeId, edgeId, severity: severityForCode(code) }
}

function validateNode(node: BuilderNode, edges: BuilderEdge[]): GraphIssue[] {
  // Ноды модулей проверяет сам модуль: текста ответа и кнопок ядра у них может не быть.
  if (!isCoreBuilderNodeType(node.type)) {
    return []
  }

  const issues: GraphIssue[] = []

  if (!node.data.text.trim()) {
    issues.push(createIssue('empty_text', `У ноды «${node.id}» пустой текст ответа`, node.id))
  }

  const seenIds = new Set<string>()
  const seenLabels = new Set<string>()

  for (const button of node.data.buttons) {
    if (seenIds.has(button.id)) {
      issues.push(
        createIssue(
          'duplicate_button_id',
          `Идентификатор кнопки «${button.id}» повторяется в ноде «${node.id}»`,
          node.id,
        ),
      )
    }
    seenIds.add(button.id)

    const label = button.label.trim()
    if (!label) {
      issues.push(
        createIssue(
          'empty_button_label',
          `Кнопка без подписи в ноде «${node.id}» не сохранится — задайте текст или удалите её`,
          node.id,
        ),
      )
      continue
    }

    const normalizedLabel = label.toLowerCase()
    if (seenLabels.has(normalizedLabel)) {
      issues.push(
        createIssue(
          'duplicate_button_label',
          `В ноде «${node.id}» повторяется подпись кнопки «${label}»`,
          node.id,
        ),
      )
    }
    seenLabels.add(normalizedLabel)

    const hasBranch = edges.some(
      (edge) => edge.source === node.id && buttonIdFromHandle(edge.sourceHandle) === button.id,
    )
    if (!hasBranch) {
      issues.push(
        createIssue(
          'button_without_branch',
          `У кнопки «${label}» ноды «${node.id}» нет исходящей ветки`,
          node.id,
        ),
      )
    }
  }

  return issues
}

function validateMeta(graph: BuilderGraph, known: Set<string>): GraphIssue[] {
  const issues: GraphIssue[] = []

  if (graph.startNodeId === null) {
    issues.push(createIssue('missing_start_node', 'Не выбрана стартовая нода сценария'))
  } else if (!known.has(graph.startNodeId)) {
    issues.push(
      createIssue(
        'start_node_not_found',
        `Стартовая нода «${graph.startNodeId}» отсутствует в графе`,
        graph.startNodeId,
      ),
    )
  }

  if (graph.fallbackNodeId !== null && !known.has(graph.fallbackNodeId)) {
    issues.push(
      createIssue(
        'invalid_fallback_node',
        `Fallback-нода «${graph.fallbackNodeId}» отсутствует в графе`,
        graph.fallbackNodeId,
      ),
    )
  }

  return issues
}

function validateReachability(graph: BuilderGraph, known: Set<string>): GraphIssue[] {
  const startId = graph.startNodeId
  if (startId === null || !known.has(startId)) {
    return []
  }

  const adjacency = new Map<string, Set<string>>()
  for (const nodeId of known) {
    adjacency.set(nodeId, new Set())
  }
  for (const edge of graph.edges) {
    if (known.has(edge.source) && known.has(edge.target)) {
      adjacency.get(edge.source)?.add(edge.target)
    }
  }

  const reachable = new Set([startId])
  const queue = [startId]
  while (queue.length > 0) {
    const current = queue.shift() as string
    for (const target of adjacency.get(current) ?? []) {
      if (!reachable.has(target)) {
        reachable.add(target)
        queue.push(target)
      }
    }
  }

  return graph.nodes
    .filter((node) => !reachable.has(node.id))
    .map((node) =>
      createIssue('unreachable_node', `Нода «${node.id}» недостижима из стартовой`, node.id),
    )
}

/** Проверка графа на холсте тем же набором правил, что и серверный валидатор. */
export function validateBuilderGraph(graph: BuilderGraph): GraphIssue[] {
  if (graph.nodes.length === 0) {
    return [
      createIssue('missing_start_node', 'В сценарии нет ни одной ноды: добавьте стартовую ноду'),
    ]
  }

  const issues: GraphIssue[] = []
  const nodeIds = graph.nodes.map((node) => node.id)
  const known = new Set(nodeIds)

  const seenNodes = new Set<string>()
  for (const nodeId of nodeIds) {
    if (seenNodes.has(nodeId)) {
      issues.push(
        createIssue('duplicate_node_id', `Идентификатор ноды «${nodeId}» повторяется`, nodeId),
      )
    }
    seenNodes.add(nodeId)
  }

  const seenEdges = new Set<string>()
  for (const edge of graph.edges) {
    if (seenEdges.has(edge.id)) {
      issues.push(
        createIssue(
          'duplicate_edge_id',
          `Идентификатор связи «${edge.id}» повторяется`,
          null,
          edge.id,
        ),
      )
    }
    seenEdges.add(edge.id)

    if (!known.has(edge.source) || !known.has(edge.target)) {
      issues.push(
        createIssue(
          'broken_edge',
          `Связь «${edge.id}» ведёт в несуществующую ноду: ${edge.source} → ${edge.target}`,
          null,
          edge.id,
        ),
      )
    }
  }

  for (const node of graph.nodes) {
    issues.push(...validateNode(node, graph.edges))
  }

  issues.push(...validateMeta(graph, known))
  issues.push(...validateReachability(graph, known))

  return issues
}

function issueKey(issue: ValidationIssue): string {
  return `${issue.code}|${issue.nodeId ?? ''}|${issue.edgeId ?? ''}`
}

/**
 * Добавляет к локальным проблемам те, что сервер нашёл у сохранённого графа,
 * но которые локальная проверка не воспроизводит. Дубли отбрасываются.
 */
export function mergeServerIssues(local: GraphIssue[], server: ValidationIssue[]): GraphIssue[] {
  const known = new Set(local.map(issueKey))
  const extra = server
    .filter((issue) => !known.has(issueKey(issue)))
    .map((issue) => ({ ...issue, severity: severityForCode(issue.code) }))

  return [...local, ...extra]
}

function severityOf(issue: ValidationIssue): IssueSeverity {
  const severity = (issue as Partial<GraphIssue>).severity
  return severity ?? severityForCode(issue.code)
}

export function hasBlockingIssues(issues: ValidationIssue[]): boolean {
  return issues.some((issue) => severityOf(issue) === 'blocking')
}

export function countIssues(issues: ValidationIssue[]): { blocking: number; warning: number } {
  return issues.reduce(
    (counts, issue) => {
      if (severityOf(issue) === 'blocking') {
        counts.blocking += 1
      } else {
        counts.warning += 1
      }
      return counts
    },
    { blocking: 0, warning: 0 },
  )
}

/** Нода, к которой ведёт проблема: своя нода или источник проблемной связи. */
export function issueTargetNodeId(issue: ValidationIssue, edges: BuilderEdge[]): string | null {
  if (issue.nodeId) {
    return issue.nodeId
  }
  if (!issue.edgeId) {
    return null
  }

  return edges.find((edge) => edge.id === issue.edgeId)?.source ?? null
}
