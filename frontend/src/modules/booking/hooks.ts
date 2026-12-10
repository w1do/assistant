import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import {
  acceptReceiptReview,
  cancelAppointment,
  closeSlot,
  createSlot,
  fetchAppointment,
  fetchAppointments,
  fetchBookingSettings,
  fetchSlots,
  releaseSlot,
  saveBookingSettings,
  type AppointmentsFilter,
} from './api'
import type { AppointmentStatus, BookingSettings } from './model/types'

export const bookingKeys = {
  all: ['booking'] as const,
  settings: (workspaceId: string, assistantId: string) =>
    [...bookingKeys.all, 'settings', workspaceId, assistantId] as const,
  slotsRoot: (workspaceId: string, assistantId: string) =>
    [...bookingKeys.all, 'slots', workspaceId, assistantId] as const,
  slots: (workspaceId: string, assistantId: string, dateFrom: string, dateTo: string) =>
    [...bookingKeys.slotsRoot(workspaceId, assistantId), dateFrom, dateTo] as const,
  appointmentsRoot: (workspaceId: string, assistantId: string) =>
    [...bookingKeys.all, 'appointments', workspaceId, assistantId] as const,
  appointments: (
    workspaceId: string,
    assistantId: string,
    status: AppointmentStatus | undefined,
    dateFrom: string,
    dateTo: string,
  ) =>
    [
      ...bookingKeys.appointmentsRoot(workspaceId, assistantId),
      status ?? 'all',
      dateFrom,
      dateTo,
    ] as const,
  appointment: (workspaceId: string, assistantId: string, appointmentId: string) =>
    [...bookingKeys.all, 'appointment', workspaceId, assistantId, appointmentId] as const,
}

export function useBookingSettings(workspaceId: string, assistantId: string) {
  return useQuery({
    queryKey: bookingKeys.settings(workspaceId, assistantId),
    queryFn: () => fetchBookingSettings(workspaceId, assistantId),
    enabled: Boolean(workspaceId && assistantId),
  })
}

export function useSaveBookingSettings(workspaceId: string, assistantId: string) {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (settings: BookingSettings) =>
      saveBookingSettings(workspaceId, assistantId, settings),
    onSuccess: (settings) => {
      queryClient.setQueryData(bookingKeys.settings(workspaceId, assistantId), settings)
      void queryClient.invalidateQueries({
        queryKey: bookingKeys.slotsRoot(workspaceId, assistantId),
      })
    },
  })
}

export function useBookingSlots(
  workspaceId: string,
  assistantId: string,
  dateFrom: string,
  dateTo: string,
) {
  return useQuery({
    queryKey: bookingKeys.slots(workspaceId, assistantId, dateFrom, dateTo),
    queryFn: () => fetchSlots(workspaceId, assistantId, { dateFrom, dateTo }),
    enabled: Boolean(workspaceId && assistantId && dateFrom && dateTo),
  })
}

export function useCreateSlot(workspaceId: string, assistantId: string) {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (payload: { startsAt: string; endsAt?: string }) =>
      createSlot(workspaceId, assistantId, payload),
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: bookingKeys.slotsRoot(workspaceId, assistantId),
      })
    },
  })
}

export function useCloseSlot(workspaceId: string, assistantId: string) {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (slotId: string) => closeSlot(workspaceId, assistantId, slotId),
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: bookingKeys.slotsRoot(workspaceId, assistantId),
      })
    },
  })
}

export function useReleaseSlot(workspaceId: string, assistantId: string) {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (slotId: string) => releaseSlot(workspaceId, assistantId, slotId),
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: bookingKeys.slotsRoot(workspaceId, assistantId),
      })
      void queryClient.invalidateQueries({
        queryKey: bookingKeys.appointmentsRoot(workspaceId, assistantId),
      })
    },
  })
}

export function useBookingAppointments(
  workspaceId: string,
  assistantId: string,
  filter: AppointmentsFilter = {},
) {
  const dateFrom = filter.dateFrom ?? ''
  const dateTo = filter.dateTo ?? ''

  return useQuery({
    queryKey: bookingKeys.appointments(workspaceId, assistantId, filter.status, dateFrom, dateTo),
    queryFn: () => fetchAppointments(workspaceId, assistantId, filter),
    enabled: Boolean(workspaceId && assistantId),
  })
}

export function useBookingAppointment(
  workspaceId: string,
  assistantId: string,
  appointmentId: string | null,
) {
  return useQuery({
    queryKey: bookingKeys.appointment(workspaceId, assistantId, appointmentId ?? ''),
    queryFn: () => fetchAppointment(workspaceId, assistantId, appointmentId as string),
    enabled: Boolean(workspaceId && assistantId && appointmentId),
  })
}

export interface CancelAppointmentVariables {
  appointmentId: string
  reason?: string
}

export function useCancelAppointment(workspaceId: string, assistantId: string) {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: ({ appointmentId, reason }: CancelAppointmentVariables) =>
      cancelAppointment(workspaceId, assistantId, appointmentId, reason),
    onSuccess: (appointment) => {
      void queryClient.invalidateQueries({
        queryKey: bookingKeys.appointment(workspaceId, assistantId, appointment.id),
      })
      void queryClient.invalidateQueries({
        queryKey: bookingKeys.appointmentsRoot(workspaceId, assistantId),
      })
      void queryClient.invalidateQueries({
        queryKey: bookingKeys.slotsRoot(workspaceId, assistantId),
      })
    },
  })
}

export interface AcceptReceiptVariables {
  appointmentId: string
  reason: string
}

export function useAcceptReceiptReview(workspaceId: string, assistantId: string) {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: ({ appointmentId, reason }: AcceptReceiptVariables) =>
      acceptReceiptReview(workspaceId, assistantId, appointmentId, reason),
    onSuccess: (appointment) => {
      queryClient.setQueryData(
        bookingKeys.appointment(workspaceId, assistantId, appointment.id),
        appointment,
      )
      void queryClient.invalidateQueries({
        queryKey: bookingKeys.appointmentsRoot(workspaceId, assistantId),
      })
      void queryClient.invalidateQueries({
        queryKey: bookingKeys.slotsRoot(workspaceId, assistantId),
      })
    },
  })
}
