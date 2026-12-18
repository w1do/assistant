import { zodResolver } from '@hookform/resolvers/zod'
import {
  AlertTriangle,
  BookMarked,
  Bot,
  Loader2,
  RotateCcw,
  Send,
  ShieldAlert,
  User,
} from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { useReducedMotion } from 'motion/react'
import { useForm } from 'react-hook-form'
import { toast } from 'sonner'

import type { TestChatMessage, TestChatSource } from '@/entities/assistant'
import { getErrorMessage } from '@/shared/api/errors'
import { cn } from '@/shared/lib/cn'
import { Badge } from '@/shared/ui/badge'
import { Button } from '@/shared/ui/button'
import { FieldHint } from '@/shared/ui/field-hint'
import { Input } from '@/shared/ui/input'

import { useTestChat } from '../hooks'
import { testChatSchema } from '../schemas'

interface ChatEntry {
  id: string
  role: 'user' | 'assistant'
  content: string
  sources?: TestChatSource[]
  fallback?: boolean
  escalated?: boolean
}

const SUGGESTIONS = ['Чем ты можешь помочь?', 'Как оформить заказ?', 'Сколько стоит доставка?']

function nextId() {
  return `${Date.now()}-${Math.random().toString(16).slice(2)}`
}

export function AssistantTestChat({
  workspaceId,
  assistantId,
  assistantName,
}: {
  workspaceId: string
  assistantId: string
  assistantName: string
}) {
  const testChat = useTestChat(workspaceId, assistantId)
  const reduceMotion = useReducedMotion()
  const [messages, setMessages] = useState<ChatEntry[]>([])
  const bottomRef = useRef<HTMLDivElement>(null)
  const form = useForm<{ message: string }>({
    resolver: zodResolver(testChatSchema),
    defaultValues: { message: '' },
  })

  useEffect(() => {
    bottomRef.current?.scrollIntoView({
      behavior: reduceMotion ? 'auto' : 'smooth',
      block: 'nearest',
    })
  }, [messages, testChat.isPending, reduceMotion])

  const onSubmit = form.handleSubmit(async (values) => {
    const userMessage: ChatEntry = {
      id: nextId(),
      role: 'user',
      content: values.message.trim(),
    }
    const history: TestChatMessage[] = messages.map((entry) => ({
      role: entry.role,
      content: entry.content,
    }))

    setMessages((previous) => [...previous, userMessage])
    form.reset({ message: '' })

    try {
      const result = await testChat.mutateAsync({
        message: userMessage.content,
        history,
      })
      setMessages((previous) => [
        ...previous,
        {
          id: nextId(),
          role: 'assistant',
          content: result.answer,
          sources: result.sources,
          fallback: result.fallback,
          escalated: result.escalated,
        },
      ])
    } catch (error) {
      toast.error('Ассистент не ответил', { description: getErrorMessage(error) })
    }
  })

  return (
    <div className="flex flex-col gap-3">
      <div className="flex min-h-72 flex-col rounded-2xl border border-white/10 bg-white/[0.02]">
        <div className="flex items-center justify-between border-b border-white/8 px-4 py-2.5">
          <div className="flex items-center gap-2 text-sm">
            <span className="flex size-7 items-center justify-center rounded-lg border border-white/10 bg-primary/15 text-primary">
              <Bot className="size-3.5" aria-hidden />
            </span>
            <span className="font-medium text-foreground">{assistantName}</span>
            <Badge
              variant="outline"
              className="rounded-full border-white/10 bg-white/[0.04] text-[10px] text-muted-foreground"
            >
              тест-чат
            </Badge>
          </div>

          {messages.length > 0 ? (
            <Button
              type="button"
              variant="ghost"
              size="sm"
              onClick={() => setMessages([])}
              disabled={testChat.isPending}
            >
              <RotateCcw />
              Очистить
            </Button>
          ) : null}
        </div>

        <div className="flex-1 space-y-4 overflow-y-auto px-4 py-4">
          {messages.length === 0 && !testChat.isPending ? (
            <div className="flex h-full min-h-52 flex-col items-center justify-center gap-3 text-center">
              <span className="flex size-11 items-center justify-center rounded-2xl border border-white/10 bg-white/[0.04] text-primary">
                <Bot className="size-5" aria-hidden />
              </span>
              <div>
                <p className="text-sm font-medium text-foreground">
                  Проверьте ассистента без Telegram
                </p>
                <p className="mt-1 text-xs text-muted-foreground">
                  Ответы строятся по загруженной базе знаний. История не сохраняется.
                </p>
              </div>
              <div className="flex flex-wrap justify-center gap-2">
                {SUGGESTIONS.map((suggestion) => (
                  <Button
                    key={suggestion}
                    type="button"
                    variant="outline"
                    size="sm"
                    className="text-xs"
                    onClick={() => form.setValue('message', suggestion)}
                  >
                    {suggestion}
                  </Button>
                ))}
              </div>
            </div>
          ) : null}

          {messages.map((message) => (
            <div
              key={message.id}
              className={cn(
                'flex gap-2.5',
                message.role === 'user' ? 'justify-end' : 'justify-start',
              )}
            >
              {message.role === 'assistant' ? (
                <span className="mt-1 flex size-7 shrink-0 items-center justify-center rounded-lg border border-white/10 bg-primary/15 text-primary">
                  <Bot className="size-3.5" aria-hidden />
                </span>
              ) : null}

              <div
                className={cn(
                  'max-w-[85%] space-y-2 rounded-2xl px-3.5 py-2.5 text-sm leading-relaxed',
                  message.role === 'user'
                    ? 'border border-primary/25 bg-primary/20 text-foreground'
                    : 'border border-white/10 bg-white/[0.04] text-foreground',
                )}
              >
                <p className="whitespace-pre-wrap">{message.content}</p>

                {message.fallback ? (
                  <p className="flex items-start gap-1.5 text-[11px] text-warning">
                    <AlertTriangle className="mt-0.5 size-3 shrink-0" aria-hidden />
                    Ответ по ближайшим по смыслу фрагментам — точного совпадения нет
                  </p>
                ) : null}

                {message.escalated ? (
                  <p className="flex items-start gap-1.5 text-[11px] text-sky-200">
                    <ShieldAlert className="mt-0.5 size-3 shrink-0" aria-hidden />
                    Вопрос передан администраторам
                  </p>
                ) : null}

                {message.sources && message.sources.length > 0 ? (
                  <div className="space-y-1 border-t border-white/8 pt-2">
                    {message.sources.map((source, index) => (
                      <p
                        key={`${source.filename}-${index}`}
                        className="flex items-center gap-1.5 text-[11px] text-muted-foreground"
                      >
                        <BookMarked className="size-3 shrink-0" aria-hidden />
                        {source.filename}
                        {source.page ? ` · стр. ${source.page}` : ''}
                        {source.score !== null ? ` · ${source.score.toFixed(2)}` : ''}
                      </p>
                    ))}
                  </div>
                ) : null}
              </div>

              {message.role === 'user' ? (
                <span className="mt-1 flex size-7 shrink-0 items-center justify-center rounded-lg border border-white/10 bg-white/[0.06] text-muted-foreground">
                  <User className="size-3.5" aria-hidden />
                </span>
              ) : null}
            </div>
          ))}

          {testChat.isPending ? (
            <div className="flex gap-2.5">
              <span className="mt-1 flex size-7 items-center justify-center rounded-lg border border-white/10 bg-primary/15 text-primary">
                <Bot className="size-3.5" aria-hidden />
              </span>
              <div className="flex items-center gap-2 rounded-2xl border border-white/10 bg-white/[0.04] px-3.5 py-2.5 text-sm text-muted-foreground">
                <Loader2 className="size-3.5 animate-spin" aria-hidden />
                Ассистент печатает…
              </div>
            </div>
          ) : null}

          <div ref={bottomRef} />
        </div>
      </div>

      <form onSubmit={onSubmit} className="space-y-1.5" noValidate>
        <div className="flex gap-2">
          <Input
            placeholder="Напишите сообщение…"
            autoComplete="off"
            disabled={testChat.isPending}
            aria-label="Сообщение ассистенту"
            {...form.register('message')}
          />
          <Button type="submit" disabled={testChat.isPending} className="shrink-0">
            {testChat.isPending ? <Loader2 className="animate-spin" /> : <Send />}
            Отправить
          </Button>
        </div>
        {form.formState.errors.message ? (
          <p className="text-xs text-destructive">{form.formState.errors.message.message}</p>
        ) : (
          <FieldHint className="mt-0">История временная и не попадает в реальный диалог.</FieldHint>
        )}
      </form>
    </div>
  )
}
