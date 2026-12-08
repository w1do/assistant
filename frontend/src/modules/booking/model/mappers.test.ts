import { describe, expect, it } from 'vitest'

import { appointmentEventLabels, appointmentStatusLabels, type BookingSettings } from './types'
import {
  mapAppointmentEvent,
  mapAppointmentStatus,
  mapBookingSettings,
  toBookingSettingsDto,
  type BookingSettingsDto,
} from './mappers'

const SETTINGS_DTO: BookingSettingsDto = {
  timezone: 'Europe/Moscow',
  slot_duration_minutes: 30,
  work_days: [0, 2, 4],
  work_start: '09:00',
  work_end: '18:00',
  breaks: [{ start: '13:00', end: '14:00' }],
  horizon_days: 14,
  pending_reminder_minutes: 15,
  client_reminder_enabled: true,
  client_reminder_hours: 2,
  auto_release_enabled: false,
}

describe('мапперы настроек записи', () => {
  it('переносит auto_release_enabled туда и обратно', () => {
    const settings = mapBookingSettings(SETTINGS_DTO)

    expect(settings.autoReleaseEnabled).toBe(false)
    expect(toBookingSettingsDto(settings).auto_release_enabled).toBe(false)

    const enabled = mapBookingSettings({ ...SETTINGS_DTO, auto_release_enabled: true })

    expect(enabled.autoReleaseEnabled).toBe(true)
    expect(toBookingSettingsDto(enabled).auto_release_enabled).toBe(true)
  })

  it('возвращает настройки без потерь после обратного маппинга', () => {
    const settings: BookingSettings = mapBookingSettings(SETTINGS_DTO)

    expect(mapBookingSettings(toBookingSettingsDto(settings))).toEqual(settings)
  })

  it('включает автоосвобождение, если сервер поле не прислал', () => {
    const dto = {
      ...SETTINGS_DTO,
      auto_release_enabled: undefined,
    } as unknown as BookingSettingsDto

    expect(mapBookingSettings(dto).autoReleaseEnabled).toBe(true)
  })
})

describe('статус и событие «Завершена»', () => {
  it('узнаёт статус completed и подписывает его по-русски', () => {
    expect(mapAppointmentStatus('completed')).toBe('completed')
    expect(appointmentStatusLabels.completed).toBe('Завершена')
  })

  it('узнаёт событие completed и подписывает его по-русски', () => {
    const event = mapAppointmentEvent({
      id: 'e1',
      kind: 'completed',
      actor: 'system',
      actor_user_id: null,
      payload: null,
      created_at: '2026-03-10T07:00:00.000Z',
    })

    expect(event.kind).toBe('completed')
    expect(appointmentEventLabels.completed).toBe('Запись завершена')
  })
})
