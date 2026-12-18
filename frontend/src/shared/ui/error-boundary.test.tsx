import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { lazy, Suspense, type ReactNode } from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { ErrorBoundary } from './error-boundary'

function ThrowingComponent(): never {
  throw new Error('Сбой рендера')
}

function ThrowingWithTrace(): never {
  const error = new Error('Сбой рендера') as Error & { traceId: string }
  error.traceId = 'trace-42'
  throw error
}

const originalLocation = window.location

function renderInBoundary(children: ReactNode) {
  return render(<ErrorBoundary>{children}</ErrorBoundary>)
}

describe('ErrorBoundary', () => {
  afterEach(() => {
    Object.defineProperty(window, 'location', {
      configurable: true,
      value: originalLocation,
    })
  })

  it('показывает экран ошибки при сбое рендера и логирует его один раз', () => {
    const consoleError = vi.spyOn(console, 'error').mockImplementation(() => {})

    renderInBoundary(<ThrowingComponent />)

    expect(screen.getByRole('heading', { name: 'Что-то пошло не так' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Перезагрузить страницу' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'На главную' })).toHaveAttribute('href', '/')
    expect(screen.queryByText(/Идентификатор ошибки/)).not.toBeInTheDocument()
    expect(
      consoleError.mock.calls.filter(([message]) => message === 'Ошибка интерфейса'),
    ).toHaveLength(1)
  })

  it('перезагружает страницу по кнопке', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    const reload = vi.fn()
    Object.defineProperty(window, 'location', {
      configurable: true,
      value: { ...originalLocation, reload },
    })
    const user = userEvent.setup()

    renderInBoundary(<ThrowingComponent />)
    await user.click(screen.getByRole('button', { name: 'Перезагрузить страницу' }))

    expect(reload).toHaveBeenCalledTimes(1)
  })

  it('показывает идентификатор ошибки, если он есть', () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})

    renderInBoundary(<ThrowingWithTrace />)

    expect(screen.getByText('trace-42')).toBeInTheDocument()
  })

  it('ловит ошибку загрузки lazy-компонента', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    const BrokenLazy = lazy(async () => {
      throw new Error('Чанк не загрузился')
    })

    renderInBoundary(
      <Suspense fallback={<span>Загрузка</span>}>
        <BrokenLazy />
      </Suspense>,
    )

    expect(await screen.findByRole('heading', { name: 'Что-то пошло не так' })).toBeInTheDocument()
  })

  it('рендерит нормальное дерево без ошибок', () => {
    renderInBoundary(<p>Содержимое страницы</p>)

    expect(screen.getByText('Содержимое страницы')).toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: 'Что-то пошло не так' })).not.toBeInTheDocument()
  })
})
