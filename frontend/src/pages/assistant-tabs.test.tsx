import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Settings2 } from 'lucide-react'
import { useState } from 'react'
import { describe, expect, it, vi } from 'vitest'

import { Tabs } from '@/shared/ui/tabs'

import { AssistantTabBar, type AssistantTabItem } from './assistant-tabs'

const PRIMARY: AssistantTabItem[] = [
  { value: 'settings', label: 'Настройки', icon: Settings2 },
  { value: 'scenarios', label: 'Сценарии' },
]

const SERVICE: AssistantTabItem[] = [
  { value: 'api', label: 'API-доступ' },
  { value: 'logs', label: 'Журнал запросов' },
]

function renderBar({
  value = 'settings',
  onChange = vi.fn(),
  moduleTabs = [],
}: {
  value?: string
  onChange?: (value: string) => void
  moduleTabs?: AssistantTabItem[]
} = {}) {
  function Harness() {
    const [current, setCurrent] = useState(value)

    return (
      <Tabs
        value={current}
        onValueChange={(next) => {
          setCurrent(next)
          onChange(next)
        }}
      >
        <AssistantTabBar
          value={current}
          onChange={(next) => {
            setCurrent(next)
            onChange(next)
          }}
          primary={PRIMARY}
          service={SERVICE}
          moduleTabs={moduleTabs}
          modulesValue="modules"
        />
      </Tabs>
    )
  }

  return render(<Harness />)
}

describe('AssistantTabBar: вкладки ассистента', () => {
  it('держит основные вкладки на виду, а служебные прячет в меню «Ещё»', async () => {
    const user = userEvent.setup()
    const onChange = vi.fn()
    renderBar({ onChange })

    expect(screen.getByRole('tab', { name: 'Настройки' })).toBeInTheDocument()
    expect(screen.getByRole('tab', { name: 'Сценарии' })).toBeInTheDocument()
    expect(screen.queryByRole('tab', { name: 'API-доступ' })).not.toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Ещё' }))

    expect(await screen.findByRole('menuitem', { name: 'API-доступ' })).toBeInTheDocument()
    expect(screen.getByRole('menuitem', { name: 'Журнал запросов' })).toBeInTheDocument()

    await user.click(screen.getByRole('menuitem', { name: 'API-доступ' }))

    expect(onChange).toHaveBeenCalledWith('api')
  })

  it('отражает активную служебную вкладку на кнопке меню', () => {
    renderBar({ value: 'logs' })

    expect(screen.getByRole('button', { name: 'Ещё: Журнал запросов' })).toBeInTheDocument()
  })

  it('показывает вкладки модулей и настройку модулей в меню «Модули»', async () => {
    const user = userEvent.setup()
    const onChange = vi.fn()
    renderBar({
      onChange,
      moduleTabs: [{ value: 'booking', label: 'Записи' }],
    })

    await user.click(screen.getByRole('button', { name: 'Модули' }))

    expect(await screen.findByRole('menuitem', { name: 'Записи' })).toBeInTheDocument()
    expect(screen.getByRole('menuitem', { name: 'Настройка модулей' })).toBeInTheDocument()

    await user.click(screen.getByRole('menuitem', { name: 'Записи' }))

    expect(onChange).toHaveBeenCalledWith('booking')
  })

  it('отражает активную вкладку модуля на кнопке меню', () => {
    renderBar({
      value: 'booking',
      moduleTabs: [{ value: 'booking', label: 'Записи' }],
    })

    expect(screen.getByRole('button', { name: 'Модули: Записи' })).toBeInTheDocument()
  })

  it('отражает вкладку настройки модулей на кнопке меню', () => {
    renderBar({ value: 'modules' })

    expect(screen.getByRole('button', { name: 'Модули: настройка' })).toBeInTheDocument()
  })

  it('подсказывает, что модули не включены, когда вкладок модулей нет', async () => {
    const user = userEvent.setup()
    renderBar()

    await user.click(screen.getByRole('button', { name: 'Модули' }))

    expect(await screen.findByText('Модули не включены')).toBeInTheDocument()
    expect(screen.getByRole('menuitem', { name: 'Настройка модулей' })).toBeInTheDocument()
  })
})
