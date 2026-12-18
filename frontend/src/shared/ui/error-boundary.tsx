import { Component, type ErrorInfo, type ReactNode } from 'react'

import { Button } from './button'
import { GlassCard } from './glass-card'

interface ErrorBoundaryProps {
  children: ReactNode
}

interface ErrorBoundaryState {
  error: Error | null
  traceId: string | null
}

type ErrorWithTrace = Error & {
  traceId?: unknown
  trace_id?: unknown
  requestId?: unknown
  digest?: unknown
}

function getTraceId(error: Error): string | null {
  const candidate = error as ErrorWithTrace
  const value = candidate.traceId ?? candidate.trace_id ?? candidate.requestId ?? candidate.digest
  return typeof value === 'string' && value.trim().length > 0 ? value : null
}

export class ErrorBoundary extends Component<ErrorBoundaryProps, ErrorBoundaryState> {
  state: ErrorBoundaryState = { error: null, traceId: null }
  private reportedError: Error | null = null

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return { error, traceId: getTraceId(error) }
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    if (this.reportedError === error) return
    this.reportedError = error
    console.error('Ошибка интерфейса', error, info.componentStack)
  }

  render() {
    const { error, traceId } = this.state
    if (!error) {
      return this.props.children
    }

    return (
      <div className="flex min-h-dvh items-center justify-center px-4 py-10">
        <GlassCard className="w-full max-w-lg p-6 sm:p-8" role="alert">
          <p className="text-xs font-semibold tracking-[0.18em] text-primary uppercase">
            Сбой интерфейса
          </p>
          <h1 className="mt-3 text-2xl font-semibold text-foreground">Что-то пошло не так</h1>
          <p className="mt-2 text-sm leading-relaxed text-muted-foreground">
            Страница не смогла отобразиться. Перезагрузите её или вернитесь на главную — данные
            проекта не пострадали.
          </p>
          {traceId ? (
            <p className="mt-4 text-xs text-muted-foreground">
              Идентификатор ошибки: <span className="font-mono text-foreground">{traceId}</span>
            </p>
          ) : null}
          <div className="mt-6 flex flex-wrap gap-3">
            <Button type="button" onClick={() => window.location.reload()}>
              Перезагрузить страницу
            </Button>
            <Button variant="outline" asChild>
              <a href="/">На главную</a>
            </Button>
          </div>
        </GlassCard>
      </div>
    )
  }
}
