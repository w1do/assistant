import type { NodeProps } from '@xyflow/react'
import type { LucideIcon } from 'lucide-react'
import type { ComponentType, LazyExoticComponent } from 'react'

/** Пропсы, которые ядро передаёт во вкладку модуля в карточке ассистента. */
export interface ModuleAssistantTabProps {
  workspaceId: string
  assistantId: string
  /** Владелец или админ проекта: вкладка может менять данные. */
  canEdit: boolean
}

/** Пропсы секции настроек модуля во вкладке «Модули» ассистента. */
export interface ModuleAssistantSettingsProps {
  workspaceId: string
  assistantId: string
  /** Настройки модуля у ассистента, сохранённые на сервере. */
  settings: Record<string, unknown>
  canEdit: boolean
  /** Сохраняет настройки модуля у ассистента. */
  onSave: (settings: Record<string, unknown>) => Promise<void>
}

export interface ModuleAssistantTab {
  id: string
  label: string
  component: LazyExoticComponent<ComponentType<ModuleAssistantTabProps>>
}

/** Пропсы редактора данных ноды модуля в панели свойств сценария. */
export interface ModuleScenarioNodeEditorProps {
  /** Данные ноды: поля ядра и собственные поля модуля. */
  data: Record<string, unknown>
  /** Патч данных ноды: панель кладёт изменение в историю графа. */
  onChange: (patch: Record<string, unknown>) => void
  canEdit: boolean
}

export interface ModuleScenarioNode {
  /** Тип ноды в графе сценария: ядро сохраняет его как есть. */
  type: string
  label: string
  /** Компонент ноды для холста сценариев. */
  component: ComponentType<NodeProps>
  /** Данные новой ноды; ядро добавит к ним текст ответа, кнопки и действие. */
  createData: () => Record<string, unknown>
  /** Редактор данных ноды в панели свойств; без него панель показывает подсказку. */
  editor?: ComponentType<ModuleScenarioNodeEditorProps>
  /** Пункт палитры добавления нод. */
  palette: {
    icon?: LucideIcon
    description: string
  }
}

export interface ModuleWorkspacePage {
  id: string
  label: string
  /** Путь внутри панели, например /workspaces/:workspaceId/booking. */
  path: string
  component: LazyExoticComponent<ComponentType>
}

/** Модуль с объявленными страницами уровня проекта — пункт навигации панели. */
export interface ModuleWorkspaceNavigation {
  module: FrontendModule
  pages: ModuleWorkspacePage[]
}

/**
 * Контракт фронтенд-части модуля. Модуль подключается одной строкой в src/modules/index.ts,
 * а видимость его частей определяется данными API: модуль установлен на проект и включён
 * у ассистента.
 */
export interface FrontendModule {
  /** Ключ модуля из каталога API. */
  key: string
  /** Иконка модуля в навигации панели; без неё ядро рисует нейтральную. */
  icon?: LucideIcon
  assistantTabs?: ModuleAssistantTab[]
  assistantSettings?: LazyExoticComponent<ComponentType<ModuleAssistantSettingsProps>>
  scenarioNodes?: ModuleScenarioNode[]
  workspacePages?: ModuleWorkspacePage[]
}

/** Типы нод ядра: модуль не может их переопределить. */
export const CORE_SCENARIO_NODE_TYPES = ['start', 'message', 'fallback'] as const

/** Модули реестра, выбранные по ключам из API; порядок регистрации сохраняется. */
export function selectModules(
  modules: readonly FrontendModule[],
  keys: readonly string[],
): FrontendModule[] {
  const selected = new Set(keys)
  return modules.filter((module) => selected.has(module.key))
}

/** Вкладки модулей без пересечений с вкладками ядра и между собой. */
export function collectAssistantTabs(
  modules: readonly FrontendModule[],
  reservedIds: readonly string[] = [],
): ModuleAssistantTab[] {
  const used = new Set(reservedIds)
  const tabs: ModuleAssistantTab[] = []

  for (const module of modules) {
    for (const tab of module.assistantTabs ?? []) {
      if (used.has(tab.id)) {
        continue
      }
      used.add(tab.id)
      tabs.push(tab)
    }
  }

  return tabs
}

/** Ноды сценариев модулей без пересечений с типами ядра и между собой. */
export function collectScenarioNodes(
  modules: readonly FrontendModule[],
  reservedTypes: readonly string[] = CORE_SCENARIO_NODE_TYPES,
): ModuleScenarioNode[] {
  const used = new Set<string>(reservedTypes)
  const nodes: ModuleScenarioNode[] = []

  for (const module of modules) {
    for (const node of module.scenarioNodes ?? []) {
      if (used.has(node.type)) {
        continue
      }
      used.add(node.type)
      nodes.push(node)
    }
  }

  return nodes
}

/** Фронтенд-часть модуля по ключу из API. */
export function findModule(
  modules: readonly FrontendModule[],
  key: string,
): FrontendModule | undefined {
  return modules.find((module) => module.key === key)
}

/**
 * Модули со страницами уровня проекта: только установленные на проект ключи и только
 * те, у которых в сборке панели объявлены `workspacePages`.
 */
export function collectModuleNavigation(
  modules: readonly FrontendModule[],
  installedKeys: readonly string[],
): ModuleWorkspaceNavigation[] {
  const installed = new Set(installedKeys)

  return modules.flatMap((module) =>
    installed.has(module.key) && module.workspacePages && module.workspacePages.length > 0
      ? [{ module, pages: module.workspacePages }]
      : [],
  )
}

/** Адрес страницы модуля: модуль объявляет `path` с подстановкой `:workspaceId`. */
export function workspacePageHref(page: ModuleWorkspacePage, workspaceId: string): string {
  return page.path.replace(':workspaceId', workspaceId)
}
