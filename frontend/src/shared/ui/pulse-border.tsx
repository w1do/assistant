import { motion, useReducedMotion } from 'motion/react'
import type { ReactNode } from 'react'

import { cn } from '@/shared/lib/cn'

export interface PulseBorderProps {
  children: ReactNode
  className?: string
  innerClassName?: string
  /** Радиус скругления обводки. */
  radius?: number | string
  /** Цвет бегущего свечения, любой CSS-цвет. */
  color?: string
  /** Длительность полного оборота свечения в секундах. */
  speed?: number
  /** Яркость обводки и ореола: 0…1. */
  intensity?: number
  /** Выключить анимацию, оставив статичную обводку. */
  active?: boolean
}

function buildGradient(color: string) {
  return `conic-gradient(from 0deg, transparent 0deg, color-mix(in oklab, ${color} 25%, transparent) 35deg, ${color} 78deg, color-mix(in oklab, ${color} 55%, transparent) 104deg, transparent 140deg)`
}

export function PulseBorder({
  children,
  className,
  innerClassName,
  radius = 24,
  color = '#8b7cff',
  speed = 6,
  intensity = 0.9,
  active = true,
}: PulseBorderProps) {
  const shouldReduceMotion = useReducedMotion()
  const animated = active && !shouldReduceMotion
  const radiusValue = typeof radius === 'number' ? `${radius}px` : radius
  const gradient = buildGradient(color)

  return (
    <div
      data-slot="pulse-border"
      className={cn('relative isolate p-[1.5px]', className)}
      style={{ borderRadius: radiusValue }}
    >
      <div
        aria-hidden
        className="pointer-events-none absolute inset-0 overflow-hidden"
        style={{ borderRadius: radiusValue }}
      >
        <div
          className="absolute inset-0"
          style={{
            borderRadius: radiusValue,
            background: `linear-gradient(135deg, ${color} 0%, transparent 42%, color-mix(in oklab, ${color} 45%, transparent) 100%)`,
            opacity: intensity * 0.4,
          }}
        />
        {animated ? (
          <motion.div
            className="absolute top-1/2 left-1/2 aspect-square w-[220%] -translate-x-1/2 -translate-y-1/2"
            style={{ background: gradient, opacity: intensity }}
            animate={{ rotate: 360 }}
            transition={{
              duration: Math.max(speed, 1),
              ease: 'linear',
              repeat: Infinity,
            }}
          >
            <div
              className="absolute inset-0 blur-3xl"
              style={{ background: gradient, opacity: 1 }}
            />
          </motion.div>
        ) : null}
      </div>

      <div
        className={cn(
          'relative z-10 h-full w-full overflow-hidden bg-white/[0.055] shadow-[inset_0_1px_0_rgba(255,255,255,0.1)] backdrop-blur-2xl',
          innerClassName,
        )}
        style={{ borderRadius: `calc(${radiusValue} - 1.5px)` }}
      >
        {children}
      </div>
    </div>
  )
}
