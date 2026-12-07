import { Bot, CornerDownRight, Info, RotateCcw, Send, User } from 'lucide-react'
import { useReducedMotion } from 'motion/react'
import { useEffect, useRef, useState, type FormEvent } from 'react'

import { nodeActionLabels } from '@/entities/scenario'
import { cn } from '@/shared/lib/cn'
import { Badge } from '@/shared/ui/badge'
import { Button } from '@/shared/ui/button'
import { FieldHint } from '@/shared/ui/field-hint'
import { Input } from '@/shared/ui/input'
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from '@/shared/ui/sheet'

import type { BuilderGraph } from '../lib/builder-graph'
import {
  TEST_CHAT_SEMANTIC_HINT,
  lastAssistantMessage,
  pressTestChatButton,
  resetTestChat,
  sendTestChatMessage,
  startTestChat,
  type TestChatMessage,
  type TestChatState,
} from '../lib/test-chat-engine'

function MessageBubble({
  message,
  active,
  onPress,
}: {
  message: TestChatMessage
  active: boolean
  onPress: (buttonId: string) => void
}) {
  if (message.speaker === 'system') {
    return (
      <p className="flex items-start justify-center gap-1.5 text-center text-[11px] leading-relaxed text-muted-foreground">
        <Info className="mt-0.5 size-3 shrink-0" aria-hidden />
        <span>{message.text}</span>
      </p>
    )
  }

  const isUser = message.speaker === 'user'

  return (
    <div className={cn('flex gap-2.5', isUser ? 'justify-end' : 'justify-start')}>
      {!isUser ? (
        <span className="mt-1 flex size-7 shrink-0 items-center justify-center rounded-lg border border-white/10 bg-primary/15 text-primary">
          <Bot className="size-3.5" aria-hidden />
        </span>
      ) : null}

      <div
        className={cn(
          'max-w-[85%] space-y-2 rounded-2xl px-3.5 py-2.5 text-sm leading-relaxed',
          isUser
            ? 'border border-primary/25 bg-primary/20 text-foreground'
            : 'border border-white/10 bg-white/[0.04] text-foreground',
        )}
      >
        <p className="whitespace-pre-wrap">{message.text}</p>

        {message.action ? (
          <Badge
            variant="outline"
            className="rounded-full border-white/12 bg-white/[0.04] text-[10px] text-muted-foreground"
          >
            {nodeActionLabels[message.action]}
          </Badge>
        ) : null}

        {message.buttons.length > 0 ? (
          <div className="space-y-1.5 border-t border-white/8 pt-2">
            {message.buttons.map((button) =>
              active ? (
                <Button
                  key={button.id}
                  type="button"
                  variant="outline"
                  size="sm"
                  className="w-full justify-between text-xs"
                  onClick={() => onPress(button.id)}
                >
                  {button.label}
                  <CornerDownRight aria-hidden />
                </Button>
              ) : (
                <span
                  key={button.id}
                  className="flex items-center justify-between gap-2 rounded-lg border border-white/8 bg-white/[0.03] px-2.5 py-1.5 text-xs text-muted-foreground"
                >
                  {button.label}
                  <CornerDownRight className="size-3 shrink-0" aria-hidden />
                </span>
              ),
            )}
          </div>
        ) : null}
      </div>

      {isUser ? (
        <span className="mt-1 flex size-7 shrink-0 items-center justify-center rounded-lg border border-white/10 bg-white/[0.06] text-muted-foreground">
          <User className="size-3.5" aria-hidden />
        </span>
      ) : null}
    </div>
  )
}

interface ScenarioTestChatProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  graph: BuilderGraph
}

export function ScenarioTestChat({ open, onOpenChange, graph }: ScenarioTestChatProps) {
  const [state, setState] = useState<TestChatState>(() => startTestChat(graph))
  const [message, setMessage] = useState('')
  const reduceMotion = useReducedMotion()
  const bottomRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!open) {
      return
    }

    bottomRef.current?.scrollIntoView({
      behavior: reduceMotion ? 'auto' : 'smooth',
      block: 'nearest',
    })
  }, [open, state.messages.length, reduceMotion])

  const isEnded = state.status === 'ended'
  const activeMessageId = isEnded ? null : (lastAssistantMessage(state)?.id ?? null)

  const handleReset = () => {
    setState(resetTestChat(graph))
    setMessage('')
  }

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const next = sendTestChatMessage(state, graph, message)
    if (next === state) {
      return
    }

    setState(next)
    setMessage('')
  }

  const handlePress = (buttonId: string) => {
    setState((current) => pressTestChatButton(current, graph, buttonId))
  }

  const statusText = isEnded
    ? 'Ветка завершена — нажмите «Сбросить»'
    : state.currentNodeId
      ? `Текущая нода: ${state.currentNodeId}`
      : 'Диалог не начат'

  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent side="right" className="w-full gap-0 p-0 sm:max-w-md">
        <SheetHeader className="border-b border-white/8 p-4 pr-12">
          <SheetTitle className="flex items-center gap-2 text-base">
            <Bot className="size-4 text-primary" aria-hidden />
            Тест-чат сценария
          </SheetTitle>
          <SheetDescription>
            Диалог идёт в браузере по текущему графу на холсте — без Telegram и без сервера.
          </SheetDescription>
        </SheetHeader>

        <div
          role="log"
          aria-live="polite"
          aria-relevant="additions"
          aria-label="Сообщения тест-чата"
          className="flex-1 space-y-4 overflow-y-auto px-4 py-4"
        >
          {state.messages.map((item) => (
            <MessageBubble
              key={item.id}
              message={item}
              active={item.id === activeMessageId}
              onPress={handlePress}
            />
          ))}
          <div ref={bottomRef} />
        </div>

        <div className="space-y-2 border-t border-white/8 p-4">
          <div className="flex items-center justify-between gap-2">
            <p className="text-[11px] text-muted-foreground">{statusText}</p>
            <Button type="button" variant="ghost" size="sm" onClick={handleReset}>
              <RotateCcw />
              Сбросить
            </Button>
          </div>

          <form onSubmit={handleSubmit} className="space-y-1.5" noValidate>
            <div className="flex gap-2">
              <Input
                value={message}
                placeholder={isEnded ? 'Ветка завершена' : 'Напишите сообщение…'}
                autoComplete="off"
                disabled={isEnded}
                aria-label="Сообщение сценарию"
                onChange={(event) => setMessage(event.target.value)}
              />
              <Button type="submit" disabled={isEnded || message.trim().length === 0}>
                <Send />
                Отправить
              </Button>
            </div>
            <FieldHint className="mt-1">{TEST_CHAT_SEMANTIC_HINT}</FieldHint>
          </form>
        </div>
      </SheetContent>
    </Sheet>
  )
}
