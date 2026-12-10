import { describe, expect, it } from 'vitest'

import { appointmentEventLabels, appointmentStatusLabels, type BookingSettings } from './types'
import {
  mapAppointment,
  mapAppointmentEvent,
  mapAppointmentStatus,
  mapBookingSettings,
  toBookingSettingsDto,
  type AppointmentDto,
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
  prepayment_enabled: false,
  prepayment_amount: 0,
  payment_details: '',
  payment_recipient: '',
  payment_hold_minutes: 45,
  receipt_max_attempts: 5,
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

  it('берёт сроки предоплаты по умолчанию, если сервер их не прислал', () => {
    const dto = {
      ...SETTINGS_DTO,
      payment_hold_minutes: undefined,
      receipt_max_attempts: undefined,
    } as unknown as BookingSettingsDto

    const settings = mapBookingSettings(dto)

    expect(settings.paymentHoldMinutes).toBe(30)
    expect(settings.receiptMaxAttempts).toBe(3)
  })
})

describe('статус и событие «Услуга оказана»', () => {
  it('узнаёт статус completed и подписывает его по-русски', () => {
    expect(mapAppointmentStatus('completed')).toBe('completed')
    expect(appointmentStatusLabels.completed).toBe('Услуга оказана')
  })

  it('узнаёт событие completed и подписывает его по-русски', () => {
    const event = mapAppointmentEvent({
      id: 'e1',
      kind: 'completed',
      actor: 'system',
      actor_user_id: null,
      payload: {},
      created_at: '2026-03-10T07:00:00.000Z',
    })

    expect(event.kind).toBe('completed')
    expect(appointmentEventLabels.completed).toBe('Услуга оказана')
  })
})

describe('пометка «чек на проверке»', () => {
  const APPOINTMENT_DTO: AppointmentDto = {
    id: '9b7d0f42-2222-4c3e-8a1b-000000000001',
    status: 'awaiting_payment',
    client_name: 'Анна',
    client_contact: '+7 999 000-00-00',
    client_channel: 'telegram',
    slot: {
      id: '2c1f5a6e-1111-4a2b-9c3d-000000000002',
      starts_at: '2026-03-10T06:00:00Z',
      ends_at: '2026-03-10T07:00:00Z',
    },
    amount: 1500,
    payment_deadline: '2026-03-01T09:30:00Z',
    paid_at: null,
    receipt_attempts: 0,
    receipt_review: true,
    receipt_check: null,
    comment: null,
    created_at: '2026-03-01T08:00:00.000Z',
    updated_at: '2026-03-01T08:00:00.000Z',
  }

  it('переносит receipt_review в карточку записи', () => {
    expect(mapAppointment(APPOINTMENT_DTO).receiptReview).toBe(true)
  })

  it('считает запись без пометки проверенной автоматически', () => {
    const dto = { ...APPOINTMENT_DTO, receipt_review: undefined } as unknown as AppointmentDto

    expect(mapAppointment(dto).receiptReview).toBe(false)
  })

  it('подписывает события ручного разбора чека по-русски', () => {
    expect(
      mapAppointmentEvent({
        id: 'e2',
        kind: 'receipt_needs_review',
        actor: 'system',
        actor_user_id: null,
        payload: {},
        created_at: '2026-03-01T09:00:00.000Z',
      }).kind,
    ).toBe('receipt_needs_review')
    expect(appointmentEventLabels.receipt_needs_review).toBe('Чек на проверке')
    expect(appointmentEventLabels.receipt_accepted_manually).toBe('Чек принят вручную')
  })
})
