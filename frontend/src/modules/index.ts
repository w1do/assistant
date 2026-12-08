import type { FrontendModule } from './registry'
import { bookingModule } from './booking'

/**
 * Фронтенд-модули платформы. Новый модуль подключается одной строкой в массиве
 * (`bookingModule,`) — его вкладки, настройки и ноды сценариев появятся в панели.
 * Видимость каждой части решает API: модуль установлен на проект и включён у ассистента.
 */
export const registeredModules: readonly FrontendModule[] = [bookingModule]

export * from './registry'
