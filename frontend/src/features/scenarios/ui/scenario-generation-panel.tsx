import { Loader2, Sparkles, Wand2 } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { toast } from 'sonner'

import { Button } from '@/shared/ui/button'
import { FieldHint } from '@/shared/ui/field-hint'
import { GlassCard } from '@/shared/ui/glass-card'
import { Textarea } from '@/shared/ui/textarea'

import { useGenerateScenario, useScenarioTemplates } from '../hooks'
import { getScenarioErrorDescription } from '../lib/scenario-errors'

interface ScenarioGenerationPanelProps {
  workspaceId: string
}

const MAX_PROMPT_LENGTH = 2000

/**
 * AI-генерация черновика: заготовки подставляют готовый промпт, результат всегда
 * сохраняется черновиком. Замечания валидатора не блокируют сохранение.
 */
export function ScenarioGenerationPanel({ workspaceId }: ScenarioGenerationPanelProps) {
  const templatesQuery = useScenarioTemplates(workspaceId)
  const generateMutation = useGenerateScenario(workspaceId)
  const [prompt, setPrompt] = useState('')
  const [templateId, setTemplateId] = useState<string | null>(null)

  const templates = templatesQuery.data ?? []
  const selectedTemplate = templates.find((template) => template.id === templateId) ?? null
  const generated = generateMutation.data ?? null
  const trimmedPrompt = prompt.trim()

  const handleTemplateClick = (templateId: string, templatePrompt: string) => {
    setTemplateId(templateId)
    setPrompt(templatePrompt)
  }

  const handleGenerate = async () => {
    if (!trimmedPrompt) {
      return
    }

    try {
      await generateMutation.mutateAsync(trimmedPrompt)
    } catch (error) {
      toast.error('Не удалось сгенерировать сценарий', {
        description: getScenarioErrorDescription(error),
      })
    }
  }

  return (
    <GlassCard className="space-y-4 p-4">
      <div className="flex items-start gap-3">
        <span className="flex size-10 shrink-0 items-center justify-center rounded-xl border border-white/10 bg-white/[0.04] text-primary">
          <Sparkles className="size-4" aria-hidden />
        </span>
        <div className="min-w-0">
          <h3 className="text-sm font-semibold text-foreground">AI-генерация черновика</h3>
          <p className="mt-1 text-xs leading-relaxed text-muted-foreground">
            Опишите сценарий словами или возьмите заготовку. Модель соберёт граф по схеме v1, а мы
            сохраним его черновиком — без публикации.
          </p>
        </div>
      </div>

      {templatesQuery.isPending ? (
        <p className="text-xs text-muted-foreground" aria-busy="true">
          Загружаем заготовки…
        </p>
      ) : templates.length > 0 ? (
        <div className="space-y-2">
          <p className="text-[11px] font-medium tracking-wide text-muted-foreground uppercase">
            Заготовки
          </p>
          <div className="flex flex-wrap gap-2">
            {templates.map((template) => (
              <Button
                key={template.id}
                type="button"
                size="sm"
                variant={template.id === templateId ? 'secondary' : 'outline'}
                aria-pressed={template.id === templateId}
                aria-label={`Подставить заготовку «${template.title}»`}
                onClick={() => handleTemplateClick(template.id, template.prompt)}
              >
                <Wand2 />
                {template.title}
              </Button>
            ))}
          </div>
          {selectedTemplate ? (
            <p className="text-[11px] leading-relaxed text-muted-foreground">
              {selectedTemplate.description}
            </p>
          ) : null}
        </div>
      ) : null}

      <div className="space-y-2">
        <label htmlFor="scenario-generate-prompt" className="text-xs font-medium text-foreground">
          Промпт
        </label>
        <Textarea
          id="scenario-generate-prompt"
          value={prompt}
          onChange={(event) => setPrompt(event.target.value)}
          maxLength={MAX_PROMPT_LENGTH}
          placeholder="Например: приветствие автосервиса с записью на ТО и передачей оператору, если клиент не выбрал время"
          rows={3}
        />
        <div className="flex flex-wrap items-center justify-between gap-2">
          <FieldHint className="mt-0">
            {prompt.length}/{MAX_PROMPT_LENGTH} знаков. Черновик появится в списке сценариев.
          </FieldHint>
          <Button
            type="button"
            onClick={() => void handleGenerate()}
            disabled={!trimmedPrompt || generateMutation.isPending}
          >
            {generateMutation.isPending ? <Loader2 className="animate-spin" /> : <Sparkles />}
            Сгенерировать
          </Button>
        </div>
      </div>

      {generateMutation.isError ? (
        <p role="alert" className="text-xs leading-relaxed text-destructive">
          {getScenarioErrorDescription(generateMutation.error)}
        </p>
      ) : null}

      {generated ? (
        <div className="space-y-3 rounded-2xl border border-success/25 bg-success/[0.06] p-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="min-w-0">
              <p className="truncate text-sm font-medium text-foreground">
                Черновик «{generated.scenario.name}»
              </p>
              <p className="mt-0.5 text-[11px] text-muted-foreground">
                Попыток модели: {generated.attempts} · предупреждений: {generated.warnings.length}
              </p>
            </div>
            <Button asChild size="sm" variant="outline">
              <Link
                to={`/workspaces/${workspaceId}/scenarios/${generated.scenario.id}`}
                aria-label={`Открыть холст черновика ${generated.scenario.name}`}
              >
                Открыть холст
              </Link>
            </Button>
          </div>

          {generated.warnings.length > 0 ? (
            <ul aria-label="Предупреждения генерации" className="space-y-1">
              {generated.warnings.map((warning, index) => (
                <li
                  key={`${warning.code}-${warning.nodeId ?? warning.edgeId ?? index}`}
                  className="text-[11px] leading-relaxed text-warning"
                >
                  {warning.message}
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-[11px] text-muted-foreground">
              Валидатор не нашёл замечаний — черновик можно открыть и проверить на холсте.
            </p>
          )}
        </div>
      ) : null}
    </GlassCard>
  )
}
