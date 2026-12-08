import '@xyflow/react/dist/style.css'

import {
  Background,
  BackgroundVariant,
  ConnectionLineType,
  Controls,
  MiniMap,
  ReactFlow,
  type Connection,
  type EdgeChangeset,
  type NodeTypes,
  type NodeChangeset,
  type ReactFlowInstance,
} from '@xyflow/react'
import {
  LifeBuoy,
  Loader2,
  Lock,
  MessageSquare,
  MessagesSquare,
  Play,
  Plus,
  Puzzle,
  Redo2,
  Save,
  Trash2,
  Undo2,
  Upload,
} from 'lucide-react'
import type { LucideIcon } from 'lucide-react'
import { useReducedMotion } from 'motion/react'
import { useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { toast } from 'sonner'

import type { ScenarioDetail } from '@/entities/scenario'
import type { ModuleScenarioNode } from '@/modules/registry'
import { cn } from '@/shared/lib/cn'
import { pluralize } from '@/shared/lib/format'
import { Badge } from '@/shared/ui/badge'
import { Button } from '@/shared/ui/button'
import { ConfirmDialog } from '@/shared/ui/confirm-dialog'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/shared/ui/dropdown-menu'
import { FieldHint } from '@/shared/ui/field-hint'
import { Separator } from '@/shared/ui/separator'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/shared/ui/tooltip'

import { useDeleteScenario, usePublishScenario, useSaveScenarioGraph } from '../hooks'
import {
  EDGE_COLORS,
  addBuilderNode,
  createBuilderEdge,
  removeEdges,
  removeNodes,
  toBuilderGraph,
  toScenarioGraph,
  type BuilderEdge,
  type BuilderNode,
  type CoreBuilderNodeType,
} from '../lib/builder-graph'
import {
  countIssues,
  issueTargetNodeId,
  mergeServerIssues,
  validateBuilderGraph,
  type GraphIssue,
} from '../lib/graph-issues'
import { extractValidationIssues, summarizeIssues } from '../lib/publish-issues'
import { getScenarioErrorDescription } from '../lib/scenario-errors'
import { useBuilderHistory } from '../lib/use-builder-history'
import { ScenarioEdge } from './scenario-edge'
import { ScenarioNode } from './scenario-node'
import { ScenarioPropertiesPanel } from './scenario-properties-panel'
import { ScenarioTestChat } from './scenario-test-chat'
import { ScenarioTriggersEditor } from './scenario-triggers-editor'
import { ScenarioValidationPanel } from './scenario-validation-panel'

const edgeTypes = { scenario: ScenarioEdge }

const CORE_NODE_PALETTE: {
  role: CoreBuilderNodeType
  label: string
  description: string
  icon: LucideIcon
}[] = [
  {
    role: 'message',
    label: 'Нода ответа',
    description: 'Текст ответа, кнопки и действие',
    icon: MessageSquare,
  },
  {
    role: 'start',
    label: 'Стартовая нода',
    description: 'С неё начинается сценарий',
    icon: Play,
  },
  {
    role: 'fallback',
    label: 'Fallback-нода',
    description: 'Ответ, когда сценарий не подошёл',
    icon: LifeBuoy,
  },
]

/** Размеры ноды до того, как React Flow её измерил (w-64 и примерная высота). */
const NODE_WIDTH_FALLBACK = 256
const NODE_HEIGHT_FALLBACK = 160

interface ScenarioCanvasProps {
  workspaceId: string
  scenario: ScenarioDetail
  canManage: boolean
  /** Ноды модулей, доступные в этом проекте. */
  moduleNodes?: ModuleScenarioNode[]
}

function miniMapColor(type: string | undefined): string {
  if (type === 'start') {
    return '#a78bfa'
  }
  if (type === 'fallback') {
    return '#e0b341'
  }
  return '#7c8cb0'
}

export function ScenarioCanvas({
  workspaceId,
  scenario,
  canManage,
  moduleNodes = [],
}: ScenarioCanvasProps) {
  const navigate = useNavigate()
  const [initialGraph] = useState(() => toBuilderGraph(scenario.draftGraph ?? scenario.activeGraph))
  const {
    graph,
    dirty,
    canUndo,
    canRedo,
    commit,
    patch,
    sync,
    remember,
    touch,
    markSaved,
    undo,
    redo,
  } = useBuilderHistory(initialGraph)
  const saveMutation = useSaveScenarioGraph(workspaceId, scenario.id)
  const publishMutation = usePublishScenario(workspaceId, scenario.id)
  const deleteMutation = useDeleteScenario(workspaceId)
  const reduceMotion = useReducedMotion()
  const [flowInstance, setFlowInstance] = useState<ReactFlowInstance<
    BuilderNode,
    BuilderEdge
  > | null>(null)
  const [chatOpen, setChatOpen] = useState(false)
  const [deleteOpen, setDeleteOpen] = useState(false)
  const canEdit = canManage && !scenario.isReadOnly

  const nodeTypes = useMemo(() => {
    const types: NodeTypes = { start: ScenarioNode, message: ScenarioNode, fallback: ScenarioNode }

    for (const node of moduleNodes) {
      types[node.type] = node.component
    }

    return types
  }, [moduleNodes])

  const selectedNodes = graph.nodes.filter((node) => node.selected)
  const selectedEdges = graph.edges.filter((edge) => edge.selected)
  const selectedNode = selectedNodes.length === 1 ? selectedNodes[0] : null
  const selectedEdge = !selectedNode && selectedEdges.length === 1 ? selectedEdges[0] : null

  /**
   * Пока есть несохранённые правки, проверяется живой граф. После сохранения к нему
   * добавляются замечания сервера, которые локальная проверка не воспроизводит.
   */
  const issues = useMemo(() => {
    const local = validateBuilderGraph(graph)
    return dirty ? local : mergeServerIssues(local, scenario.validation)
  }, [graph, dirty, scenario.validation])
  const { blocking: blockingCount } = countIssues(issues)

  const handleNodesChange = (changes: NodeChangeset<BuilderNode>) => {
    sync((current) => ({ ...current, nodes: changes.applyTo(current.nodes) }))
  }

  const handleEdgesChange = (changes: EdgeChangeset<BuilderEdge>) => {
    sync((current) => ({ ...current, edges: changes.applyTo(current.edges) }))
  }

  const handleConnect = (connection: Connection) => {
    commit((current) => {
      const edge = createBuilderEdge(connection, current.edges)
      return edge ? { ...current, edges: [...current.edges, edge] } : current
    })
  }

  const handleAddNode = (
    role: CoreBuilderNodeType | string = 'message',
    data?: Record<string, unknown>,
  ) => {
    if (!canEdit) {
      return
    }
    commit((current) => addBuilderNode(current, role, data).graph)
  }

  const handleNavigate = (issue: GraphIssue) => {
    const nodeId = issueTargetNodeId(issue, graph.edges)
    if (!nodeId) {
      return
    }

    const node = graph.nodes.find((item) => item.id === nodeId)
    if (!node) {
      return
    }

    sync((current) => ({
      ...current,
      nodes: current.nodes.map((item) => ({ ...item, selected: item.id === nodeId })),
      edges: current.edges.map((item) => ({ ...item, selected: false })),
    }))

    const width = node.measured?.width ?? NODE_WIDTH_FALLBACK
    const height = node.measured?.height ?? NODE_HEIGHT_FALLBACK
    flowInstance?.setCenter(node.position.x + width / 2, node.position.y + height / 2, {
      zoom: 1.15,
      duration: reduceMotion ? 0 : 300,
    })
  }

  const saveDraft = async () => {
    const saved = await saveMutation.mutateAsync(toScenarioGraph(graph))
    markSaved()
    return saved
  }

  const handleSave = async () => {
    try {
      await saveDraft()
      toast.success('Черновик сохранён')
    } catch (error) {
      toast.error('Не удалось сохранить черновик', {
        description: getScenarioErrorDescription(error),
      })
    }
  }

  const handlePublish = async () => {
    try {
      if (dirty) {
        await saveDraft()
      }
      const published = await publishMutation.mutateAsync()
      toast.success('Сценарий опубликован', {
        description: `Версия ${published.currentVersion}`,
      })
    } catch (error) {
      const issues = extractValidationIssues(error)
      if (issues.length > 0) {
        toast.error('Публикация отклонена валидатором', {
          description: summarizeIssues(issues),
        })
        return
      }

      toast.error('Не удалось опубликовать сценарий', {
        description: getScenarioErrorDescription(error),
      })
    }
  }

  const handleDelete = async () => {
    try {
      await deleteMutation.mutateAsync(scenario.id)
      toast.success('Сценарий удалён', { description: scenario.name })
      setDeleteOpen(false)
      navigate(`/workspaces/${workspaceId}?tab=scenarios`)
    } catch (error) {
      toast.error('Не удалось удалить сценарий', {
        description: getScenarioErrorDescription(error),
      })
    }
  }

  useEffect(() => {
    if (!canEdit) {
      return
    }

    const handleKeyDown = (event: KeyboardEvent) => {
      const target = event.target
      const inEditableField =
        target instanceof HTMLElement &&
        target.closest('input, textarea, select, [contenteditable="true"]')

      const withModifier = event.metaKey || event.ctrlKey
      if (withModifier && event.key.toLowerCase() === 'z') {
        event.preventDefault()
        if (event.shiftKey) {
          redo()
        } else {
          undo()
        }
        return
      }

      if (withModifier && event.key.toLowerCase() === 'y') {
        event.preventDefault()
        redo()
        return
      }

      if (inEditableField) {
        return
      }

      if (event.key === 'Delete' || event.key === 'Backspace') {
        const nodeIds = graph.nodes.filter((node) => node.selected).map((node) => node.id)
        const edgeIds = graph.edges.filter((edge) => edge.selected).map((edge) => edge.id)
        if (nodeIds.length === 0 && edgeIds.length === 0) {
          return
        }

        event.preventDefault()
        commit((current) => removeEdges(removeNodes(current, nodeIds), edgeIds))
      }
    }

    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [canEdit, commit, graph.nodes, graph.edges, redo, undo])

  const isSaving = saveMutation.isPending || publishMutation.isPending
  const isPublishBlocked = blockingCount > 0
  const saveDisabled = isSaving || !dirty || scenario.isReadOnly
  const publishDisabled = isSaving || isPublishBlocked || scenario.isReadOnly

  return (
    <div className="flex flex-col gap-3 lg:min-h-0 lg:flex-1">
      <div className="glass-panel flex shrink-0 flex-wrap items-center justify-between gap-2 rounded-2xl p-2.5">
        <div className="flex flex-wrap items-center gap-1.5">
          {canEdit ? (
            <>
              <DropdownMenu>
                <DropdownMenuTrigger asChild>
                  <Button type="button" size="sm" variant="outline">
                    <Plus />
                    Нода
                  </Button>
                </DropdownMenuTrigger>
                <DropdownMenuContent align="start" className="w-72">
                  <DropdownMenuLabel className="text-[11px] tracking-[0.14em] text-muted-foreground uppercase">
                    Ноды ядра
                  </DropdownMenuLabel>
                  {CORE_NODE_PALETTE.map((item) => (
                    <DropdownMenuItem key={item.role} onSelect={() => handleAddNode(item.role)}>
                      <item.icon aria-hidden />
                      <span className="flex flex-col">
                        <span>{item.label}</span>
                        <span className="text-[11px] text-muted-foreground">
                          {item.description}
                        </span>
                      </span>
                    </DropdownMenuItem>
                  ))}

                  {moduleNodes.length > 0 ? (
                    <>
                      <DropdownMenuSeparator />
                      <DropdownMenuLabel className="text-[11px] tracking-[0.14em] text-muted-foreground uppercase">
                        Ноды модулей
                      </DropdownMenuLabel>
                      {moduleNodes.map((node) => {
                        const Icon = node.palette.icon ?? Puzzle

                        return (
                          <DropdownMenuItem
                            key={node.type}
                            onSelect={() => handleAddNode(node.type, node.createData())}
                          >
                            <Icon aria-hidden />
                            <span className="flex flex-col">
                              <span>{node.label}</span>
                              <span className="text-[11px] text-muted-foreground">
                                {node.palette.description}
                              </span>
                            </span>
                          </DropdownMenuItem>
                        )
                      })}
                    </>
                  ) : null}
                </DropdownMenuContent>
              </DropdownMenu>
              <Separator orientation="vertical" className="mx-1 h-6" />
              <Tooltip>
                <TooltipTrigger asChild>
                  <Button
                    type="button"
                    size="icon-sm"
                    variant="ghost"
                    aria-label="Отменить (Ctrl+Z)"
                    disabled={!canUndo}
                    onClick={undo}
                  >
                    <Undo2 />
                  </Button>
                </TooltipTrigger>
                <TooltipContent side="bottom">Отменить (Ctrl+Z)</TooltipContent>
              </Tooltip>
              <Tooltip>
                <TooltipTrigger asChild>
                  <Button
                    type="button"
                    size="icon-sm"
                    variant="ghost"
                    aria-label="Повторить (Ctrl+Shift+Z)"
                    disabled={!canRedo}
                    onClick={redo}
                  >
                    <Redo2 />
                  </Button>
                </TooltipTrigger>
                <TooltipContent side="bottom">Повторить (Ctrl+Shift+Z)</TooltipContent>
              </Tooltip>
            </>
          ) : null}

          <Badge
            variant="outline"
            className={cn(
              'ml-1 rounded-full border px-2.5 py-0.5 text-[11px] font-normal',
              dirty
                ? 'border-warning/35 bg-warning/10 text-warning'
                : 'border-white/12 bg-white/[0.04] text-muted-foreground',
            )}
          >
            {dirty ? 'Есть несохранённые изменения' : 'Изменений нет'}
          </Badge>

          {scenario.isReadOnly ? (
            <Tooltip>
              <TooltipTrigger asChild>
                <Badge
                  variant="outline"
                  className="ml-1 rounded-full border-warning/35 bg-warning/10 px-2.5 py-0.5 text-[11px] font-normal text-warning"
                >
                  <Lock className="size-3" aria-hidden />
                  Только чтение
                </Badge>
              </TooltipTrigger>
              <TooltipContent side="bottom">
                Лимит тарифа понижен: правка, сохранение и публикация сценария недоступны
              </TooltipContent>
            </Tooltip>
          ) : null}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button type="button" size="sm" variant="outline" onClick={() => setChatOpen(true)}>
            <MessagesSquare />
            Тест-чат
          </Button>

          {canManage ? (
            <>
              {isPublishBlocked ? (
                <span id="scenario-publish-blocked" className="text-[11px] text-warning">
                  Публикация заблокирована: {blockingCount}{' '}
                  {pluralize(blockingCount, 'ошибка', 'ошибки', 'ошибок')}
                </span>
              ) : null}
              <Tooltip>
                <TooltipTrigger asChild>
                  <span className="inline-flex">
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      onClick={() => void handleSave()}
                      disabled={saveDisabled}
                    >
                      {saveMutation.isPending ? <Loader2 className="animate-spin" /> : <Save />}
                      Сохранить
                    </Button>
                  </span>
                </TooltipTrigger>
                <TooltipContent side="bottom">
                  {scenario.isReadOnly
                    ? 'Сценарий только для чтения: лимит тарифа понижен, сохранение недоступно'
                    : 'Сохранить правки черновика'}
                </TooltipContent>
              </Tooltip>
              <Tooltip>
                <TooltipTrigger asChild>
                  <span className="inline-flex">
                    <Button
                      type="button"
                      size="sm"
                      onClick={() => void handlePublish()}
                      disabled={publishDisabled}
                      aria-describedby={isPublishBlocked ? 'scenario-publish-blocked' : undefined}
                    >
                      {publishMutation.isPending ? (
                        <Loader2 className="animate-spin" />
                      ) : (
                        <Upload />
                      )}
                      Опубликовать
                    </Button>
                  </span>
                </TooltipTrigger>
                <TooltipContent side="bottom">
                  {scenario.isReadOnly
                    ? 'Сценарий только для чтения: лимит тарифа понижен, публикация недоступна'
                    : 'Опубликовать черновик новой версией'}
                </TooltipContent>
              </Tooltip>
              {canEdit ? (
                <>
                  <Separator orientation="vertical" className="mx-1 h-6" />
                  <Tooltip>
                    <TooltipTrigger asChild>
                      <Button
                        type="button"
                        size="sm"
                        variant="ghost"
                        className="text-muted-foreground hover:text-destructive"
                        aria-label="Удалить сценарий"
                        disabled={deleteMutation.isPending}
                        onClick={() => setDeleteOpen(true)}
                      >
                        <Trash2 />
                        Удалить
                      </Button>
                    </TooltipTrigger>
                    <TooltipContent side="bottom">
                      Удалить сценарий вместе с версиями и активациями
                    </TooltipContent>
                  </Tooltip>
                </>
              ) : null}
            </>
          ) : null}
        </div>
      </div>

      <div className="glass-subtle shrink-0 rounded-2xl p-3">
        <ScenarioTriggersEditor
          workspaceId={workspaceId}
          scenario={scenario}
          canManage={canManage}
        />
      </div>

      {canManage && scenario.isReadOnly ? (
        <FieldHint className="mt-0 shrink-0">
          Сценарий доступен только для чтения: лимит тарифа понижен. Правка графа, сохранение и
          публикация недоступны — тест-чат работает с текущим черновиком.
        </FieldHint>
      ) : canManage ? (
        <FieldHint className="mt-0 shrink-0">
          Потяните линию от кнопки или от нижнего выхода ноды к следующей ноде. Режим связи и
          ветвление меняются в панели свойств справа. Публикация заблокирована, пока панель проверки
          находит ошибки.
        </FieldHint>
      ) : (
        <FieldHint className="mt-0 shrink-0">
          Роль «Редактор»: холст доступен только для просмотра — правка и публикация скрыты.
          Тест-чат запускается с текущего графа.
        </FieldHint>
      )}

      <div className="flex flex-col gap-3 lg:min-h-0 lg:flex-1 lg:flex-row">
        <div className="h-[55vh] min-h-[320px] overflow-hidden rounded-2xl border border-white/10 bg-white/[0.02] lg:h-auto lg:min-h-0 lg:flex-1">
          <ReactFlow<BuilderNode, BuilderEdge>
            nodes={graph.nodes}
            edges={graph.edges}
            nodeTypes={nodeTypes}
            edgeTypes={edgeTypes}
            onInit={setFlowInstance}
            onNodesChange={handleNodesChange}
            onEdgesChange={handleEdgesChange}
            onConnect={handleConnect}
            onNodeDragStart={remember}
            onNodeDragStop={touch}
            isValidConnection={(connection) => connection.source !== connection.target}
            nodesDraggable={canEdit}
            nodesConnectable={canEdit}
            edgesReconnectable={false}
            elementsSelectable
            deleteKeyCode={null}
            multiSelectionKeyCode={null}
            snapToGrid
            snapGrid={[20, 20]}
            fitView
            fitViewOptions={{ padding: 0.3, maxZoom: 1 }}
            minZoom={0.3}
            maxZoom={1.8}
            connectionLineType={ConnectionLineType.SmoothStep}
            connectionLineStyle={{ stroke: EDGE_COLORS.await_input, strokeWidth: 1.8 }}
            forceColorMode="dark"
          >
            <Background
              variant={BackgroundVariant.Dots}
              gap={22}
              size={1}
              color="rgba(255,255,255,0.14)"
            />
            <Controls showInteractive={false} position="bottom-left" />
            <MiniMap
              pannable
              zoomable
              position="bottom-right"
              style={{ background: 'transparent' }}
              maskColor="rgba(9, 12, 24, 0.66)"
              nodeColor={(node) => miniMapColor(node.type)}
              nodeStrokeWidth={0}
            />
          </ReactFlow>
        </div>

        <aside className="flex w-full shrink-0 flex-col gap-3 lg:w-80 lg:min-h-0">
          <ScenarioValidationPanel
            issues={issues}
            canManage={canEdit}
            onNavigate={handleNavigate}
          />
          <div className="min-h-0 flex-1">
            <ScenarioPropertiesPanel
              node={selectedNode}
              edge={selectedEdge}
              nodes={graph.nodes}
              canManage={canEdit}
              readOnly={scenario.isReadOnly}
              moduleNodes={moduleNodes}
              history={{ commit, patch, remember }}
            />
          </div>
        </aside>
      </div>

      <ScenarioTestChat open={chatOpen} onOpenChange={setChatOpen} graph={graph} />

      <ConfirmDialog
        open={deleteOpen}
        onOpenChange={setDeleteOpen}
        title="Удалить сценарий?"
        description={
          <>
            Действие необратимо: сценарий{' '}
            <span className="font-medium text-foreground">{scenario.name}</span>, его версии и
            активации у ботов будут удалены. Восстановить их нельзя.
          </>
        }
        confirmLabel="Удалить сценарий"
        destructive
        pending={deleteMutation.isPending}
        onConfirm={() => void handleDelete()}
      />
    </div>
  )
}
