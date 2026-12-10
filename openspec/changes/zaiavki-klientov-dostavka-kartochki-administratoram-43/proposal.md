# Proposal

## Why
Бот обещает передачу заявки, а администратор её не получает (#43). Причина в том, что
заявки не было как сущности: в свободном диалоге модель просто писала «передаю заявку
администратору», не вызывая никакого действия, а сценарий складывал собранные поля в
снимок состояния диалога и отправлял админам уведомление-текст, которое могло не дойти
(пустой `admin_ids`, админ не нажимал `/start`, нечитаемый токен бота) — при этом клиент
всё равно видел «заявка отправлена». Заявку нельзя было увидеть в панели, повторить
отправку или решить её судьбу; у модуля «Записи» была та же проблема с текстами.

## What Changes
- Ядровая сущность «заявка»: таблица `leads` (миграция `0010_leads`) и модуль
  `backend/app/modules/leads/` (models, repository, delivery, actions, service, schemas,
  router) с источником `chat` (свободный диалог) и `scenario` (сценарий).
- Модели разрешён инструмент `create_lead`: протокол LLM получает `chat_with_tools`,
  `ChatResult` и `ToolCall`, диалоговый пайплайн вызывает модель с инструментом и
  создаёт заявку по её аргументам.
- Заявка сохраняется до отправки карточки: сбой Telegram не теряет данные, итог доставки
  живёт в самой заявке — `delivery_status` (`pending`/`delivered`/`partial`/`failed`/
  `no_admins`), `delivered_count`, `delivery_errors` (`{chat_id, error}`), `delivered_at`;
  ошибки логируются как `warning`.
- Карточка заявки с кнопками «✅ Подтвердить» / «❌ Отклонить» уходит каждому
  `assistant.admin_ids`; решение принимает только администратор, повторное нажатие ничего
  не меняет, карточка правится на месте, клиент получает итог в Telegram.
- Дедуп: одинаковое обращение того же пользователя бота за 10 минут — та же заявка, второй
  карточки нет; кулдаун эскалации к заявкам не применяется (он остаётся у
  `human_request` и `handoff`).
- Ответ клиенту строится по факту доставки: «заявка передана» — только при `delivered` или
  `partial`; иначе честная оговорка. Ложные фразы модели и текста сценария вырезает guard
  (`chat/lead_guard.py`, `telegram/delivery.py`) с предупреждением в лог.
- Сценарий: ноды сбора (`collect_contact`, `collect_lead`) дополнительно создают ядровую
  заявку из накопленных полей, снимок диалога сохраняется как раньше; уведомление «сценарий
  собрал контакт или заявку» и причина эскалации `scenario_lead` убраны.
- Модуль «Записи»: `notify.notify_admins` возвращает `NotifyOutcome` (`delivered`/`failed`/
  `ok`), бот сам отправляет карточку (`notify_admins=False` в сервисе) и выбирает текст по
  итогу — «Заявка отправлена…» либо «Заявка сохранена, администратор увидит её в панели…»,
  то же для переноса.
- API панели: `GET .../leads`, `GET .../leads/{lead_id}`, `POST .../leads/{lead_id}/resend`
  (админ), `PATCH .../leads/{lead_id}` (админ).
- Тест-чат панели создаёт заявку без рассылки (`delivery_status = pending`, отправка
  кнопкой) и возвращает `lead_id` и `lead_delivery_status`.
- Панель: вкладка ассистента «Заявки» — список, фильтры по статусу и доставке, детали,
  повторная отправка и отметка «обработана»; для редактора действия скрыты. Решение кнопками
  «Подтвердить»/«Отклонить» убрано изменением `zapis-predoplata-chek-ii-46`.
- Документация: `docs/architecture.md`, `docs/scenarios.md`, `docs/modules/booking.md`,
  `docs/operations.md`, `docs/user-guide.md`, `docs/api.md`, `CHANGELOG.md`.

## Capabilities

### New Capabilities
- `customer-leads`: заявка клиента как ядровая сущность — создание из свободного диалога и
  сценария, сохранение до доставки, карточка администраторам с решением, статусы доставки и
  повторы, дедуп, честный текст клиенту, панельный список заявок и API.

### Modified Capabilities
- `answer-scenario-builder` (#28): действие ноды `collect_lead` создаёт заявку в ядре и
  больше не отправляет уведомление «сценарий собрал контакт или заявку»; текст ответа
  сценария правится, если карточка не дошла.
- `booking-module` (#40): доставка карточек отдаёт `NotifyOutcome`, бот выбирает текст
  клиенту по факту доставки вместо безусловного «Заявка отправлена».
- `telegram-assistant` (#10): пайплайн ответа получает инструмент `create_lead` и guard
  против ложных обещаний передачи; причина эскалации `scenario_lead` удалена.

## Impact
- Backend: `app/modules/leads/` (новый домен), `app/modules/chat/pipeline.py`,
  `prompts.py`, `lead_guard.py` (новый), `router.py`, `schemas.py`, `escalation.py`,
  `app/modules/scenarios/runtime.py`, `app/modules/telegram/handler.py`, `delivery.py`,
  `app/modules/orchestrator/dto.py`, `orchestrator.py`, `app/shared/llm/base.py`,
  `client.py`, `app/shared/enums.py`, `app/core/models.py`, `app/main.py`,
  `app/workers/tasks.py`, миграция `0010_leads`, `backend/modules/booking/notify.py`,
  `bot.py`, `service.py`.
- БД: новая таблица `leads` (FK на `workspaces`, `assistants`, `bot_users`,
  `conversations`, индекс `assistant_id + external_user_id`).
- Frontend: вкладка «Заявки» в карточке ассистента (список, фильтры, детали, повторная
  отправка, решение; скрытие кнопок для `editor`).
- Документация: docs и CHANGELOG.md.
