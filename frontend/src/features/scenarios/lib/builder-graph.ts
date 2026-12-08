import type { Connection, Edge, Node, XYPosition } from '@xyflow/react'
import { MarkerType } from '@xyflow/react'

import type {
  EdgeMode,
  NodeActionKind,
  ScenarioButton,
  ScenarioEdge,
  ScenarioGraph,
  ScenarioNode,
} from '@/entities/scenario'
import {
  MAX_NODE_BUTTONS,
  MAX_NODE_TEXT_LENGTH,
  SCHEMA_VERSION,
  normalizeNodeButtons,
} from '@/entities/scenario'

/** Роли нод ядра: стартовая, обычная и fallback. */
export type CoreBuilderNodeType = 'start' | 'message' | 'fallback'

/** Тип ноды: роль ядра или тип, зарегистрированный модулем. */
export type BuilderNodeType = CoreBuilderNodeType | (string & {})

export type BuilderNodeData = {
  text: string
  buttons: ScenarioButton[]
  action: NodeActionKind
} & Record<string, unknown>

export type BuilderEdgeData = {
  mode: EdgeMode
  intent: string | null
}

export type BuilderNode = Node<BuilderNodeData, BuilderNodeType>
export type BuilderEdge = Edge<BuilderEdgeData, 'scenario'>

export interface BuilderGraph {
  nodes: BuilderNode[]
  edges: BuilderEdge[]
  startNodeId: string | null
  fallbackNodeId: string | null
}

export const DEFAULT_SOURCE_HANDLE = 'out'
export const TARGET_HANDLE = 'in'
const BUTTON_HANDLE_PREFIX = 'button:'
const START_NODE_ID = 'start'
const CORE_NODE_TYPES: readonly CoreBuilderNodeType[] = ['start', 'message', 'fallback']
const CORE_DATA_KEYS = new Set(['text', 'buttons', 'action'])

export const EDGE_COLORS: Record<EdgeMode, string> = {
  await_input: '#a78bfa',
  continue: '#38bdf8',
}

export function buttonHandleId(buttonId: string): string {
  return `${BUTTON_HANDLE_PREFIX}${buttonId}`
}

export function buttonIdFromHandle(handleId: string | null | undefined): string | null {
  if (!handleId || !handleId.startsWith(BUTTON_HANDLE_PREFIX)) {
    return null
  }

  const buttonId = handleId.slice(BUTTON_HANDLE_PREFIX.length)
  return buttonId.length > 0 ? buttonId : null
}

function edgeMarker(mode: EdgeMode): Edge['markerEnd'] {
  return {
    type: MarkerType.ArrowClosed,
    width: 16,
    height: 16,
    color: EDGE_COLORS[mode],
  }
}

function nextId(ids: string[], prefix: string): string {
  const used = new Set(ids)
  let index = 1
  while (used.has(`${prefix}${index}`)) {
    index += 1
  }

  return `${prefix}${index}`
}

function nextNodeId(nodes: BuilderNode[]): string {
  return nextId(
    nodes.map((node) => node.id),
    'n',
  )
}

function nextEdgeId(edges: BuilderEdge[]): string {
  return nextId(
    edges.map((edge) => edge.id),
    'e',
  )
}

function nextButtonId(buttons: ScenarioButton[]): string {
  return nextId(
    buttons.map((button) => button.id),
    'b',
  )
}

function nextNodePosition(nodes: BuilderNode[]): XYPosition {
  const index = nodes.length
  return {
    x: 40 + (index % 3) * 320,
    y: 80 + Math.floor(index / 3) * 240,
  }
}

export function createDefaultBuilderGraph(): BuilderGraph {
  return {
    nodes: [
      {
        id: START_NODE_ID,
        type: 'start',
        position: { x: 40, y: 80 },
        data: { text: '', buttons: [], action: 'none' },
      },
    ],
    edges: [],
    startNodeId: START_NODE_ID,
    fallbackNodeId: null,
  }
}

export function isCoreBuilderNodeType(value: string): value is CoreBuilderNodeType {
  return CORE_NODE_TYPES.includes(value as CoreBuilderNodeType)
}

function nodeTypeFor(node: ScenarioNode, graph: ScenarioGraph): BuilderNodeType {
  if (node.id === graph.meta.startNodeId) {
    return 'start'
  }

  if (node.id === graph.meta.fallbackNodeId) {
    return 'fallback'
  }

  return node.type && node.type.length > 0 ? node.type : 'message'
}

/** Данные ноды модуля: всё, что не относится к полям ядра. */
function moduleNodeData(data: BuilderNodeData): Record<string, unknown> | null {
  const extra: Record<string, unknown> = {}

  for (const [key, value] of Object.entries(data)) {
    if (!CORE_DATA_KEYS.has(key)) {
      extra[key] = value
    }
  }

  return Object.keys(extra).length > 0 ? extra : null
}

