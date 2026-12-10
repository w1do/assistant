import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import { BookingNodeEditor } from './booking-node-editor'

const DATA = {
  text: '',
  buttons: [],
  action: 'none',
  title: 'Записаться',
  ask_contact: true,
  success_text: 'Почти готово! Оплатите предоплату по реквизитам и пришлите чек сюда.',
}

describe('редактор ноды «Запись»', () => {
  it('отдаёт правки данных ноды патчем', () => {
    const onChange = vi.fn()
    render(<BookingNodeEditor data={DATA} canEdit onChange={onChange} />)

    fireEvent.change(screen.getByLabelText('Заголовок'), {
      target: { value: 'Выберите время' },
    })
    expect(onChange).toHaveBeenCalledWith({ title: 'Выберите время' })

    fireEvent.change(screen.getByLabelText('Сообщение после заявки'), {
      target: { value: 'Спасибо!' },
    })
    expect(onChange).toHaveBeenCalledWith({ success_text: 'Спасибо!' })
  })

  it('не даёт править данные без прав', () => {
    render(<BookingNodeEditor data={DATA} canEdit={false} onChange={vi.fn()} />)

    expect(screen.getByLabelText('Заголовок')).toBeDisabled()
    expect(screen.getByLabelText('Сообщение после заявки')).toBeDisabled()
    expect(screen.getByRole('switch', { name: 'Спрашивать пожелание' })).toBeDisabled()
  })
})
