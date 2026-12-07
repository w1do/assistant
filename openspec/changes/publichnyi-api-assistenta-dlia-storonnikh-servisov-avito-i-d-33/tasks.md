# Tasks

## 1. Модель данных и единая история
- [x] 1.1 Спроектировать таблицы `api_keys`, `conversations`, `messages`, `request_logs`, `balance_transactions`, `promo_codes`, `promo_redemptions` и настройку `billing_settings`
- [x] 1.2 Реализовать диалог как `assistant_id` + `channel` (`telegram`/`api`/`avito`/`max`) + `external_user_id` с уникальным ограничением `uq_conversations_dialog`
- [x] 1.3 Перенести существующую историю Telegram в единую модель с меткой канала (миграция `0007_channels_billing_public_api`)
- [x] 1.4 Реализовать сохранение сообщений и загрузку контекста диалога в пределах `HISTORY_LIMIT`
- [x] 1.5 Привязать состояние сценария к тройке ассистент + канал + внешний пользователь (`scenario_dialog_state`, ключ в Redis)
- [x] 1.6 Добавить миграцию `0008_billing_hardening`: `api_enabled`, срок и лимиты промокодов, погашения, идемпотентность, один активный ключ

## 2. Канало-независимое ядро
- [x] 2.1 Выделить общий пайплайн: триггер/интент → сценарий/нода → RAG → LLM (`app/modules/orchestrator/orchestrator.py`)
- [x] 2.2 Разделить канальные адаптеры Telegram и API поверх общего пайплайна
- [x] 2.3 Ввести единый ответ DTO: `text`, `buttons`, `links`, `actions`, `scenario_id`, `node_id`, `sources`, `fallback`
- [x] 2.4 Научить Telegram-адаптер рендерить DTO, а API — сериализовать в JSON
- [x] 2.5 Реализовать fallback: нода сценария, при её отсутствии — ответ по базе знаний

## 3. Ключи API и авторизация
- [x] 3.1 Генерация ключа в карточке ассистента с показом значения один раз и хранением только хеша, префикса и последних 4 знаков
- [x] 3.2 Отзыв и перевыпуск ключа: перевыпуск отзывает все активные ключи одним действием
- [x] 3.3 Авторизация по `Authorization: Bearer` и проверка соответствия ключа и `assistant_id`
- [x] 3.4 Маскирование ключей в интерфейсе и логах
- [x] 3.5 Коды ошибок `401 unauthenticated` при невалидном ключе и `403 forbidden` при чужом `assistant_id`
- [x] 3.6 Один активный ключ на ассистента: `409 conflict` при повторном выпуске, частичный уникальный индекс `uq_api_keys_active_per_assistant`
- [x] 3.7 Флаг `assistants.api_enabled` («API включён»), `403 api_disabled`; деактивация ассистента выключает API

## 4. Публичные эндпоинты
- [x] 4.1 `POST /api/v1/public/assistant/query` — синхронный ответ с `assistant_id`, сообщением, `external_user_id` и каналом
- [x] 4.2 `POST /api/v1/public/assistant/tasks` — создание задачи, ответ `202 {task_id, status}`
- [x] 4.3 `GET /api/v1/public/assistant/tasks/{task_id}` — статус и результат `{task_id, status, reply, error}`, статусы `pending`/`processing`/`succeeded`/`failed`
- [x] 4.4 TTL задач `API_TASK_TTL_MINUTES=60` и ответ `404 task_expired` для истёкшей задачи, `404 task_not_found` для чужой или неизвестной
- [x] 4.5 Валидация входных данных (`422 validation_failed`) и коды ошибок `400/401/402/403/404/409/429/500/502/503`
- [x] 4.6 Задача `process_api_request` с атомарным захватом `pending → processing`; cron `fail_stale_api_tasks` раз в 5 минут закрывает зависшие задачи с `error_code=timeout`
- [x] 4.7 Ограничение частоты: `PUBLIC_API_RATE_LIMIT_PER_MINUTE=60` на ключ для `query` и `tasks`, `task_status` — в 10 раз выше, `429 rate_limited` с `details.retry_after` и `details.limit`

