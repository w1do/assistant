import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it } from 'vitest'

import type { ScenarioDetail } from '@/entities/scenario'
import { TooltipProvider } from '@/shared/ui/tooltip'

import { ScenarioCanvas } from './scenario-canvas'

const SCENARIO: ScenarioDetail = {
  id: 's1',
  workspaceId: 'w1',
  name: 'Приветствие',
  status: 'draft',
  currentVersion: 0,
  priority: 0,
  createdAt: '2026-01-01T00:00:00Z',
  updatedAt: '2026-01-01T00:00:00Z',
  draftGraph: null,
  activeGraph: null,
  validation: [
    {
      code: 'empty_text',
      message: 'У ноды «start» пустой текст ответа',
      nodeId: 'start',
      edgeId: null,
    },
  ],
}

describe('ScenarioCanvas', () => {
  it('рисует стартовую ноду и предупреждения валидатора', () => {
    const queryClient = new QueryClient()

    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter>
          <TooltipProvider>
            <ScenarioCanvas workspaceId="w1" scenario={SCENARIO} canManage />
          </TooltipProvider>
        </MemoryRouter>
      </QueryClientProvider>,
    )

    expect(screen.getByText('Стартовая нода')).toBeInTheDocument()
    expect(screen.getByText('Текст ответа не задан')).toBeInTheDocument()
    expect(screen.getByText(/Валидатор нашёл замечания/)).toBeInTheDocument()
  })
})
