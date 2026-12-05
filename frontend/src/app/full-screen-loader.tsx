import { Skeleton } from '@/shared/ui/skeleton'

interface FullScreenLoaderProps {
  label?: string
}

export function FullScreenLoader({ label = 'Загружаем интерфейс…' }: FullScreenLoaderProps) {
  return (
    <div
      className="flex min-h-dvh flex-col items-center justify-center gap-6 px-4"
      role="status"
      aria-live="polite"
    >
      <div className="w-full max-w-sm space-y-5">
        <div className="flex items-center gap-3">
          <Skeleton className="size-11 rounded-2xl" />
          <div className="flex-1 space-y-2">
            <Skeleton className="h-4 w-32" />
            <Skeleton className="h-3 w-20" />
          </div>
        </div>
        <Skeleton className="h-28 rounded-3xl" />
        <div className="grid grid-cols-2 gap-3">
          <Skeleton className="h-20 rounded-2xl" />
          <Skeleton className="h-20 rounded-2xl" />
        </div>
      </div>
      <p className="text-sm text-muted-foreground">{label}</p>
    </div>
  )
}