/**
 * Роль ноды в графе сценария: стартовая и fallback хранятся в meta графа,
 * остальные ноды сохраняют свой тип как есть.
 */
function serializeNodeType(node: BuilderNode): string {
  return isCoreBuilderNodeType(node.type) ? 'message' : node.type
}

function sourceHandleForEdge(edge: ScenarioEdge, node: ScenarioNode): string {
  const buttonId = edge.condition?.buttonId ?? null
  const hasButton = buttonId !== null && node.buttons.some((button) => button.id === buttonId)
  return hasButton ? buttonHandleId(buttonId) : DEFAULT_SOURCE_HANDLE
}

export function toBuilderGraph(graph: ScenarioGraph | null): BuilderGraph {
  if (!graph || graph.nodes.length === 0) {
    return createDefaultBuilderGraph()
  }

  const nodesById = new Map(graph.nodes.map((node) => [node.id, node]))
  const nodes: BuilderNode[] = graph.nodes.map((node) => ({
    id: node.id,
    type: nodeTypeFor(node, graph),
    position: { x: node.position.x, y: node.position.y },
    data: {
      text: node.text,
      buttons: node.buttons.map((button) => ({ id: button.id, label: button.label })),
      action: node.action.kind,
      ...(node.data ?? {}),
    },
  }))

  const edges: BuilderEdge[] = graph.edges.flatMap((edge) => {
    const source = nodesById.get(edge.source)
    if (!source || !nodesById.has(edge.target)) {
      return []
    }

    return [
      {
        id: edge.id,
        source: edge.source,
        target: edge.target,
        sourceHandle: sourceHandleForEdge(edge, source),
        targetHandle: TARGET_HANDLE,
        type: 'scenario',
        data: { mode: edge.mode, intent: edge.condition?.intent ?? null },
        markerEnd: edgeMarker(edge.mode),
      },
    ]
  })

  return {
    nodes,
    edges,
    startNodeId: graph.meta.startNodeId,
    fallbackNodeId: graph.meta.fallbackNodeId,
  }
}

export function toScenarioGraph(builder: BuilderGraph): ScenarioGraph {
  const buttonsByNode = new Map<string, ScenarioButton[]>()

  const nodes: ScenarioNode[] = builder.nodes.map((node) => {
    const buttons = normalizeNodeButtons(node.data.buttons).slice(0, MAX_NODE_BUTTONS)
    const data = moduleNodeData(node.data)
    buttonsByNode.set(node.id, buttons)

    return {
      id: node.id,
      type: serializeNodeType(node),
      text: node.data.text.slice(0, MAX_NODE_TEXT_LENGTH),
      buttons,
      action: { kind: node.data.action },
      position: { x: Math.round(node.position.x), y: Math.round(node.position.y) },
      ...(data ? { data } : {}),
    }
  })

  const knownNodes = new Set(nodes.map((node) => node.id))
  const edges: ScenarioEdge[] = []

  for (const edge of builder.edges) {
    if (!knownNodes.has(edge.source) || !knownNodes.has(edge.target)) {
      continue
    }

    const buttonId = buttonIdFromHandle(edge.sourceHandle)
    const hasBranch =
      buttonId !== null && (buttonsByNode.get(edge.source) ?? []).some((b) => b.id === buttonId)

    edges.push({
      id: edge.id,
      source: edge.source,
      target: edge.target,
      mode: edge.data?.mode ?? 'await_input',
      condition: hasBranch ? { buttonId, intent: edge.data?.intent ?? null } : null,
    })
  }

  return {
    nodes,
    edges,
    meta: {
      schemaVersion: SCHEMA_VERSION,
      startNodeId: builder.startNodeId,
      fallbackNodeId: builder.fallbackNodeId,
    },
  }
}

export function addBuilderNode(
  builder: BuilderGraph,
  role: BuilderNodeType = 'message',
  data: Record<string, unknown> = {},
): { graph: BuilderGraph; nodeId: string } {
  const nodeId = nextNodeId(builder.nodes)
  const node: BuilderNode = {
    id: nodeId,
    type: role,
    position: nextNodePosition(builder.nodes),
    data: { text: '', buttons: [], action: 'none', ...data },
    selected: true,
  }

  const nodes = [...builder.nodes.map((item) => ({ ...item, selected: false })), node]
  return { graph: applyNodeRole({ ...builder, nodes }, nodeId, role), nodeId }
}

