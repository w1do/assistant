import { MousePointerClick, Plus, Trash2 } from 'lucide-react'

import {
  MAX_BUTTON_LABEL_LENGTH,
  MAX_NODE_BUTTONS,
  MAX_NODE_TEXT_LENGTH,
  edgeModeDescriptions,
  edgeModeLabels,
  edgeModes,
  mapEdgeMode,
  mapNodeActionKind,
  nodeActionDescriptions,
  nodeActionKinds,
  nodeActionLabels,
} from '@/entities/scenario'
import type { ModuleScenarioNode } from '@/modules/registry'
import { Button } from '@/shared/ui/button'
import { EmptyState } from '@/shared/ui/empty-state'
import { FieldHint } from '@/shared/ui/field-hint'
import { Input } from '@/shared/ui/input'
import { Label } from '@/shared/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/shared/ui/select'
import { Textarea } from '@/shared/ui/textarea'

import {
  addNodeButton,
  applyNodeRole,
  buttonIdFromHandle,
  isCoreBuilderNodeType,
  removeEdges,
  removeNodeButton,
  removeNodes,
  renameNodeButton,
  updateEdgesMode,
  updateNodeData,
  type BuilderEdge,
  type BuilderNode,
  type BuilderNodeType,
} from '../lib/builder-graph'
import type { BuilderHistory } from '../lib/use-builder-history'

const ROLE_OPTIONS: { value: BuilderNodeType; label: string }[] = [
  { value: 'start', label: 'Стартовая' },
  { value: 'message', label: 'Обычная' },
  { value: 'fallback', label: 'Fallback' },
]

const ROLE_HINTS: Record<BuilderNodeType, string> = {
  start: 'С этой ноды начинается сценарий, когда сообщение совпало по смыслу',
  message: 'Нода ответа с текстом, кнопками и действием',
  fallback: 'Ответ, когда ни один сценарий не подошёл; иначе отвечает база знаний',
}

function isBuilderNodeType(value: string): value is BuilderNodeType {
  return value === 'start' || value === 'message' || value === 'fallback'
}

interface ScenarioPropertiesPanelProps {
  node: BuilderNode | null
  edge: BuilderEdge | null
  nodes: BuilderNode[]
  canManage: boolean
  readOnly?: boolean
  history: Pick<BuilderHistory, 'commit' | 'patch' | 'remember'>
  /** Ноды модулей проекта: по типу ноды находится её редактор данных. */
  moduleNodes?: readonly ModuleScenarioNode[]
}

