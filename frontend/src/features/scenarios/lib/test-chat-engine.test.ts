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
} from './builder-graph'
import {
  TEST_CHAT_CYCLE_MESSAGE,
  TEST_CHAT_END_MESSAGE,
  TEST_CHAT_NO_MATCH_MESSAGE,
  TEST_CHAT_NO_START_MESSAGE,
  lastAssistantMessage,
  matchScore,
  pressTestChatButton,
  resetTestChat,
  sendTestChatMessage,
  startTestChat,
  testChatNoEdgeMessage,
} from './test-chat-engine'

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
      node('n3', { text: 'Цены на услуги: от 1000 ₽' }),
      node('n4', { text: 'Спасибо! Мы свяжемся с вами' }),
      node('n5', { text: 'Запись через сайт' }),
    ],
    edges: [
      edge('e1', 'start', 'n2', 'b1'),
      edge('e2', 'start', 'n3', 'b2'),
      edge('e3', 'n2', 'n4', 'b3'),
      edge('e4', 'n3', 'n5'),
    ],
    startNodeId: 'start',
    fallbackNodeId: null,
  }
}

describe('startTestChat', () => {
  it('показывает стартовую ноду с её кнопками', () => {
    const state = startTestChat(scenario())

    expect(state.status).toBe('await_input')
    expect(state.currentNodeId).toBe('start')
    expect(state.messages).toHaveLength(1)
    expect(state.messages[0]).toMatchObject({
      speaker: 'assistant',
      nodeId: 'start',
      text: 'Здравствуйте! Выберите тему',
    })
    expect(state.messages[0]?.buttons.map((button) => button.id)).toEqual(['b1', 'b2'])
  })

  it('проходит связи «Продолжить сразу» без ответа пользователя', () => {
    const graph: BuilderGraph = {
      nodes: [node('start', { text: 'Шаг 1' }), node('n2', { text: 'Шаг 2' }), node('n3')],
      edges: [edge('e1', 'start', 'n2', null, 'continue'), edge('e2', 'n2', 'n3')],
      startNodeId: 'start',
      fallbackNodeId: null,
    }

    const state = startTestChat(graph)
    expect(state.messages.map((message) => message.text)).toEqual(['Шаг 1', 'Шаг 2'])
    expect(state.currentNodeId).toBe('n2')
    expect(state.status).toBe('await_input')
  })

  it('останавливает зацикленные автоматические переходы', () => {
    const graph: BuilderGraph = {
      nodes: [node('start', { text: 'Привет' })],
      edges: [edge('e1', 'start', 'start', null, 'continue')],
      startNodeId: 'start',
      fallbackNodeId: null,
    }

    const state = startTestChat(graph)
    expect(state.status).toBe('ended')
    expect(state.messages.at(-1)).toMatchObject({
      speaker: 'system',
      text: TEST_CHAT_CYCLE_MESSAGE,
    })
  })

  it('сообщает об отсутствии или пропаже стартовой ноды', () => {
    const withoutStart = startTestChat({ ...scenario(), startNodeId: null })
    expect(withoutStart.status).toBe('ended')
    expect(withoutStart.messages).toEqual([
      expect.objectContaining({ speaker: 'system', text: TEST_CHAT_NO_START_MESSAGE }),
    ])

    const missing = startTestChat({ ...scenario(), startNodeId: 'ghost' })
    expect(missing.messages[0]?.text).toContain('ghost')
  })

  it('показывает действие ноды', () => {
    const graph: BuilderGraph = {
      nodes: [node('start', { text: 'Передаю оператору', action: 'handoff' })],
      edges: [],
      startNodeId: 'start',
      fallbackNodeId: null,
    }

    const state = startTestChat(graph)
    expect(state.messages[0]).toMatchObject({ action: 'handoff', buttons: [] })
  })
})

