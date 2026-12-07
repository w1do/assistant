import { BaseEdge, EdgeLabelRenderer, getSmoothStepPath, type EdgeProps } from '@xyflow/react'

import { edgeModeLabels } from '@/entities/scenario'
import { cn } from '@/shared/lib/cn'

import { EDGE_COLORS, type BuilderEdge } from '../lib/builder-graph'

export function ScenarioEdge({
  id,
  sourceX,
  sourceY,
  targetX,
  targetY,
  sourcePosition,
  targetPosition,
  data,
  markerEnd,
  selected,
}: EdgeProps<BuilderEdge>) {
  const [edgePath, labelX, labelY] = getSmoothStepPath({
    sourceX,
    sourceY,
    sourcePosition,
    targetX,
    targetY,
    targetPosition,
    borderRadius: 18,
  })

  const mode = data?.mode ?? 'await_input'
  const isContinue = mode === 'continue'
  const stroke = EDGE_COLORS[mode]

  return (
    <>
      <BaseEdge
        id={id}
        path={edgePath}
        markerEnd={markerEnd}
        style={{
          stroke,
          strokeWidth: selected ? 2.6 : 1.8,
          strokeDasharray: isContinue ? '7 5' : undefined,
        }}
      />

      <EdgeLabelRenderer>
        <div
          style={{
            transform: `translate(-50%, -50%) translate(${labelX}px, ${labelY}px)`,
            borderColor: `${stroke}66`,
            color: stroke,
          }}
          className={cn(
            'pointer-events-none absolute rounded-full border bg-background/85 px-2 py-0.5',
            'text-[10px] leading-none font-medium whitespace-nowrap backdrop-blur-sm',
            selected && 'ring-1 ring-white/25',
          )}
        >
          {edgeModeLabels[mode]}
        </div>
      </EdgeLabelRenderer>
    </>
  )
}
