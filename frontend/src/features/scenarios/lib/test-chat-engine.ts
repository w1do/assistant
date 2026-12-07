import type { NodeActionKind, ScenarioButton } from '@/entities/scenario'

import {
  buttonIdFromHandle,
  type BuilderEdge,
  type BuilderGraph,
  type BuilderNode,
} from './builder-graph'

/**
 * Локальный движок тест-чата: прогоняет граф без Telegram и без сервера.
 * Ветвление «по смыслу» здесь — совпадение подстрок и слов, без LLM: интент в
 * реальном диалоге определяет модель, поэтому результат на холсте приблизительный.
 */

export type TestChatSpeaker = 'assistant' | 'user' | 'system'

export interface TestChatMessage {
  id: string
  speaker: TestChatSpeaker
  text: string
  nodeId: string | null
  buttons: ScenarioButton[]
  action: NodeActionKind | null
}

export type TestChatStatus = 'await_input' | 'ended'

export interface TestChatState {
  messages: TestChatMessage[]
  currentNodeId: string | null
  status: TestChatStatus
  sequence: number
}

export const TEST_CHAT_EMPTY_TEXT = 'Текст ответа не задан'
export const TEST_CHAT_END_MESSAGE = 'Ветка завершена: у ноды нет исходящих связей и кнопок.'
export const TEST_CHAT_NO_START_MESSAGE =
  'В сценарии не выбрана стартовая нода — назначьте её на холсте.'
export const TEST_CHAT_CYCLE_MESSAGE =
  'Переходы «Продолжить сразу» зациклились — прогон остановлен.'
export const TEST_CHAT_NO_MATCH_MESSAGE =
  'Подходящей ветки нет: выберите кнопку или переформулируйте сообщение.'
export const TEST_CHAT_SEMANTIC_HINT =
  'Ветвление «по смыслу» в тест-чате без LLM: сообщение сравнивается с подписями кнопок и текстами нод. В Telegram интент определяет модель, поэтому это приближение.'

export function testChatNoEdgeMessage(label: string): string {
  return `У кнопки «${label}» нет исходящей связи — добавьте ветку на холсте.`
}

export function testChatMissingNodeMessage(nodeId: string): string {
  return `Ноды «${nodeId}» нет в графе.`
}

const INITIAL_STATE: TestChatState = {
  messages: [],
  currentNodeId: null,
  status: 'ended',
  sequence: 0,
}

function normalizeText(value: string): string {
  return value
    .toLowerCase()
    .replace(/ё/g, 'е')
    .replace(/[^\p{L}\p{N}]+/gu, ' ')
    .trim()
}

function words(value: string): string[] {
  return normalizeText(value)
    .split(' ')
    .filter((word) => word.length >= 3)
}

function sameStem(left: string, right: string): boolean {
  if (left === right) {
    return true
  }
  return left.length >= 4 && right.length >= 4 && left.slice(0, 4) === right.slice(0, 4)
}

/** 0 — совпадений нет; 100 — точное, 70 — подстрока, до 55 — общие слова. */
export function matchScore(message: string, candidate: string): number {
  const left = normalizeText(message)
  const right = normalizeText(candidate)
  if (!left || !right) {
    return 0
  }
  if (left === right) {
    return 100
  }
  if (left.length >= 3 && right.length >= 3 && (left.includes(right) || right.includes(left))) {
    return 70
  }

  const messageWords = words(message)
  const candidateWords = words(candidate)
  if (messageWords.length === 0 || candidateWords.length === 0) {
    return 0
  }

  const hits = messageWords.filter((word) =>
    candidateWords.some((candidateWord) => sameStem(word, candidateWord)),
  ).length
  return hits === 0 ? 0 : Math.round((hits / messageWords.length) * 55)
}

function nodesById(graph: BuilderGraph): Map<string, BuilderNode> {
  return new Map(graph.nodes.map((node) => [node.id, node]))
}

function outgoingEdges(graph: BuilderGraph, nodeId: string): BuilderEdge[] {
  return graph.edges.filter((edge) => edge.source === nodeId)
}

function autoContinueEdge(graph: BuilderGraph, nodeId: string): BuilderEdge | null {
  return (
    graph.edges.find(
      (edge) =>
        edge.source === nodeId &&
        buttonIdFromHandle(edge.sourceHandle) === null &&
        (edge.data?.mode ?? 'await_input') === 'continue',
    ) ?? null
  )
}

function playableButtons(node: BuilderNode): ScenarioButton[] {
  return node.data.buttons.filter((button) => button.label.trim().length > 0)
}

function appendMessage(state: TestChatState, message: Omit<TestChatMessage, 'id'>): TestChatState {
  const sequence = state.sequence + 1
  return {
    ...state,
    sequence,
    messages: [...state.messages, { ...message, id: `m${sequence}` }],
  }
}

function systemMessage(text: string): Omit<TestChatMessage, 'id'> {
  return { speaker: 'system', text, nodeId: null, buttons: [], action: null }
}

function appendEnded(state: TestChatState, text: string, nodeId: string | null): TestChatState {
  return {
    ...appendMessage(state, systemMessage(text)),
    currentNodeId: nodeId,
    status: 'ended',
  }
}

interface EdgeCandidate {
  edge: BuilderEdge
  score: number
  isButton: boolean
}