describe('pressTestChatButton', () => {
  it('переходит по связи с condition.button_id', () => {
    const graph = scenario()
    const state = pressTestChatButton(startTestChat(graph), graph, 'b1')

    expect(state.currentNodeId).toBe('n2')
    expect(state.messages.slice(1)).toEqual([
      expect.objectContaining({ speaker: 'user', text: 'Записаться' }),
      expect.objectContaining({ speaker: 'assistant', nodeId: 'n2', text: 'Оставьте контакт' }),
    ])
  })

  it('сообщает, что у кнопки нет исходящей связи', () => {
    const graph: BuilderGraph = {
      nodes: [
        node('start', {
          text: 'Привет',
          buttons: [{ id: 'b1', label: 'Кнопка' }],
        }),
      ],
      edges: [],
      startNodeId: 'start',
      fallbackNodeId: null,
    }

    const state = pressTestChatButton(startTestChat(graph), graph, 'b1')
    expect(state.messages.at(-1)).toMatchObject({
      speaker: 'system',
      text: testChatNoEdgeMessage('Кнопка'),
    })
    expect(state.status).toBe('await_input')
    expect(state.currentNodeId).toBe('start')
  })

  it('показывает конец ветки и не реагирует после завершения', () => {
    const graph = scenario()
    const state = pressTestChatButton(
      pressTestChatButton(startTestChat(graph), graph, 'b1'),
      graph,
      'b3',
    )

    expect(state.currentNodeId).toBe('n4')
    expect(state.status).toBe('ended')
    expect(state.messages.at(-1)).toMatchObject({
      speaker: 'system',
      text: TEST_CHAT_END_MESSAGE,
    })
    expect(pressTestChatButton(state, graph, 'b1')).toBe(state)
  })
})

describe('sendTestChatMessage', () => {
  it('идёт по кнопке, если текст на неё похож', () => {
    const graph = scenario()
    const state = sendTestChatMessage(startTestChat(graph), graph, 'хочу записаться')

    expect(state.currentNodeId).toBe('n2')
    expect(state.messages.at(-2)).toMatchObject({ speaker: 'user', text: 'хочу записаться' })
  })

  it('идёт по смыслу к ноде, чей текст совпал', () => {
    const graph = scenario()
    const state = sendTestChatMessage(
      pressTestChatButton(startTestChat(graph), graph, 'b2'),
      graph,
      'хочу запись через сайт',
    )

    expect(state.currentNodeId).toBe('n5')
  })

  it('остаётся на ноде, если совпадений нет', () => {
    const graph = scenario()
    const state = sendTestChatMessage(
      pressTestChatButton(startTestChat(graph), graph, 'b2'),
      graph,
      'погода на завтра',
    )

    expect(state.currentNodeId).toBe('n3')
    expect(state.messages.at(-1)).toMatchObject({
      speaker: 'system',
      text: TEST_CHAT_NO_MATCH_MESSAGE,
    })
  })

  it('предпочитает кнопку при равном совпадении со смыслом', () => {
    const graph: BuilderGraph = {
      nodes: [
        node('start', {
          text: 'Привет',
          buttons: [{ id: 'b1', label: 'Услуги' }],
        }),
        node('n1', { text: 'Список услуг' }),
        node('n2', { text: 'Услуги для бизнеса' }),
      ],
      edges: [edge('e1', 'start', 'n1', 'b1'), edge('e2', 'start', 'n2')],
      startNodeId: 'start',
      fallbackNodeId: null,
    }

    const state = sendTestChatMessage(startTestChat(graph), graph, 'услуги')
    expect(state.currentNodeId).toBe('n1')
  })

  it('игнорирует пустое сообщение', () => {
    const graph = scenario()
    const state = startTestChat(graph)
    expect(sendTestChatMessage(state, graph, '   ')).toBe(state)
  })
})

describe('resetTestChat', () => {
  it('начинает диалог заново', () => {
    const graph = scenario()
    const played = pressTestChatButton(startTestChat(graph), graph, 'b1')
    expect(resetTestChat(graph)).toEqual(startTestChat(graph))
    expect(played.messages.length).toBeGreaterThan(startTestChat(graph).messages.length)
  })
})

describe('matchScore', () => {
  it('ранжирует точное совпадение выше подстроки и общих слов', () => {
    expect(matchScore('Записаться', 'Записаться')).toBe(100)
    expect(matchScore('хочу записаться', 'Записаться')).toBe(70)
    expect(matchScore('Нужна запись', 'Записаться')).toBeGreaterThan(0)
    expect(matchScore('Нужна запись', 'Записаться')).toBeLessThan(70)
    expect(matchScore('погода', 'Записаться')).toBe(0)
    expect(matchScore('', 'Записаться')).toBe(0)
  })
})

describe('lastAssistantMessage', () => {
  it('возвращает последний ответ ассистента', () => {
    const graph = scenario()
    const state = pressTestChatButton(startTestChat(graph), graph, 'b1')
    expect(lastAssistantMessage(state)).toMatchObject({ nodeId: 'n2' })
  })
})
