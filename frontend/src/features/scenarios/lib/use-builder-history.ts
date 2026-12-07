import { useCallback, useReducer } from 'react'

import type { BuilderGraph } from './builder-graph'

const HISTORY_LIMIT = 80

type GraphUpdater = (graph: BuilderGraph) => BuilderGraph

interface HistoryState {
  graph: BuilderGraph
  past: BuilderGraph[]
  future: BuilderGraph[]
  dirty: boolean
}

type HistoryAction =
  | { type: 'commit'; updater: GraphUpdater }
  | { type: 'patch'; updater: GraphUpdater }
  | { type: 'sync'; updater: GraphUpdater }
  | { type: 'remember' }
  | { type: 'touch' }
  | { type: 'saved' }
  | { type: 'replace'; graph: BuilderGraph }
  | { type: 'undo' }
  | { type: 'redo' }

function pushPast(past: BuilderGraph[], graph: BuilderGraph): BuilderGraph[] {
  return [...past, graph].slice(-HISTORY_LIMIT)
}

function reducer(state: HistoryState, action: HistoryAction): HistoryState {
  switch (action.type) {
    case 'commit': {
      const next = action.updater(state.graph)
      if (next === state.graph) {
        return state
      }

      return {
        graph: next,
        past: pushPast(state.past, state.graph),
        future: [],
        dirty: true,
      }
    }
    case 'patch': {
      const next = action.updater(state.graph)
      return next === state.graph ? state : { ...state, graph: next, dirty: true }
    }
    case 'sync': {
      const next = action.updater(state.graph)
      return next === state.graph ? state : { ...state, graph: next }
    }
    case 'remember':
      return { ...state, past: pushPast(state.past, state.graph), future: [] }
    case 'touch':
      return { ...state, dirty: true }
    case 'saved':
      return { ...state, dirty: false }
    case 'replace':
      return { graph: action.graph, past: [], future: [], dirty: false }
    case 'undo': {
      const previous = state.past[state.past.length - 1]
      if (!previous) {
        return state
      }

      return {
        graph: previous,
        past: state.past.slice(0, -1),
        future: [state.graph, ...state.future].slice(0, HISTORY_LIMIT),
        dirty: true,
      }
    }
    case 'redo': {
      const [next, ...rest] = state.future
      if (!next) {
        return state
      }

      return {
        graph: next,
        past: pushPast(state.past, state.graph),
        future: rest,
        dirty: true,
      }
    }
    default:
      return state
  }
}

export interface BuilderHistory {
  graph: BuilderGraph
  dirty: boolean
  canUndo: boolean
  canRedo: boolean
  /** Изменение с записью в историю: добавление, удаление, правка свойств. */
  commit: (updater: GraphUpdater) => void
  /** Изменение без новой записи истории: набор текста, перетаскивание. */
  patch: (updater: GraphUpdater) => void
  /** Обновление позиций и выделения без пометки черновика изменённым. */
  sync: (updater: GraphUpdater) => void
  /** Запомнить состояние перед серией изменений (фокус поля, начало перетаскивания). */
  remember: () => void
  touch: () => void
  markSaved: () => void
  replace: (graph: BuilderGraph) => void
  undo: () => void
  redo: () => void
}

export function useBuilderHistory(initialGraph: BuilderGraph): BuilderHistory {
  const [state, dispatch] = useReducer(reducer, initialGraph, (graph) => ({
    graph,
    past: [],
    future: [],
    dirty: false,
  }))

  const commit = useCallback((updater: GraphUpdater) => {
    dispatch({ type: 'commit', updater })
  }, [])

  const patch = useCallback((updater: GraphUpdater) => {
    dispatch({ type: 'patch', updater })
  }, [])

  const sync = useCallback((updater: GraphUpdater) => {
    dispatch({ type: 'sync', updater })
  }, [])

  const remember = useCallback(() => {
    dispatch({ type: 'remember' })
  }, [])

  const touch = useCallback(() => {
    dispatch({ type: 'touch' })
  }, [])

  const markSaved = useCallback(() => {
    dispatch({ type: 'saved' })
  }, [])

  const replace = useCallback((graph: BuilderGraph) => {
    dispatch({ type: 'replace', graph })
  }, [])

  const undo = useCallback(() => {
    dispatch({ type: 'undo' })
  }, [])

  const redo = useCallback(() => {
    dispatch({ type: 'redo' })
  }, [])

  return {
    graph: state.graph,
    dirty: state.dirty,
    canUndo: state.past.length > 0,
    canRedo: state.future.length > 0,
    commit,
    patch,
    sync,
    remember,
    touch,
    markSaved,
    replace,
    undo,
    redo,
  }
}
