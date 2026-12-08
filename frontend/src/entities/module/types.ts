export type ModuleSource = 'local' | 'gitlab'
export type ModuleInstallStatus = 'installing' | 'installed' | 'failed' | 'uninstalled'

export interface ModuleInstallation {
  version: string
  status: ModuleInstallStatus
  error: string | null
  installedAt: string
  updatedAt: string
}

/** Ключ фронтенд-части модуля: каталог `frontend/src/modules/<key>`. */
export type ModuleFrontendKey = string

/** Модуль в каталоге проекта: доступная версия и состояние установки. */
export interface WorkspaceModule {
  key: string
  name: string
  description: string
  source: ModuleSource
  availableVersion: string
  /** Версия контракта ядра, которую требует модуль (`core_api` в манифесте). */
  coreApi: number
  frontend: ModuleFrontendKey | null
  scenarioNodes: string[]
  installed: ModuleInstallation | null
}

/** Модуль в карточке ассистента: включён тумблером, настройки хранятся отдельно. */
export interface AssistantModule {
  key: string
  name: string
  enabled: boolean
  settings: Record<string, unknown>
  frontend: ModuleFrontendKey | null
  scenarioNodes: string[]
}

export const moduleSourceLabels: Record<ModuleSource, string> = {
  local: 'Локальный',
  gitlab: 'Закрытый GitLab',
}

export const moduleStatusLabels: Record<ModuleInstallStatus, string> = {
  installing: 'Устанавливается',
  installed: 'Установлен',
  failed: 'Ошибка установки',
  uninstalled: 'Не установлен',
}

/** Модуль установлен на проект и доступен ассистентам. */
export function isModuleInstalled(module: WorkspaceModule): boolean {
  return module.installed?.status === 'installed'
}

/** В каталоге появилась версия новее установленной. */
export function hasModuleUpdate(module: WorkspaceModule): boolean {
  return (
    isModuleInstalled(module) &&
    module.availableVersion.length > 0 &&
    module.installed?.version !== module.availableVersion
  )
}
