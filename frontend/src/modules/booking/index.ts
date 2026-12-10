import { CalendarClock } from 'lucide-react'
import { lazy } from 'react'

import type { FrontendModule } from '../registry'
import { BOOKING_NODE_TYPE, BookingScenarioNode } from './ui/booking-scenario-node'
import { BookingNodeEditor } from './ui/booking-node-editor'

const BookingTab = lazy(async () => ({
  default: (await import('./ui/booking-tab')).BookingTab,
}))

const BookingCalendarPage = lazy(async () => ({
  default: (await import('./ui/booking-workspace-page')).BookingWorkspacePage,
}))

const BookingScheduleSettings = lazy(async () => ({
  default: (await import('./ui/booking-schedule-settings')).BookingScheduleSettings,
}))

/**
 * Модуль «Записи»: вкладка календаря слотов у ассистента, страница «Календарь» проекта,
 * график записи в настройках модуля и нода записи в конструкторе сценариев.
 */
export const bookingModule: FrontendModule = {
  key: 'booking',
  icon: CalendarClock,
  assistantTabs: [{ id: 'booking', label: 'Записи', component: BookingTab }],
  assistantSettings: BookingScheduleSettings,
  workspacePages: [
    {
      id: 'calendar',
      label: 'Календарь',
      path: '/workspaces/:workspaceId/m/booking/calendar',
      component: BookingCalendarPage,
    },
  ],
  scenarioNodes: [
    {
      type: BOOKING_NODE_TYPE,
      label: 'Запись',
      component: BookingScenarioNode,
      createData: () => ({
        title: 'Записаться',
        ask_contact: true,
        success_text: 'Почти готово! Оплатите предоплату по реквизитам и пришлите чек сюда.',
      }),
      palette: {
        icon: CalendarClock,
        description: 'Свободные слоты бота и заявка на запись',
      },
      editor: BookingNodeEditor,
    },
  ],
}