## 5. Биллинг и баланс
- [x] 5.1 Модель единого баланса аккаунта (`workspaces.balance_minor`) и транзакций `topup`/`bonus`/`charge`
- [x] 5.2 Списание только после успешной генерации, без списания на ошибках и таймаутах; проверка цены со скидкой до вызова LLM
- [x] 5.3 Атомарное списание `UPDATE … WHERE balance_minor >= price RETURNING` и идемпотентность по `request_log_id`
- [x] 5.4 Подключить биллинг к Telegram-каналу по той же цене, включая кнопки сценария: проверка баланса, журнал, списание
- [x] 5.5 Настройка цены запроса в админке с валидацией и применением без деплоя (`PUT /api/v1/admin/billing/settings`)
- [x] 5.6 Учесть активную скидку по промокоду, округлять скидку и бонус до копейки, фиксировать базовую и итоговую цену
- [x] 5.7 Блокировка при балансе меньше цены: `402 insufficient_funds` в API и уведомление администраторам ассистента в Telegram с кулдауном 24 часа
- [x] 5.8 Грейс-режим `BILLING_ENFORCED=false`: журнал пишется, списаний и отказов нет; флаг прокинут в `docker-compose.yml` и `docker-compose.prod.yml`

## 6. Промокоды
- [x] 6.1 CRUD промокодов в админ-API
- [x] 6.2 Тип `bonus` («бонус к пополнению») с начислением процента к сумме отдельной транзакцией
- [x] 6.3 Тип `discount` («скидка на стоимость запроса») с периодом действия `discount_days`
- [x] 6.4 Обработка неверного кода без изменения баланса: `promo_code_invalid`
- [x] 6.5 Срок `expires_at`, лимит `max_redemptions`, счётчик `redemptions_count`, однократное погашение на аккаунт (`promo_redemptions`), коды `promo_code_expired`/`promo_code_exhausted`/`promo_code_already_used`
- [x] 6.6 Пополнение баланса с `Idempotency-Key`: повтор не зачисляет сумму второй раз

## 7. Логи и документация
- [x] 7.1 Сохранять запрос, ответ, `response_payload`, канал, `external_user_id`, статус, длительность, коды ошибок, базовую и итоговую цену и сумму списания
- [x] 7.2 Раздел логов в панели с фильтрами по ассистенту, каналу и статусу
- [x] 7.3 OpenAPI 3 спецификация и страница Swagger (`/docs`, `/openapi.json`, проксирование в nginx)
- [x] 7.4 Примеры curl и описание кодов ошибок в спецификации

## 8. Тестирование и релиз
- [x] 8.1 Тесты пайплайна сценариев, RAG и задач API-канала (`tests/test_public_api.py`, `tests/test_api_tasks.py`, `tests/test_scenario_telegram.py`)
- [x] 8.2 Тесты биллинга: успех, ошибка, нулевой баланс, смена цены, гонки и идемпотентность (`tests/test_billing.py`, `tests/test_billing_hardening.py`, `tests/test_migration_billing.py`)
- [x] 8.3 Тесты промокодов, прав авторизации и миграции истории (`tests/test_billing_hardening.py`, `tests/test_api_keys.py`, `tests/test_migration_channels.py`)
- [ ] 8.4 Grace-период и информирование владельцев о биллинге Telegram
- [ ] 8.5 Поэтапный релиз: ключи и синхронный API → асинхронный режим → логи → промокоды → биллинг Telegram

## 9. Панель управления
- [x] 9.1 Раздел «API-доступ» в карточке ассистента: тумблер «API включён», ключ с маской, перевыпуск, отзыв, пример `curl`, ссылка на `/docs`
- [x] 9.2 Раздел баланса проекта: баланс, цена платформы, действующая скидка, транзакции, активация промокода на скидку
- [x] 9.3 Журнал запросов в карточке ассистента с фильтрами по каналу и статусу и деталями запроса
- [x] 9.4 Админка: цена запроса, список аккаунтов с балансом, пополнение с `Idempotency-Key`, промокоды со сроком и лимитом погашений
