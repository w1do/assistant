import type {
  EdgeMode,
  NodeActionKind,
  Scenario,
  ScenarioActivation,
  ScenarioApplyResult,
  ScenarioButton,
  ScenarioDetail,
  ScenarioEdge,
  ScenarioEdgeCondition,
  ScenarioGeneratedDraft,
  ScenarioGraph,
  ScenarioNode,
  ScenarioNodePosition,
  ScenarioStatus,
  ScenarioTemplate,
  ValidationIssue,
} from './types'
import {
  MAX_SCENARIO_TRIGGERS,
  MAX_TRIGGER_LENGTH,
  MIN_TRIGGER_LENGTH,
  SCHEMA_VERSION,
} from './types'

export interface ScenarioButtonDto {
  id: string
  label: string
}

export interface ScenarioNodeDto {
  id: string
  type: string
  text: string
  buttons: ScenarioButtonDto[]
  action: { kind: string }
  position: { x: number; y: number }
  data?: Record<string, unknown> | null
}

export interface ScenarioEdgeDto {
  id: string
  source: string
  target: string
  mode: string
  condition: { button_id: string | null; intent: string | null } | null
}

export interface ScenarioMetaDto {
  schema_version: string
  start_node_id: string | null
  fallback_node_id: string | null
}

export interface ScenarioGraphDto {
  nodes: ScenarioNodeDto[]
  edges: ScenarioEdgeDto[]
  meta: ScenarioMetaDto
}

export interface ValidationIssueDto {
  code: string
  message: string
  node_id: string | null
  edge_id: string | null
}

export interface ScenarioDto {
  id: string
  workspace_id: string
  name: string
  status: string
  current_version: number
  priority: number
  triggers?: string[]
  is_read_only?: boolean
  created_at: string
  updated_at: string
}

export interface ScenarioDetailDto extends ScenarioDto {
  draft_graph: ScenarioGraphDto | null
  active_graph: ScenarioGraphDto | null
  validation: ValidationIssueDto[]
}

export interface ScenarioActivationDto {
  id: string
  workspace_id: string
  assistant_id: string
  scenario_id: string
  scenario_name: string
  scenario_status: string
  position: number
  is_enabled: boolean
  created_at: string
}

export interface ScenarioTemplateDto {
  id: string
  title: string
  description: string
  prompt: string
  graph: ScenarioGraphDto
}

export interface ScenarioGeneratedDraftDto {
  scenario: ScenarioDto
  draft_graph: ScenarioGraphDto
  warnings: ValidationIssueDto[]
  attempts: number
}

export interface ScenarioApplyResultDto {
  scenario: ScenarioDetailDto
  activation: ScenarioActivationDto
}

const STATUSES: readonly ScenarioStatus[] = ['draft', 'published']
const ACTION_KINDS: readonly NodeActionKind[] = [
  'none',
  'handoff',
  'collect_contact',
  'collect_lead',
]
const EDGE_MODES: readonly EdgeMode[] = ['await_input', 'continue']

export function mapScenarioStatus(value: string): ScenarioStatus {
  return STATUSES.includes(value as ScenarioStatus) ? (value as ScenarioStatus) : 'draft'
}

export function mapNodeActionKind(value: string): NodeActionKind {
  return ACTION_KINDS.includes(value as NodeActionKind) ? (value as NodeActionKind) : 'none'
}

export function mapEdgeMode(value: string): EdgeMode {
  return EDGE_MODES.includes(value as EdgeMode) ? (value as EdgeMode) : 'await_input'
}

function mapPosition(dto: { x?: number; y?: number } | undefined): ScenarioNodePosition {
  return { x: dto?.x ?? 0, y: dto?.y ?? 0 }
}

export function mapScenarioGraph(dto: ScenarioGraphDto): ScenarioGraph {
  return {
    nodes: (dto.nodes ?? []).map(mapScenarioNode),
    edges: (dto.edges ?? []).map(mapScenarioEdge),
    meta: {
      schemaVersion: dto.meta?.schema_version ?? SCHEMA_VERSION,
      startNodeId: dto.meta?.start_node_id ?? null,
      fallbackNodeId: dto.meta?.fallback_node_id ?? null,
    },
  }
}

function mapScenarioNode(dto: ScenarioNodeDto): ScenarioNode {
  return {
    id: dto.id,
    type: dto.type || 'message',
    text: dto.text ?? '',
    buttons: (dto.buttons ?? []).map((button) => ({ id: button.id, label: button.label })),
    action: { kind: mapNodeActionKind(dto.action?.kind ?? 'none') },
    position: mapPosition(dto.position),
    data: dto.data ?? null,
  }
}

function mapEdgeCondition(
  dto: { button_id: string | null; intent: string | null } | null,
): ScenarioEdgeCondition | null {
  if (!dto) {
    return null
  }

  return { buttonId: dto.button_id ?? null, intent: dto.intent ?? null }
}

