import type {
  AssistantModule,
  ModuleFrontendManifest,
  ModuleInstallation,
  ModuleInstallStatus,
  ModuleSource,
  WorkspaceModule,
} from './types'

export interface ModuleInstallationDto {
  version: string
  status: string
  error: string | null
  installed_at: string
  updated_at: string
}

export interface WorkspaceModuleDto {
  key: string
  name: string
  description: string
  source: string
  available_version: string
  core_api: string
  frontend: unknown
  scenario_nodes: string[]
  installed: ModuleInstallationDto | null
}

export interface AssistantModuleDto {
  key: string
  name: string
  enabled: boolean
  settings: Record<string, unknown> | null
  frontend: unknown
  scenario_nodes: string[]
}

const SOURCES: readonly ModuleSource[] = ['local', 'gitlab']
const STATUSES: readonly ModuleInstallStatus[] = [
  'installing',
  'installed',
  'failed',
  'uninstalled',
]

export function mapModuleSource(value: string): ModuleSource {
  return SOURCES.includes(value as ModuleSource) ? (value as ModuleSource) : 'gitlab'
}

export function mapModuleStatus(value: string): ModuleInstallStatus {
  return STATUSES.includes(value as ModuleInstallStatus)
    ? (value as ModuleInstallStatus)
    : 'uninstalled'
}

function mapFrontendManifest(value: unknown): ModuleFrontendManifest | null {
  if (value === null || typeof value !== 'object' || Array.isArray(value)) {
    return null
  }

  return value as ModuleFrontendManifest
}

function mapSettings(value: Record<string, unknown> | null | undefined): Record<string, unknown> {
  return value && typeof value === 'object' && !Array.isArray(value) ? value : {}
}

export function mapModuleInstallation(dto: ModuleInstallationDto): ModuleInstallation {
  return {
    version: dto.version,
    status: mapModuleStatus(dto.status),
    error: dto.error ?? null,
    installedAt: dto.installed_at,
    updatedAt: dto.updated_at,
  }
}

export function mapWorkspaceModule(dto: WorkspaceModuleDto): WorkspaceModule {
  return {
    key: dto.key,
    name: dto.name,
    description: dto.description ?? '',
    source: mapModuleSource(dto.source),
    availableVersion: dto.available_version ?? '',
    coreApi: dto.core_api ?? '',
    frontend: mapFrontendManifest(dto.frontend),
    scenarioNodes: dto.scenario_nodes ?? [],
    installed: dto.installed ? mapModuleInstallation(dto.installed) : null,
  }
}

export function mapAssistantModule(dto: AssistantModuleDto): AssistantModule {
  return {
    key: dto.key,
    name: dto.name,
    enabled: dto.enabled,
    settings: mapSettings(dto.settings),
    frontend: mapFrontendManifest(dto.frontend),
    scenarioNodes: dto.scenario_nodes ?? [],
  }
}
