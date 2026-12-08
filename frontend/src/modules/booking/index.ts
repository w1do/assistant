import { CalendarClock } from 'lucide-react'
import { lazy } from 'react'

import type { FrontendModule } from '../registry'
import { BOOKING_NODE_TYPE, BookingScenarioNode } from './ui/booking-scenario-node'
import { BookingNodeEditor } from './ui/booking-node-editor'

const BookingTab = lazy(async () => ({
  default: (await import('./ui/booking-tab')).BookingTab,
}))

const BookingScheduleSettings = lazy(async () => ({
  default: (await import('./ui/booking-schedule-settings')).BookingScheduleSettings,
}))

/**
 * Модуль «Записи»: вкладка календаря слотов у ассистента, график записи в настройках
 * модуля и нода записи в конструкторе сценариев.
 */
export const bookingModule: FrontendModule = {
  key: 'booking',
  assistantTabs: [{ id: 'booking', label: 'Записи', component: BookingTab }],
  assistantSettings: BookingScheduleSettings,
  scenarioNodes: [
    {
      type: BOOKING_NODE_TYPE,
      label: 'Запись',
      component: BookingScenarioNode,
      createData: () => ({
        title: 'Записаться',
        ask_contact: true,
        success_text: 'Заявка отправлена, ждите подтверждения',
      }),
      palette: {
        icon: CalendarClock,
        description: 'Свободные слоты бота и заявка на запись',
      },
      editor: BookingNodeEditor,
    },
  ],
}