function mapScenarioEdge(dto: ScenarioEdgeDto): ScenarioEdge {
  return {
    id: dto.id,
    source: dto.source,
    target: dto.target,
    mode: mapEdgeMode(dto.mode),
    condition: mapEdgeCondition(dto.condition),
  }
}

export function toScenarioGraphDto(graph: ScenarioGraph): ScenarioGraphDto {
  return {
    nodes: graph.nodes.map((node) => ({
      id: node.id,
      type: node.type,
      text: node.text,
      buttons: node.buttons.map((button) => ({ id: button.id, label: button.label })),
      action: { kind: node.action.kind },
      position: { x: node.position.x, y: node.position.y },
      ...(node.data ? { data: node.data } : {}),
    })),
    edges: graph.edges.map((edge) => ({
      id: edge.id,
      source: edge.source,
      target: edge.target,
      mode: edge.mode,
      condition: edge.condition
        ? { button_id: edge.condition.buttonId, intent: edge.condition.intent }
        : null,
    })),
    meta: {
      schema_version: SCHEMA_VERSION,
      start_node_id: graph.meta.startNodeId,
      fallback_node_id: graph.meta.fallbackNodeId,
    },
  }
}

export function mapValidationIssue(dto: ValidationIssueDto): ValidationIssue {
  return {
    code: dto.code,
    message: dto.message,
    nodeId: dto.node_id ?? null,
    edgeId: dto.edge_id ?? null,
  }
}

export function mapScenario(dto: ScenarioDto): Scenario {
  return {
    id: dto.id,
    workspaceId: dto.workspace_id,
    name: dto.name,
    status: mapScenarioStatus(dto.status),
    currentVersion: dto.current_version ?? 0,
    priority: dto.priority ?? 0,
    triggers: [...(dto.triggers ?? [])],
    isReadOnly: dto.is_read_only ?? false,
    createdAt: dto.created_at,
    updatedAt: dto.updated_at,
  }
}

export function mapScenarioDetail(dto: ScenarioDetailDto): ScenarioDetail {
  return {
    ...mapScenario(dto),
    draftGraph: dto.draft_graph ? mapScenarioGraph(dto.draft_graph) : null,
    activeGraph: dto.active_graph ? mapScenarioGraph(dto.active_graph) : null,
    validation: (dto.validation ?? []).map(mapValidationIssue),
  }
}

export function mapScenarioActivation(dto: ScenarioActivationDto): ScenarioActivation {
  return {
    id: dto.id,
    workspaceId: dto.workspace_id,
    assistantId: dto.assistant_id,
    scenarioId: dto.scenario_id,
    scenarioName: dto.scenario_name,
    scenarioStatus: mapScenarioStatus(dto.scenario_status),
    position: dto.position ?? 0,
    isEnabled: dto.is_enabled,
    createdAt: dto.created_at,
  }
}

export function mapScenarioTemplate(dto: ScenarioTemplateDto): ScenarioTemplate {
  return {
    id: dto.id,
    title: dto.title,
    description: dto.description,
    prompt: dto.prompt,
    graph: mapScenarioGraph(dto.graph),
  }
}

export function mapScenarioGeneratedDraft(dto: ScenarioGeneratedDraftDto): ScenarioGeneratedDraft {
  return {
    scenario: mapScenario(dto.scenario),
    draftGraph: mapScenarioGraph(dto.draft_graph),
    warnings: (dto.warnings ?? []).map(mapValidationIssue),
    attempts: dto.attempts ?? 0,
  }
}

export function mapScenarioApplyResult(dto: ScenarioApplyResultDto): ScenarioApplyResult {
  return {
    scenario: mapScenarioDetail(dto.scenario),
    activation: mapScenarioActivation(dto.activation),
  }
}

/** Пустая подпись кнопки не проходит серверную схему — такие кнопки не сохраняются. */
export function normalizeNodeButtons(buttons: ScenarioButton[]): ScenarioButton[] {
  return buttons
    .map((button) => ({ id: button.id, label: button.label.trim() }))
    .filter((button) => button.label.length > 0)
}

/** Фраза-триггер в том виде, в каком её хранит сервер: без пробелов по краям, в нижнем регистре. */
export function normalizeTriggerPhrase(value: string): string {
  return value.trim().toLowerCase()
}

/** Триггеры по правилам сервера: длина 2..64, без повторов, не больше 30 фраз. */
export function normalizeScenarioTriggers(triggers: readonly string[]): string[] {
  const unique: string[] = []

  for (const trigger of triggers) {
    const phrase = normalizeTriggerPhrase(trigger)
    if (phrase.length < MIN_TRIGGER_LENGTH || phrase.length > MAX_TRIGGER_LENGTH) {
      continue
    }
    if (unique.includes(phrase)) {
      continue
    }
    unique.push(phrase)
  }

  return unique.slice(0, MAX_SCENARIO_TRIGGERS)
}