export function applyNodeRole(
  builder: BuilderGraph,
  nodeId: string,
  role: BuilderNodeType,
): BuilderGraph {
  // Смена роли на стартовую или fallback снимает её с прежней ноды того же типа.
  const exclusiveRole: CoreBuilderNodeType | null =
    isCoreBuilderNodeType(role) && role !== 'message' ? role : null
  const nodes = builder.nodes.map((node) => {
    if (node.id === nodeId) {
      return { ...node, type: role }
    }

    if (exclusiveRole !== null && node.type === exclusiveRole) {
      return { ...node, type: 'message' as const }
    }

    return node
  })

  const startNodeId =
    role === 'start' ? nodeId : builder.startNodeId === nodeId ? null : builder.startNodeId
  const fallbackNodeId =
    role === 'fallback' ? nodeId : builder.fallbackNodeId === nodeId ? null : builder.fallbackNodeId

  return { ...builder, nodes, startNodeId, fallbackNodeId }
}

export function updateNodeData(
  builder: BuilderGraph,
  nodeId: string,
  patch: Partial<BuilderNodeData>,
): BuilderGraph {
  return {
    ...builder,
    nodes: builder.nodes.map((node) =>
      node.id === nodeId ? { ...node, data: { ...node.data, ...patch } } : node,
    ),
  }
}

export function addNodeButton(builder: BuilderGraph, nodeId: string): BuilderGraph {
  const node = builder.nodes.find((item) => item.id === nodeId)
  if (!node || node.data.buttons.length >= MAX_NODE_BUTTONS) {
    return builder
  }

  const button: ScenarioButton = { id: nextButtonId(node.data.buttons), label: 'Кнопка' }
  return updateNodeData(builder, nodeId, { buttons: [...node.data.buttons, button] })
}

export function renameNodeButton(
  builder: BuilderGraph,
  nodeId: string,
  buttonId: string,
  label: string,
): BuilderGraph {
  const node = builder.nodes.find((item) => item.id === nodeId)
  if (!node) {
    return builder
  }

  return updateNodeData(builder, nodeId, {
    buttons: node.data.buttons.map((button) =>
      button.id === buttonId ? { ...button, label } : button,
    ),
  })
}

/** Вместе с кнопкой удаляются связи, которые выходили из её ветки. */
export function removeNodeButton(
  builder: BuilderGraph,
  nodeId: string,
  buttonId: string,
): BuilderGraph {
  const node = builder.nodes.find((item) => item.id === nodeId)
  if (!node) {
    return builder
  }

  const handleId = buttonHandleId(buttonId)
  const edges = builder.edges.filter(
    (edge) => !(edge.source === nodeId && edge.sourceHandle === handleId),
  )

  return {
    ...updateNodeData(builder, nodeId, {
      buttons: node.data.buttons.filter((button) => button.id !== buttonId),
    }),
    edges,
  }
}

export function removeNodes(builder: BuilderGraph, nodeIds: string[]): BuilderGraph {
  const removed = new Set(nodeIds)
  if (removed.size === 0) {
    return builder
  }

  return {
    nodes: builder.nodes.filter((node) => !removed.has(node.id)),
    edges: builder.edges.filter((edge) => !removed.has(edge.source) && !removed.has(edge.target)),
    startNodeId:
      builder.startNodeId && removed.has(builder.startNodeId) ? null : builder.startNodeId,
    fallbackNodeId:
      builder.fallbackNodeId && removed.has(builder.fallbackNodeId) ? null : builder.fallbackNodeId,
  }
}

export function removeEdges(builder: BuilderGraph, edgeIds: string[]): BuilderGraph {
  const removed = new Set(edgeIds)
  if (removed.size === 0) {
    return builder
  }

  return { ...builder, edges: builder.edges.filter((edge) => !removed.has(edge.id)) }
}

export function createBuilderEdge(
  connection: Connection,
  existing: BuilderEdge[],
): BuilderEdge | null {
  const { source, target } = connection
  if (!source || !target || source === target) {
    return null
  }

  const buttonId = buttonIdFromHandle(connection.sourceHandle)
  const mode: EdgeMode = 'await_input'

  return {
    id: nextEdgeId(existing),
    source,
    target,
    sourceHandle: buttonId ? buttonHandleId(buttonId) : DEFAULT_SOURCE_HANDLE,
    targetHandle: TARGET_HANDLE,
    type: 'scenario',
    data: { mode, intent: null },
    markerEnd: edgeMarker(mode),
  }
}

function setEdgeMode(edge: BuilderEdge, mode: EdgeMode): BuilderEdge {
  return {
    ...edge,
    data: { mode, intent: edge.data?.intent ?? null },
    markerEnd: edgeMarker(mode),
  }
}

export function updateEdgesMode(
  builder: BuilderGraph,
  edgeId: string,
  mode: EdgeMode,
): BuilderGraph {
  return {
    ...builder,
    edges: builder.edges.map((edge) => (edge.id === edgeId ? setEdgeMode(edge, mode) : edge)),
  }
}
