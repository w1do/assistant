import { ErrorBoundary } from '@/shared/ui/error-boundary'

import { AppRoutes } from './routes'

export function App() {
  return (
    <ErrorBoundary>
      <AppRoutes />
    </ErrorBoundary>
  )
}
