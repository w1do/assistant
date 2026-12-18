import { lazy, Suspense, type ReactNode } from 'react'
import { Navigate, Route, Routes } from 'react-router-dom'

import { ErrorBoundary } from '@/shared/ui/error-boundary'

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

function PageBoundary({ children }: { children: ReactNode }) {
  return (
    <ErrorBoundary>
      <Suspense fallback={<FullScreenLoader />}>{children}</Suspense>
    </ErrorBoundary>
  )
}

export function AppRoutes() {
  return (
    <Suspense fallback={<FullScreenLoader />}>
      <Routes>
        <Route
          path="/invite/:token"
          element={
            <PageBoundary>
              <InvitePage />
            </PageBoundary>
          }
        />
        <Route
          path="/confirm-email/:token"
          element={
            <PageBoundary>
              <ConfirmEmailPage />
            </PageBoundary>
          }
        />

        <Route element={<GuestRoute />}>
          <Route
            path="/login"
            element={
              <PageBoundary>
                <LoginPage />
              </PageBoundary>
            }
          />
          <Route
            path="/register"
            element={
              <PageBoundary>
                <RegisterPage />
              </PageBoundary>
            }
          />
        </Route>

        <Route element={<ProtectedRoute />}>
          <Route element={<AppShell />}>
            <Route index element={<Navigate to="/workspaces" replace />} />
            <Route
              path="/workspaces"
              element={
                <PageBoundary>
                  <WorkspacesPage />
                </PageBoundary>
              }
            />
            <Route
              path="/workspaces/:workspaceId"
              element={
                <PageBoundary>
                  <WorkspacePage />
                </PageBoundary>
              }
            />
            <Route
              path="/workspaces/:workspaceId/assistants/:assistantId"
              element={
                <PageBoundary>
                  <AssistantPage />
                </PageBoundary>
              }
            />
            <Route
              path="/workspaces/:workspaceId/modules"
              element={
                <PageBoundary>
                  <ModulesPage />
                </PageBoundary>
              }
            />
            <Route
              path="/workspaces/:workspaceId/m/:moduleKey/:pageKey"
              element={
                <PageBoundary>
                  <ModulePage />
                </PageBoundary>
              }
            />
            <Route
              path="/workspaces/:workspaceId/scenarios/:scenarioId"
              element={
                <PageBoundary>
                  <ScenarioPage />
                </PageBoundary>
              }
            />
            <Route
              path="/admin"
              element={
                <PageBoundary>
                  <AdminPage />
                </PageBoundary>
              }
            />
          </Route>
        </Route>

        <Route
          path="*"
          element={
            <PageBoundary>
              <NotFoundPage />
            </PageBoundary>
          }
        />
      </Routes>
    </Suspense>
  )
}
