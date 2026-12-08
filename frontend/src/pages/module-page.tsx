import { Puzzle } from 'lucide-react'
import { Suspense } from 'react'
import { Link, useParams } from 'react-router-dom'

import { isModuleInstalled } from '@/entities/module'
import { useWorkspaceModules } from '@/features/modules/hooks'
import { findModule, registeredModules } from '@/modules'
import { Button } from '@/shared/ui/button'
import { EmptyState } from '@/shared/ui/empty-state'
import { Skeleton } from '@/shared/ui/skeleton'

/**
 * Страница модуля уровня проекта (`workspacePages`): ядро не знает имён модулей, поэтому
 * по ключам из адреса берёт часть фронтенд-реестра. Модуль не установлен или страницы нет
 * в сборке — понятная заглушка вместо пустого экрана.
 */
export function ModulePage() {
  const { workspaceId, moduleKey, pageKey } = useParams<{
    workspaceId: string
    moduleKey: string
    pageKey: string
  }>()
  const modulesQuery = useWorkspaceModules(workspaceId)

  if (!workspaceId || !moduleKey || !pageKey) {
    return (
      <EmptyState
        icon={Puzzle}
        title="Страница модуля не найдена"
        description="В адресе нет проекта, модуля или страницы."
        action={
          <Button asChild variant="outline">
            <Link to="/workspaces">Все проекты</Link>
          </Button>
        }
      />
    )
  }

  const catalogModule = modulesQuery.data?.find((module) => module.key === moduleKey)
  const frontendModule = findModule(registeredModules, moduleKey)
  const page = frontendModule?.workspacePages?.find((item) => item.id === pageKey)

  if (modulesQuery.isPending) {
    return (
      <div className="space-y-4" aria-busy="true">
        <Skeleton className="h-8 w-56" />
        <Skeleton className="h-64 rounded-3xl" />
      </div>
    )
  }

  if (!catalogModule || !isModuleInstalled(catalogModule) || !page) {
    return (
      <EmptyState
        icon={Puzzle}
        title="Страница модуля недоступна"
        description={
          catalogModule && !isModuleInstalled(catalogModule)
            ? `Модуль «${catalogModule.name}» не установлен на проект. Установите его в каталоге модулей — и страница появится в боковой панели.`
            : 'Такой страницы нет в сборке панели: проверьте каталог модулей и версию модуля.'
        }
        action={
          <Button asChild variant="outline">
            <Link to={`/workspaces/${workspaceId}/modules`}>Каталог модулей</Link>
          </Button>
        }
      />
    )
  }

  return (
    <Suspense fallback={<Skeleton className="h-64 rounded-3xl" />}>
      <page.component />
    </Suspense>
  )
}
