import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'

import type { EdgeMode } from '@/entities/scenario'

import {
  DEFAULT_SOURCE_HANDLE,
  TARGET_HANDLE,
  buttonHandleId,
  type BuilderEdge,
  type BuilderGraph,
  type BuilderNode,
  type BuilderNodeData,
} from '../lib/builder-graph'
import { ScenarioTestChat } from './scenario-test-chat'

function node(id: string, patch: Partial<BuilderNodeData> = {}): BuilderNode {
  return {
    id,
    type: 'message',
    position: { x: 0, y: 0 },
    data: { text: 'Текст ответа', buttons: [], action: 'none', ...patch },
  }
}

function edge(
  id: string,
  source: string,
  target: string,
  buttonId: string | null = null,
  mode: EdgeMode = 'await_input',
): BuilderEdge {
  return {
    id,
    source,
    target,
    type: 'scenario',
    sourceHandle: buttonId ? buttonHandleId(buttonId) : DEFAULT_SOURCE_HANDLE,
    targetHandle: TARGET_HANDLE,
    data: { mode, intent: null },
  }
}

function scenario(): BuilderGraph {
  return {
    nodes: [
      node('start', {
        text: 'Здравствуйте! Выберите тему',
        buttons: [
          { id: 'b1', label: 'Записаться' },
          { id: 'b2', label: 'Цены' },
        ],
      }),
      node('n2', {
        text: 'Оставьте контакт',
        buttons: [{ id: 'b3', label: 'Позвоните мне' }],
      }),
      node('n4', { text: 'Спасибо! Мы свяжемся с вами' }),
    ],
    edges: [edge('e1', 'start', 'n2', 'b1'), edge('e3', 'n2', 'n4', 'b3')],
    startNodeId: 'start',
    fallbackNodeId: null,
  }
}

function renderChat(graph: BuilderGraph = scenario()) {
  return render(<ScenarioTestChat open onOpenChange={() => {}} graph={graph} />)
}

describe('ScenarioTestChat', () => {
  it('показывает стартовую ноду и её кнопки', async () => {
    renderChat()

    const dialog = await screen.findByRole('dialog')
    expect(within(dialog).getByText('Здравствуйте! Выберите тему')).toBeInTheDocument()
    expect(within(dialog).getByRole('button', { name: 'Записаться' })).toBeInTheDocument()
    expect(within(dialog).getByText('Текущая нода: start')).toBeInTheDocument()
  })

  it('переходит по нажатию кнопки к следующей ноде', async () => {
    const user = userEvent.setup()
    renderChat()

    const dialog = await screen.findByRole('dialog')
    await user.click(within(dialog).getByRole('button', { name: 'Записаться' }))

    expect(within(dialog).getByText('Оставьте контакт')).toBeInTheDocument()
    expect(within(dialog).getByText('Текущая нода: n2')).toBeInTheDocument()
    expect(within(dialog).queryByRole('button', { name: 'Записаться' })).not.toBeInTheDocument()
  })

  it('идёт по смыслу свободного сообщения', async () => {
    const user = userEvent.setup()
    renderChat()

    const dialog = await screen.findByRole('dialog')
    await user.type(within(dialog).getByLabelText('Сообщение сценарию'), 'хочу записаться')
    await user.click(within(dialog).getByRole('button', { name: 'Отправить' }))

    expect(within(dialog).getByText('Оставьте контакт')).toBeInTheDocument()
  })

  it('показывает конец ветки и сбрасывает диалог', async () => {
    const user = userEvent.setup()
    renderChat()

    const dialog = await screen.findByRole('dialog')
    await user.click(within(dialog).getByRole('button', { name: 'Записаться' }))
    await user.click(within(dialog).getByRole('button', { name: 'Позвоните мне' }))

    expect(
      within(dialog).getByText('Ветка завершена: у ноды нет исходящих связей и кнопок.'),
    ).toBeInTheDocument()
    expect(within(dialog).getByText(/Ветка завершена — нажмите «Сбросить»/)).toBeInTheDocument()
    expect(within(dialog).getByLabelText('Сообщение сценарию')).toBeDisabled()

    await user.click(within(dialog).getByRole('button', { name: 'Сбросить' }))

    expect(within(dialog).queryByText('Оставьте контакт')).not.toBeInTheDocument()
    expect(within(dialog).getByText('Текущая нода: start')).toBeInTheDocument()
  })
})