function NodeSection({
  node,
  canManage,
  history,
  moduleNodes,
}: {
  node: BuilderNode
  canManage: boolean
  history: Pick<BuilderHistory, 'commit' | 'patch' | 'remember'>
  moduleNodes: readonly ModuleScenarioNode[]
}) {
  const { commit, patch, remember } = history
  const textLength = node.data.text.length
  const ModuleEditor = moduleNodes.find((item) => item.type === node.type)?.editor

  const heading = (
    <div>
      <h2 className="text-sm font-semibold text-foreground">Свойства ноды</h2>
      <p className="mt-1 font-mono text-[11px] text-muted-foreground">{node.id}</p>
    </div>
  )

  const deleteButton = canManage ? (
    <Button
      type="button"
      variant="ghost"
      size="sm"
      className="text-destructive hover:text-destructive"
      onClick={() => commit((graph) => removeNodes(graph, [node.id]))}
    >
      <Trash2 />
      Удалить ноду
    </Button>
  ) : null

  // Ноду модуля редактирует сам модуль: поля ядра к ней не применяются.
  if (!isCoreBuilderNodeType(node.type) && ModuleEditor) {
    return (
      <div className="space-y-5">
        {heading}
        <ModuleEditor
          data={node.data}
          canEdit={canManage}
          onChange={(patchData) => commit((graph) => updateNodeData(graph, node.id, patchData))}
        />
        {deleteButton}
      </div>
    )
  }

  return (
    <div className="space-y-5">
      {heading}

      <div className="space-y-2">
        <Label htmlFor="scenario-node-role">Роль ноды</Label>
        {isCoreBuilderNodeType(node.type) ? (
          <>
            <Select
              value={node.type}
              disabled={!canManage}
              onValueChange={(value) => {
                if (isBuilderNodeType(value)) {
                  commit((graph) => applyNodeRole(graph, node.id, value))
                }
              }}
            >
              <SelectTrigger id="scenario-node-role" className="w-full">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {ROLE_OPTIONS.map((option) => (
                  <SelectItem key={option.value} value={option.value}>
                    {option.label}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <FieldHint className="mt-0">{ROLE_HINTS[node.type]}</FieldHint>
          </>
        ) : (
          <FieldHint className="mt-0">
            Нода модуля «{node.type}»: её данные правятся в самой ноде, роль ядра к ней не
            применяется.
          </FieldHint>
        )}
      </div>

      <div className="space-y-2">
        <Label htmlFor="scenario-node-text">Текст ответа</Label>
        <Textarea
          id="scenario-node-text"
          className="min-h-32"
          value={node.data.text}
          maxLength={MAX_NODE_TEXT_LENGTH}
          disabled={!canManage}
          placeholder="Например: Здравствуйте! Чем можем помочь?"
          aria-describedby="scenario-node-text-counter"
          onFocus={remember}
          onChange={(event) =>
            patch((graph) => updateNodeData(graph, node.id, { text: event.target.value }))
          }
        />
        <p id="scenario-node-text-counter" className="text-right text-[11px] text-muted-foreground">
          {textLength} / {MAX_NODE_TEXT_LENGTH}
        </p>
      </div>

      <div className="space-y-2">
        <Label htmlFor="scenario-node-action">Действие</Label>
        <Select
          value={node.data.action}
          disabled={!canManage}
          onValueChange={(value) =>
            commit((graph) => updateNodeData(graph, node.id, { action: mapNodeActionKind(value) }))
          }
        >
          <SelectTrigger id="scenario-node-action" className="w-full">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {nodeActionKinds.map((kind) => (
              <SelectItem key={kind} value={kind}>
                {nodeActionLabels[kind]}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <FieldHint className="mt-0">{nodeActionDescriptions[node.data.action]}</FieldHint>
      </div>

      <div className="space-y-2">
        <div className="flex items-center justify-between gap-2">
          <Label htmlFor="scenario-node-button-0">Кнопки</Label>
          <span className="text-[11px] text-muted-foreground">
            {node.data.buttons.length} / {MAX_NODE_BUTTONS}
          </span>
        </div>

        {node.data.buttons.length === 0 ? (
          <p className="text-xs text-muted-foreground">
            Кнопок нет. Ассистент ответит текстом и будет ждать сообщение.
          </p>
        ) : (
          <div className="space-y-2">
            {node.data.buttons.map((button, index) => (
              <div key={button.id} className="flex items-center gap-2">
                <Input
                  id={`scenario-node-button-${index}`}
                  aria-label={`Подпись кнопки ${index + 1}`}
                  value={button.label}
                  maxLength={MAX_BUTTON_LABEL_LENGTH}
                  disabled={!canManage}
                  onFocus={remember}
                  onChange={(event) =>
                    patch((graph) =>
                      renameNodeButton(graph, node.id, button.id, event.target.value),
                    )
                  }
                />
                <Button
                  type="button"
                  variant="ghost"
                  size="icon-sm"
                  aria-label={`Удалить кнопку ${index + 1}`}
                  disabled={!canManage}
                  onClick={() => commit((graph) => removeNodeButton(graph, node.id, button.id))}
                >
                  <Trash2 />
                </Button>
              </div>
            ))}
          </div>
        )}

        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={!canManage || node.data.buttons.length >= MAX_NODE_BUTTONS}
          onClick={() => commit((graph) => addNodeButton(graph, node.id))}
        >
          <Plus />
          Добавить кнопку
        </Button>
        <FieldHint className="mt-0">
          У каждой кнопки должна быть своя исходящая связь: потяните от кнопки к следующей ноде.
        </FieldHint>
      </div>

      {deleteButton}
    </div>
  )
}

function EdgeSection({
  edge,
  nodes,
  canManage,
  history,
}: {
  edge: BuilderEdge
  nodes: BuilderNode[]
  canManage: boolean
  history: Pick<BuilderHistory, 'commit'>
}) {
  const sourceNode = nodes.find((node) => node.id === edge.source)
  const buttonId = buttonIdFromHandle(edge.sourceHandle)
  const branchButton = buttonId
    ? sourceNode?.data.buttons.find((button) => button.id === buttonId)
    : undefined
  const mode = edge.data?.mode ?? 'await_input'

  return (
    <div className="space-y-5">
      <div>
        <h2 className="text-sm font-semibold text-foreground">Свойства связи</h2>
        <p className="mt-1 font-mono text-[11px] text-muted-foreground">
          {edge.source} → {edge.target}
        </p>
      </div>

      <div className="space-y-2">
        <Label htmlFor="scenario-edge-mode">Режим перехода</Label>
        <Select
          value={mode}
          disabled={!canManage}
          onValueChange={(value) =>
            history.commit((graph) => updateEdgesMode(graph, edge.id, mapEdgeMode(value)))
          }
        >
          <SelectTrigger id="scenario-edge-mode" className="w-full">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {edgeModes.map((edgeMode) => (
              <SelectItem key={edgeMode} value={edgeMode}>
                {edgeModeLabels[edgeMode]}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <FieldHint className="mt-0">{edgeModeDescriptions[mode]}</FieldHint>
      </div>

      <div className="space-y-1.5 rounded-2xl border border-white/8 bg-white/[0.03] p-3">
        <p className="text-[11px] font-medium tracking-wide text-muted-foreground uppercase">
          Ветвление
        </p>
        <p className="text-xs text-foreground">
          {branchButton
            ? `По кнопке «${branchButton.label.trim() || 'Без подписи'}»`
            : 'По смыслу сообщения'}
        </p>
        <p className="text-[11px] leading-relaxed text-muted-foreground">
          {branchButton
            ? 'Связь выходит из кнопки ноды'
            : 'Связь выходит из нижнего выхода ноды и срабатывает на подходящее сообщение'}
        </p>
      </div>

      {canManage ? (
        <Button
          type="button"
          variant="ghost"
          size="sm"
          className="text-destructive hover:text-destructive"
          onClick={() => history.commit((graph) => removeEdges(graph, [edge.id]))}
        >
          <Trash2 />
          Удалить связь
        </Button>
      ) : null}
    </div>
  )
}

export function ScenarioPropertiesPanel({
  node,
  edge,
  nodes,
  canManage,
  readOnly = false,
  history,
  moduleNodes = [],
}: ScenarioPropertiesPanelProps) {
  return (
    <div className="glass-panel h-full rounded-3xl p-4 lg:overflow-y-auto">
      {node ? (
        <NodeSection
          node={node}
          canManage={canManage}
          history={history}
          moduleNodes={moduleNodes}
        />
      ) : edge ? (
        <EdgeSection edge={edge} nodes={nodes} canManage={canManage} history={history} />
      ) : (
        <EmptyState
          compact
          icon={MousePointerClick}
          title="Выберите элемент"
          description={
            canManage
              ? 'Нажмите на ноду или связь, чтобы изменить текст, кнопки, действие и режим перехода.'
              : 'Нажмите на ноду или связь, чтобы посмотреть её настройки.'
          }
        />
      )}

      {!canManage ? (
        <FieldHint className="mt-4">
          {readOnly
            ? 'Сценарий доступен только для чтения: лимит тарифа понижен, правка элементов недоступна.'
            : 'Роль «Редактор»: конструктор доступен только для просмотра.'}
        </FieldHint>
      ) : null}
    </div>
  )
}
