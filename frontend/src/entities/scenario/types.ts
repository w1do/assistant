export type ScenarioStatus = 'draft' | 'published'
export type NodeActionKind = 'none' | 'handoff' | 'collect_contact' | 'collect_lead'
export type EdgeMode = 'await_input' | 'continue'

/** Лимиты графа, совпадают с проверками серверной схемы v1. */
export const SCHEMA_VERSION = '1'
export const MAX_NODE_TEXT_LENGTH = 1024
export const MAX_NODE_BUTTONS = 6
export const MAX_BUTTON_LABEL_LENGTH = 64

/** Лимиты триггерных фраз, совпадают с нормализацией сервера. */
export const MIN_TRIGGER_LENGTH = 2
export const MAX_TRIGGER_LENGTH = 64
export const MAX_SCENARIO_TRIGGERS = 30

export interface ScenarioButton {
  id: string
  label: string
}

export interface ScenarioNodeAction {
  kind: NodeActionKind
}

export interface ScenarioNodePosition {
  x: number
  y: number
}

export interface ScenarioNode {
  id: string
  /** Тип ноды: 'message' у нод ядра или тип, зарегистрированный модулем. */
  type: string
  text: string
  buttons: ScenarioButton[]
  action: ScenarioNodeAction
  position: ScenarioNodePosition
  /** Данные ноды модуля: ядро не разбирает их и сохраняет граф как есть. */
  data?: Record<string, unknown> | null
}

export interface ScenarioEdgeCondition {
  buttonId: string | null
  intent: string | null
}

export interface ScenarioEdge {
  id: string
  source: string
  target: string
  mode: EdgeMode
  condition: ScenarioEdgeCondition | null
}

export interface ScenarioMeta {
  schemaVersion: string
  startNodeId: string | null
  fallbackNodeId: string | null
}

export interface ScenarioGraph {
  nodes: ScenarioNode[]
  edges: ScenarioEdge[]
  meta: ScenarioMeta
}

export interface ValidationIssue {
  code: string
  message: string
  nodeId: string | null
  edgeId: string | null
}

export interface Scenario {
  id: string
  workspaceId: string
  name: string
  status: ScenarioStatus
  currentVersion: number
  priority: number
  /** Фразы, по которым бот выбирает сценарий без обращения к модели. */
  triggers: string[]
  /** Тариф понижен: сервер блокирует правку, публикацию и откат версии. */
  isReadOnly: boolean
  createdAt: string
  updatedAt: string
}

export interface ScenarioDetail extends Scenario {
  draftGraph: ScenarioGraph | null
  activeGraph: ScenarioGraph | null
  validation: ValidationIssue[]
}

export interface ScenarioActivation {
  id: string
  workspaceId: string
  assistantId: string
  scenarioId: string
  scenarioName: string
  scenarioStatus: ScenarioStatus
  position: number
  isEnabled: boolean
  createdAt: string
}

/** Заготовка сценария: промпт для AI-генерации и эталонный граф. */
export interface ScenarioTemplate {
  id: string
  title: string
  description: string
  prompt: string
  graph: ScenarioGraph
}

/** Результат AI-генерации: сохранённый черновик и замечания валидатора. */
export interface ScenarioGeneratedDraft {
  scenario: Scenario
  draftGraph: ScenarioGraph
  warnings: ValidationIssue[]
  attempts: number
}

/** Применение черновика к ассистенту: активация без публикации версии. */
export interface ScenarioApplyResult {
  scenario: ScenarioDetail
  activation: ScenarioActivation
}

export const scenarioStatusLabels: Record<ScenarioStatus, string> = {
  draft: 'Черновик',
  published: 'Опубликован',
}

export const nodeActionKinds: readonly NodeActionKind[] = [
  'none',
  'handoff',
  'collect_contact',
  'collect_lead',
]

export const edgeModes: readonly EdgeMode[] = ['await_input', 'continue']

export const nodeActionLabels: Record<NodeActionKind, string> = {
  none: 'Без действия',
  handoff: 'Передать оператору',
  collect_contact: 'Собрать контакт',
  collect_lead: 'Собрать заявку',
}

export const nodeActionDescriptions: Record<NodeActionKind, string> = {
  none: 'После ответа диалог продолжается по связям холста',
  handoff: 'Диалог переходит живому оператору',
  collect_contact: 'Ассистент попросит контакт и сохранит заявку',
  collect_lead: 'Ассистент соберёт заявку и уведомит администраторов бота',
}

export const edgeModeLabels: Record<EdgeMode, string> = {
  await_input: 'Ждать ввод',
  continue: 'Продолжить сразу',
}

export const edgeModeDescriptions: Record<EdgeMode, string> = {
  await_input: 'Нода ждёт ответа: переход по кнопке или по смыслу сообщения',
  continue: 'Следующая нода выполняется сразу, без ответа пользователя',
}
