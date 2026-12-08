import { lazy, Suspense } from 'react'
import { Navigate, Route, Routes } from 'react-router-dom'

import { FullScreenLoader } from './full-screen-loader'
import { GuestRoute, ProtectedRoute } from './protected-route'

const AppShell = lazy(() =>
  import('@/widgets/app-shell/app-shell').then((module) => ({ default: module.AppShell })),
)
const LoginPage = lazy(() =>
  import('@/pages/login').then((module) => ({ default: module.LoginPage })),
)
const RegisterPage = lazy(() =>
  import('@/pages/register').then((module) => ({ default: module.RegisterPage })),
)
const WorkspacesPage = lazy(() =>
  import('@/pages/workspaces').then((module) => ({ default: module.WorkspacesPage })),
)
const WorkspacePage = lazy(() =>
  import('@/pages/workspace').then((module) => ({ default: module.WorkspacePage })),
)
const AssistantPage = lazy(() =>
  import('@/pages/assistant').then((module) => ({ default: module.AssistantPage })),
)
const ModulesPage = lazy(() =>
  import('@/pages/modules').then((module) => ({ default: module.ModulesPage })),
)
const ModulePage = lazy(() =>
  import('@/pages/module-page').then((module) => ({ default: module.ModulePage })),
)
const ScenarioPage = lazy(() =>
  import('@/pages/scenario').then((module) => ({ default: module.ScenarioPage })),
)
const InvitePage = lazy(() =>
  import('@/pages/invite').then((module) => ({ default: module.InvitePage })),
)
const AdminPage = lazy(() =>
  import('@/pages/admin').then((module) => ({ default: module.AdminPage })),
)
const ConfirmEmailPage = lazy(() =>
  import('@/pages/confirm-email').then((module) => ({ default: module.ConfirmEmailPage })),
)
const NotFoundPage = lazy(() =>
  import('@/pages/not-found').then((module) => ({ default: module.NotFoundPage })),
)

export function AppRoutes() {
  return (
    <Suspense fallback={<FullScreenLoader />}>
      <Routes>
        <Route path="/invite/:token" element={<InvitePage />} />
        <Route path="/confirm-email/:token" element={<ConfirmEmailPage />} />

        <Route element={<GuestRoute />}>
          <Route path="/login" element={<LoginPage />} />
          <Route path="/register" element={<RegisterPage />} />
        </Route>

        <Route element={<ProtectedRoute />}>
          <Route element={<AppShell />}>
            <Route index element={<Navigate to="/workspaces" replace />} />
            <Route path="/workspaces" element={<WorkspacesPage />} />
            <Route path="/workspaces/:workspaceId" element={<WorkspacePage />} />
            <Route
              path="/workspaces/:workspaceId/assistants/:assistantId"
              element={<AssistantPage />}
            />
            <Route path="/workspaces/:workspaceId/modules" element={<ModulesPage />} />
            <Route path="/workspaces/:workspaceId/m/:moduleKey/:pageKey" element={<ModulePage />} />
            <Route
              path="/workspaces/:workspaceId/scenarios/:scenarioId"
              element={<ScenarioPage />}
            />
            <Route path="/admin" element={<AdminPage />} />
          </Route>
        </Route>

        <Route path="*" element={<NotFoundPage />} />
      </Routes>
    </Suspense>
  )
}
