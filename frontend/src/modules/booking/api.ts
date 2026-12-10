import { request } from '@/shared/api/http-client'

import {
  mapAppointment,
  mapAppointmentDetail,
  mapAppointments,
  mapBookingSettings,
  mapSlot,
  mapSlotsResponse,
  toBookingSettingsDto,
  type AppointmentDetailDto,
  type AppointmentDto,
  type AppointmentsDto,
  type BookingSettingsDto,
  type SlotDto,
  type SlotsDto,
} from './model/mappers'
import type {
  Appointment,
  AppointmentDetail,
  AppointmentStatus,
  BookingSettings,
  Slot,
  SlotsResponse,
} from './model/types'
import { BOOKING_MODULE_KEY } from './model/types'

function modulePath(workspaceId: string, assistantId: string, suffix = ''): string {
  return `/workspaces/${workspaceId}/assistants/${assistantId}/modules/${BOOKING_MODULE_KEY}${suffix}`
}

function query(params: Record<string, string | undefined>): string {
  const search = new URLSearchParams()

  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== '') {
      search.set(key, value)
    }
  }

  const serialized = search.toString()
  return serialized ? `?${serialized}` : ''
}

export async function fetchBookingSettings(
  workspaceId: string,
  assistantId: string,
): Promise<BookingSettings> {
  const data = await request<BookingSettingsDto>(modulePath(workspaceId, assistantId, '/settings'))

  return mapBookingSettings(data)
}

export async function saveBookingSettings(
  workspaceId: string,
  assistantId: string,
  settings: BookingSettings,
): Promise<BookingSettings> {
  const data = await request<BookingSettingsDto>(
    modulePath(workspaceId, assistantId, '/settings'),
    { method: 'PUT', body: toBookingSettingsDto(settings) },
  )

  return mapBookingSettings(data)
}

export interface SlotsRange {
  dateFrom: string
  dateTo: string
}

export async function fetchSlots(
  workspaceId: string,
  assistantId: string,
  range: SlotsRange,
): Promise<SlotsResponse> {
  const data = await request<SlotsDto>(
    modulePath(
      workspaceId,
      assistantId,
      `/slots${query({
        date_from: range.dateFrom,
        date_to: range.dateTo,
      })}`,
    ),
  )

  return mapSlotsResponse(data)
}

export async function createSlot(
  workspaceId: string,
  assistantId: string,
  payload: { startsAt: string; endsAt?: string },
): Promise<Slot> {
  const data = await request<SlotDto>(modulePath(workspaceId, assistantId, '/slots'), {
    method: 'POST',
    body: { starts_at: payload.startsAt, ends_at: payload.endsAt },
  })

  return mapSlot(data)
}

export async function closeSlot(
  workspaceId: string,
  assistantId: string,
  slotId: string,
): Promise<Slot> {
  const data = await request<SlotDto>(
    modulePath(workspaceId, assistantId, `/slots/${slotId}/close`),
    { method: 'POST' },
  )

  return mapSlot(data)
}

export async function releaseSlot(
  workspaceId: string,
  assistantId: string,
  slotId: string,
): Promise<Slot> {
  const data = await request<SlotDto>(
    modulePath(workspaceId, assistantId, `/slots/${slotId}/release`),
    { method: 'POST' },
  )

  return mapSlot(data)
}

export interface AppointmentsFilter {
  status?: AppointmentStatus
  dateFrom?: string
  dateTo?: string
}

export async function fetchAppointments(
  workspaceId: string,
  assistantId: string,
  filter: AppointmentsFilter = {},
): Promise<Appointment[]> {
  const data = await request<AppointmentsDto>(
    modulePath(
      workspaceId,
      assistantId,
      `/appointments${query({
        status: filter.status,
        date_from: filter.dateFrom,
        date_to: filter.dateTo,
      })}`,
    ),
  )

  return mapAppointments(data)
}

export async function fetchAppointment(
  workspaceId: string,
  assistantId: string,
  appointmentId: string,
): Promise<AppointmentDetail> {
  const data = await request<AppointmentDetailDto>(
    modulePath(workspaceId, assistantId, `/appointments/${appointmentId}`),
  )

  return mapAppointmentDetail(data)
}

/** Отмена записи администратором: причина необязательна. */
export async function cancelAppointment(
  workspaceId: string,
  assistantId: string,
  appointmentId: string,
  reason?: string,
): Promise<Appointment> {
  const data = await request<AppointmentDto>(
    modulePath(workspaceId, assistantId, `/appointments/${appointmentId}/cancel`),
    {
      method: 'POST',
      body: { reason: reason?.trim() ? reason.trim() : undefined },
    },
  )

  return mapAppointment(data)
}

/** Ручное принятие чека: причина обязательна, запись становится боевой. */
export async function acceptReceiptReview(
  workspaceId: string,
  assistantId: string,
  appointmentId: string,
  reason: string,
): Promise<AppointmentDetail> {
  const data = await request<AppointmentDetailDto>(
    modulePath(workspaceId, assistantId, `/appointments/${appointmentId}/receipt/accept`),
    { method: 'POST', body: { reason: reason.trim() } },
  )

  return mapAppointmentDetail(data)
}
