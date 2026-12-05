import {
  CircleCheckIcon,
  InfoIcon,
  Loader2Icon,
  OctagonXIcon,
  TriangleAlertIcon,
} from 'lucide-react'
import type { CSSProperties } from 'react'
import { Toaster as Sonner, type ToasterProps } from 'sonner'

const Toaster = (props: ToasterProps) => {
  return (
    <Sonner
      theme="dark"
      position="top-center"
      offset={80}
      className="toaster group"
      icons={{
        success: <CircleCheckIcon className="size-4 text-success" />,
        info: <InfoIcon className="size-4 text-primary" />,
        warning: <TriangleAlertIcon className="size-4 text-warning" />,
        error: <OctagonXIcon className="size-4 text-destructive" />,
        loading: <Loader2Icon className="size-4 animate-spin" />,
      }}
      toastOptions={{
        classNames: {
          toast:
            'glass-panel !rounded-2xl !border-white/12 !text-foreground !shadow-[0_30px_80px_-40px_rgba(0,0,0,0.9)] !backdrop-blur-2xl',
          title: '!text-sm !font-medium !text-foreground',
          description: '!text-xs !text-muted-foreground',
          actionButton: '!bg-primary !text-primary-foreground',
          cancelButton: '!bg-white/10 !text-foreground',
          closeButton: '!border-white/12 !bg-white/10 !text-foreground hover:!bg-white/15',
          success: '!border-success/30',
          error: '!border-destructive/35',
          warning: '!border-warning/30',
          info: '!border-primary/30',
        },
      }}
      style={
        {
          '--normal-bg': 'oklch(0.21 0.024 266 / 92%)',
          '--normal-text': 'var(--foreground)',
          '--normal-border': 'oklch(1 0 0 / 12%)',
          '--border-radius': '1rem',
          '--width': '24rem',
        } as CSSProperties
      }
      {...props}
    />
  )
}

export { Toaster }