function edgeCandidates(
  graph: BuilderGraph,
  nodes: Map<string, BuilderNode>,
  source: BuilderNode,
  message: string,
): EdgeCandidate[] {
  return outgoingEdges(graph, source.id).map((edge) => {
    const buttonId = buttonIdFromHandle(edge.sourceHandle)
    if (buttonId !== null) {
      const label = source.data.buttons.find((button) => button.id === buttonId)?.label.trim() ?? ''
      return { edge, score: matchScore(message, label), isButton: true }
    }

    const target = nodes.get(edge.target)
    const texts = [
      edge.data?.intent ?? '',
      target?.data.text ?? '',
      ...(target?.data.buttons.map((button) => button.label) ?? []),
    ]
    const score = texts.reduce((best, text) => Math.max(best, matchScore(message, text)), 0)
    return { edge, score, isButton: false }
  })
}

function pickEdge(candidates: EdgeCandidate[]): BuilderEdge | null {
  let best: EdgeCandidate | null = null
  for (const candidate of candidates) {
    if (candidate.score <= 0) {
      continue
    }
    const better =
      best === null ||
      candidate.score > best.score ||
      (candidate.score === best.score && candidate.isButton && !best.isButton)
    if (better) {
      best = candidate
    }
  }

  return best?.edge ?? null
}

function enterNode(
  state: TestChatState,
  graph: BuilderGraph,
  nodes: Map<string, BuilderNode>,
  nodeId: string,
  chain: ReadonlySet<string>,
): TestChatState {
  if (chain.has(nodeId)) {
    return appendEnded(state, TEST_CHAT_CYCLE_MESSAGE, nodeId)
  }

  const node = nodes.get(nodeId)
  if (!node) {
    return appendEnded(state, testChatMissingNodeMessage(nodeId), null)
  }

  const buttons = playableButtons(node)
  const next = appendMessage(state, {
    speaker: 'assistant',
    text: node.data.text.trim() || TEST_CHAT_EMPTY_TEXT,
    nodeId,
    buttons,
    action: node.data.action === 'none' ? null : node.data.action,
  })

  const autoEdge = autoContinueEdge(graph, nodeId)
  if (autoEdge) {
    return enterNode(
      { ...next, currentNodeId: nodeId, status: 'await_input' },
      graph,
      nodes,
      autoEdge.target,
      new Set(chain).add(nodeId),
    )
  }

  const edges = outgoingEdges(graph, nodeId)
  if (edges.length === 0 && buttons.length === 0) {
    return appendEnded(next, TEST_CHAT_END_MESSAGE, nodeId)
  }

  return { ...next, currentNodeId: nodeId, status: 'await_input' }
}

/** Прогон с нуля: показывает стартовую ноду и проходит цепочку «Продолжить сразу». */
export function startTestChat(graph: BuilderGraph): TestChatState {
  const nodes = nodesById(graph)
  if (graph.startNodeId === null) {
    return appendEnded({ ...INITIAL_STATE, messages: [] }, TEST_CHAT_NO_START_MESSAGE, null)
  }
  if (!nodes.has(graph.startNodeId)) {
    return appendEnded(
      { ...INITIAL_STATE, messages: [] },
      testChatMissingNodeMessage(graph.startNodeId),
      null,
    )
  }

  return enterNode({ ...INITIAL_STATE, messages: [] }, graph, nodes, graph.startNodeId, new Set())
}

export function resetTestChat(graph: BuilderGraph): TestChatState {
  return startTestChat(graph)
}

/** Нажатие кнопки ноды: переход по связи с condition.button_id. */
export function pressTestChatButton(
  state: TestChatState,
  graph: BuilderGraph,
  buttonId: string,
): TestChatState {
  if (state.status !== 'await_input' || !state.currentNodeId) {
    return state
  }

  const nodes = nodesById(graph)
  const node = nodes.get(state.currentNodeId)
  const button = node?.data.buttons.find((item) => item.id === buttonId)
  if (!node || !button) {
    return state
  }

  const label = button.label.trim() || 'Без подписи'
  const next = appendMessage(state, {
    speaker: 'user',
    text: label,
    nodeId: null,
    buttons: [],
    action: null,
  })

  const edge = outgoingEdges(graph, node.id).find(
    (item) => buttonIdFromHandle(item.sourceHandle) === buttonId,
  )
  if (!edge) {
    return appendMessage(next, systemMessage(testChatNoEdgeMessage(label)))
  }

  return enterNode(next, graph, nodes, edge.target, new Set([node.id]))
}

/** Свободное сообщение: ветка по кнопке, если текст на неё похож, иначе по смыслу. */
export function sendTestChatMessage(
  state: TestChatState,
  graph: BuilderGraph,
  text: string,
): TestChatState {
  const message = text.trim()
  if (!message || state.status !== 'await_input' || !state.currentNodeId) {
    return state
  }

  const nodes = nodesById(graph)
  const node = nodes.get(state.currentNodeId)
  if (!node) {
    return state
  }

  const next = appendMessage(state, {
    speaker: 'user',
    text: message,
    nodeId: null,
    buttons: [],
    action: null,
  })

  if (outgoingEdges(graph, node.id).length === 0) {
    return appendEnded(next, TEST_CHAT_END_MESSAGE, node.id)
  }

  const edge = pickEdge(edgeCandidates(graph, nodes, node, message))
  if (!edge) {
    return appendMessage(next, systemMessage(TEST_CHAT_NO_MATCH_MESSAGE))
  }

  return enterNode(next, graph, nodes, edge.target, new Set([node.id]))
}

export function lastAssistantMessage(state: TestChatState): TestChatMessage | null {
  for (let index = state.messages.length - 1; index >= 0; index -= 1) {
    const message = state.messages[index]
    if (message?.speaker === 'assistant') {
      return message
    }
  }

  return null
}
