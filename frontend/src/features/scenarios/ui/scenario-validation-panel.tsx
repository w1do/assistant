import { CircleAlert, CircleCheck, Crosshair, ShieldCheck, TriangleAlert } from 'lucide-react'
import type { KeyboardEvent } from 'react'

import { cn } from '@/shared/lib/cn'
import { pluralize } from '@/shared/lib/format'
import { Badge } from '@/shared/ui/badge'

import { countIssues, type GraphIssue, type IssueSeverity } from '../lib/graph-issues'

const SEVERITY_LABEL: Record<IssueSeverity, string> = {
  blocking: 'Ошибка',
  warning: 'Предупреждение',
}

const SEVERITY_ICON: Record<IssueSeverity, typeof CircleAlert> = {
  blocking: CircleAlert,
  warning: TriangleAlert,
}

const SEVERITY_ICON_CLASS: Record<IssueSeverity, string> = {
  blocking: 'text-destructive',
  warning: 'text-warning',
}

const FOCUS_KEYS = new Set(['ArrowDown', 'ArrowUp', 'Home', 'End'])

interface ScenarioValidationPanelProps {
  issues: GraphIssue[]
  canManage: boolean
  onNavigate: (issue: GraphIssue) => void
}

/** Стрелки и Home/End двигают фокус по кнопкам списка проблем. */
function moveFocus(event: KeyboardEvent<HTMLUListElement>) {
  if (!FOCUS_KEYS.has(event.key)) {
    return
  }

  const target = event.target
  if (!(target instanceof HTMLElement)) {
    return
  }

  const button = target.closest('button')
  if (!button) {
    return
  }

  const buttons = Array.from(event.currentTarget.querySelectorAll('button'))
  const index = buttons.indexOf(button)
  if (index < 0) {
    return
  }

  event.preventDefault()
  const next =
    event.key === 'Home'
      ? 0
      : event.key === 'End'
        ? buttons.length - 1
        : event.key === 'ArrowDown'
          ? Math.min(index + 1, buttons.length - 1)
          : Math.max(index - 1, 0)

  buttons[next]?.focus()
}

export function ScenarioValidationPanel({
  issues,
  canManage,
  onNavigate,
}: ScenarioValidationPanelProps) {
  const { blocking, warning } = countIssues(issues)
  const isBlocked = blocking > 0

  return (
    <section
      aria-labelledby="scenario-validation-title"
      className="glass-panel shrink-0 rounded-3xl p-4"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2
          id="scenario-validation-title"
          className="flex items-center gap-1.5 text-sm font-semibold text-foreground"
        >
          <ShieldCheck className="size-4 text-primary" aria-hidden />
          Проверка сценария
        </h2>
        <div className="flex flex-wrap items-center gap-1.5">
          {blocking > 0 ? (
            <Badge
              variant="outline"
              className="rounded-full border-destructive/35 bg-destructive/10 text-[10px] text-destructive"
            >
              {blocking} {pluralize(blocking, 'ошибка', 'ошибки', 'ошибок')}
            </Badge>
          ) : null}
          {warning > 0 ? (
            <Badge
              variant="outline"
              className="rounded-full border-warning/35 bg-warning/10 text-[10px] text-warning"
            >
              {warning} {pluralize(warning, 'предупреждение', 'предупреждения', 'предупреждений')}
            </Badge>
          ) : null}
        </div>
      </div>

      <p
        role="status"
        className={cn(
          'mt-2 flex items-start gap-1.5 text-[11px] leading-relaxed',
          isBlocked ? 'text-warning' : 'text-success',
        )}
      >
        {isBlocked ? (
          <CircleAlert className="mt-0.5 size-3 shrink-0" aria-hidden />
        ) : (
          <CircleCheck className="mt-0.5 size-3 shrink-0" aria-hidden />
        )}
        <span>
          {isBlocked
            ? canManage
              ? 'Публикация заблокирована, пока есть ошибки. Нажмите на проблему, чтобы перейти к ноде.'
              : 'В графе есть ошибки публикации. Нажмите на проблему, чтобы перейти к ноде.'
            : warning > 0
              ? 'Предупреждения не блокируют публикацию.'
              : 'Проблем нет — сценарий готов к публикации.'}
        </span>
      </p>

      {issues.length > 0 ? (
        <ul
          aria-label="Проблемы графа"
          className="mt-3 max-h-64 space-y-1.5 overflow-y-auto pr-0.5"
          onKeyDown={moveFocus}
        >
          {issues.map((issue, index) => {
            const Icon = SEVERITY_ICON[issue.severity]
            const navigable = Boolean(issue.nodeId || issue.edgeId)
            const content = (
              <>
                <Icon
                  className={cn('mt-0.5 size-3.5 shrink-0', SEVERITY_ICON_CLASS[issue.severity])}
                  aria-hidden
                />
                <span className="min-w-0 flex-1">
                  <span className="block text-xs leading-relaxed text-foreground">
                    {issue.message}
                  </span>
                  <span className="mt-1 flex flex-wrap items-center gap-1.5 text-[10px] text-muted-foreground">
                    <code className="rounded bg-white/[0.06] px-1 py-0.5 font-mono">
                      {issue.code}
                    </code>
                    <span className={SEVERITY_ICON_CLASS[issue.severity]}>
                      {SEVERITY_LABEL[issue.severity]}
                    </span>
                  </span>
                </span>
              </>
            )

            return (
              <li key={`${issue.code}-${issue.nodeId ?? ''}-${issue.edgeId ?? ''}-${index}`}>
                {navigable ? (
                  <button
                    type="button"
                    onClick={() => onNavigate(issue)}
                    aria-label={`Перейти к проблеме: ${issue.message}`}
                    className={cn(
                      'group flex w-full items-start gap-2 rounded-xl border border-white/8 bg-white/[0.03] px-2.5 py-2 text-left',
                      'transition-colors hover:border-white/16 hover:bg-white/[0.06] motion-reduce:transition-none',
                      'focus-visible:ring-2 focus-visible:ring-ring/60 focus-visible:outline-none',
                    )}
                  >
                    {content}
                    <Crosshair
                      className="mt-0.5 size-3.5 shrink-0 text-muted-foreground group-hover:text-foreground"
                      aria-hidden
                    />
                  </button>
                ) : (
                  <div className="flex items-start gap-2 rounded-xl border border-white/8 bg-white/[0.02] px-2.5 py-2">
                    {content}
                  </div>
                )}
              </li>
            )
          })}
        </ul>
      ) : null}
    </section>
  )
}
