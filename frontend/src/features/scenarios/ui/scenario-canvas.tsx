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
  type NodeChangeset,
} from '@xyflow/react'
import { Loader2, Plus, Redo2, Save, TriangleAlert, Undo2, Upload } from 'lucide-react'
import { useEffect, useState } from 'react'
import { toast } from 'sonner'

import type { ScenarioDetail, ValidationIssue } from '@/entities/scenario'
import { getErrorMessage } from '@/shared/api/errors'
import { cn } from '@/shared/lib/cn'
import { Badge } from '@/shared/ui/badge'
import { Button } from '@/shared/ui/button'
import { FieldHint } from '@/shared/ui/field-hint'
import { Separator } from '@/shared/ui/separator'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/shared/ui/tooltip'

import { usePublishScenario, useSaveScenarioGraph } from '../hooks'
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
} from '../lib/builder-graph'
import { extractValidationIssues, summarizeIssues } from '../lib/publish-issues'
import { useBuilderHistory } from '../lib/use-builder-history'
import { ScenarioEdge } from './scenario-edge'
import { ScenarioNode } from './scenario-node'
import { ScenarioPropertiesPanel } from './scenario-properties-panel'

const nodeTypes = { start: ScenarioNode, message: ScenarioNode, fallback: ScenarioNode }
const edgeTypes = { scenario: ScenarioEdge }

const VISIBLE_ISSUES = 4

interface ScenarioCanvasProps {
  workspaceId: string
  scenario: ScenarioDetail
  canManage: boolean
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

function ValidationBanner({ issues }: { issues: ValidationIssue[] }) {
  if (issues.length === 0) {
    return null
  }

  return (
    <div role="status" className="rounded-2xl border border-warning/30 bg-warning/10 px-4 py-3">
      <p className="flex items-center gap-2 text-xs font-medium text-warning">
        <TriangleAlert className="size-3.5 shrink-0" aria-hidden />
        Валидатор нашёл замечания по последнему сохранению: {issues.length}
      </p>
      <ul className="mt-2 space-y-1 text-xs text-muted-foreground">
        {issues.slice(0, VISIBLE_ISSUES).map((issue, index) => (
          <li key={`${issue.code}-${index}`}>· {issue.message}</li>
        ))}
      </ul>
      {issues.length > VISIBLE_ISSUES ? (
        <p className="mt-1 text-[11px] text-muted-foreground">
          и ещё {issues.length - VISIBLE_ISSUES}
        </p>
      ) : null}
    </div>
  )
}

export function ScenarioCanvas({ workspaceId, scenario, canManage }: ScenarioCanvasProps) {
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

  const selectedNodes = graph.nodes.filter((node) => node.selected)
  const selectedEdges = graph.edges.filter((edge) => edge.selected)
  const selectedNode = selectedNodes.length === 1 ? selectedNodes[0] : null
  const selectedEdge = !selectedNode && selectedEdges.length === 1 ? selectedEdges[0] : null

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

  const handleAddNode = () => {
    commit((current) => addBuilderNode(current).graph)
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
      toast.error('Не удалось сохранить черновик', { description: getErrorMessage(error) })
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

      toast.error('Не удалось опубликовать сценарий', { description: getErrorMessage(error) })
    }
  }

  useEffect(() => {
    if (!canManage) {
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
  }, [canManage, commit, graph.nodes, graph.edges, redo, undo])

  const isSaving = saveMutation.isPending || publishMutation.isPending

  return (
    <div className="space-y-4">
      <div className="glass-panel flex flex-wrap items-center justify-between gap-2 rounded-2xl p-2.5">
        <div className="flex flex-wrap items-center gap-1.5">
          {canManage ? (
            <>
              <Button type="button" size="sm" variant="outline" onClick={handleAddNode}>
                <Plus />
                Нода
              </Button>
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
        </div>

        {canManage ? (
          <div className="flex flex-wrap items-center gap-2">
            <Button
              type="button"
              size="sm"
              variant="outline"
              onClick={() => void handleSave()}
              disabled={isSaving || !dirty}
            >
              {saveMutation.isPending ? <Loader2 className="animate-spin" /> : <Save />}
              Сохранить
            </Button>
            <Button
              type="button"
              size="sm"
              onClick={() => void handlePublish()}
              disabled={isSaving}
            >
              {publishMutation.isPending ? <Loader2 className="animate-spin" /> : <Upload />}
              Опубликовать
            </Button>
          </div>
        ) : null}
      </div>

      <ValidationBanner issues={scenario.validation} />

      {canManage ? (
        <FieldHint className="mt-0">
          Потяните линию от кнопки или от нижнего выхода ноды к следующей ноде. Режим связи и
          ветвление меняются в панели свойств справа.
        </FieldHint>
      ) : (
        <FieldHint className="mt-0">
          Роль «Редактор»: холст доступен только для просмотра — правка и публикация скрыты.
        </FieldHint>
      )}

      <div className="flex flex-col gap-4 lg:flex-row">
        <div className="h-[68vh] min-h-[540px] flex-1 overflow-hidden rounded-3xl border border-white/10 bg-white/[0.02]">
          <ReactFlow<BuilderNode, BuilderEdge>
            nodes={graph.nodes}
            edges={graph.edges}
            nodeTypes={nodeTypes}
            edgeTypes={edgeTypes}
            onNodesChange={handleNodesChange}
            onEdgesChange={handleEdgesChange}
            onConnect={handleConnect}
            onNodeDragStart={remember}
            onNodeDragStop={touch}
            isValidConnection={(connection) => connection.source !== connection.target}
            nodesDraggable={canManage}
            nodesConnectable={canManage}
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

        <aside className="w-full shrink-0 lg:w-80">
          <ScenarioPropertiesPanel
            node={selectedNode}
            edge={selectedEdge}
            nodes={graph.nodes}
            canManage={canManage}
            history={{ commit, patch, remember }}
          />
        </aside>
      </div>
    </div>
  )
}
