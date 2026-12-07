# Design

## Context
Платформа assistent (#10) мульти-тенантная: Workspace — проект, внутри неограниченное число ассистентов. База знаний хранится в Qdrant (коллекция на Workspace, фильтр по `assistant_id`), ответы генерирует LLM через OpenCode Go с переопределением ключа на уровне Workspace. Конструктор (#28) задаёт сценарии: ноды с текстом, кнопками и действиями, связи «ждать ввод»/«продолжить сразу», интенты с приоритетами, fallback-нода и откат к RAG. До изменения исполнение сценариев, история и доставка ответа были привязаны к Telegram, история хранилась в `conversations`/`messages` с `bot_user_id`, а журнал запросов вёлся только в тест-чате.

Реализовано это изменение коммитами `e92ff56` (API, баланс, промокоды, каналы истории), `c4c0858` (`BILLING_ENFORCED` в compose) и `a8dfbdd` (исправления ревью: атомарное списание, идемпотентность, лимиты промокодов, `api_enabled`, один ключ, rate limit, cron задач, биллинг кнопок Telegram).

## Goals / Non-Goals

**Goals:**
- Канало-независимое ядро: один оркестратор (`app/modules/orchestrator/orchestrator.py`) для Telegram и API.
- Единая история: диалог — `assistant_id` + `channel` + `external_user_id`, одна таблица сообщений на все каналы.
- Публичный REST API с ключом на ассистента: синхронный ответ и асинхронная задача с `task_id`.
- Ответ в JSON с паритетом: текст, кнопки, ссылки, действия сценария, источники.
- Единый баланс аккаунта, цена из админки, списание только за успешный ответ, идемпотентное списание.
- Промокоды: бонус к пополнению и скидка на цену запроса со сроком и лимитом погашений.
- Swagger/OpenAPI и журнал запросов с просмотром в панели.
- Лимит частоты запросов на ключ, чтобы ключ нельзя было использовать как бесплатный канал в обход биллинга.

**Non-Goals:**
- Вебхук-доставка результата: только опрос по `task_id`.
- Эквайринг и самостоятельное пополнение баланса: пополнение делает супер-администратор через админ-API.
- Отдельный баланс на ассистента или на канал.
- Управление ассистентами и загрузка документов через публичный API.
- Тарифные недельные квоты: в коде их нет, модель только балансовая.

## Decisions

**Эндпоинты и режимы.** `POST /api/v1/public/assistant/query` выполняет запрос в процессе HTTP-запроса и возвращает `200` с `AssistantReplyDTO`. `POST /api/v1/public/assistant/tasks` создаёт запись журнала со статусом `pending`, ставит задачу `process_api_request` в arq и возвращает `202 {task_id, status}`. `GET /api/v1/public/assistant/tasks/{task_id}` возвращает `{task_id, status, reply, error}`: `reply` заполнен при `succeeded` (из `request_logs.response_payload`), `error` — при `failed` (`{code, message}`).

**Статусы задачи и TTL.** Статусы — `pending`, `processing`, `succeeded`, `failed`. Воркер атомарно захватывает задачу `UPDATE … WHERE status='pending' RETURNING id`, поэтому повторная доставка задания не начинает работу и не списывает второй раз. Задача старше `API_TASK_TTL_MINUTES` (по умолчанию 60) при опросе даёт `404 task_expired`; cron `fail_stale_api_tasks` (каждые 5 минут) закрывает `pending`/`processing` старше TTL как `failed` с `error_code=timeout`. Чужая задача и журнал без `api_key_id` (Telegram-запрос) по `task_id` не отдаются — `404 task_not_found`.

**Авторизация.** Ключ — `Authorization: Bearer ast_…`, в базе только SHA-256 хеш, префикс и последние 4 знака для маски. Неизвестный или отозванный ключ — `401`; выключенный `assistants.api_enabled` — `403 api_disabled`; несовпадение ключа и `assistant_id` — `403` без раскрытия данных. `last_used_at` пишется не чаще раза в минуту, чтобы не нагружать базу. Ассистент без Telegram (`is_active=false`) при `api_enabled=true` отвечает через API: активность бота и доступ к API — разные флаги.

**Один активный ключ.** Частичный уникальный индекс `uq_api_keys_active_per_assistant` гарантирует не более одного активного ключа на ассистента; выпуск второго даёт `409`, гонка отсекается через savepoint и `IntegrityError`. Перевыпуск отзывает все активные ключи одним `UPDATE` и выдаёт новый; значение показывается один раз. Деактивация ассистента ставит `api_enabled=false`.

**Общий пайплайн и DTO.** Оркестратор получает `channel`, `external_user_id`, `api_key_id`; сценарий исполняется первым, при отсутствии срабатывания — RAG-пайплайн. Ответ собирается в `AssistantReply`, затем в `AssistantReplyDTO`: `text`, `buttons` (только у ноды, ожидающей ввода), `links` (вытащены из текста), `actions` (`kind`, `node_id`), `scenario_id`, `node_id`, `sources`, `fallback`. Telegram рендерит тот же ответ в сообщение с кнопками.

**История и состояние.** Диалог определяется `(assistant_id, channel, external_user_id)` — уникальное ограничение `uq_conversations_dialog`; состояние сценария — `(assistant_id, channel, external_user_id)` в `scenario_dialog_state` и в Redis по ключу `assistant:channel:external_user_id`. Миграция 0007 переносит существующие диалоги Telegram: `channel=telegram`, `external_user_id` из `bot_users.telegram_user_id` (для снимков и журнала интентов — из `chat_id`), без потери сообщений.

**Биллинг.** Баланс — `workspaces.balance_minor`, один на аккаунт и общий для всех ассистентов и каналов. Цена — строка `billing_settings` (`id=1`, `request_price_minor`, по умолчанию 10 копеек), меняется в админ-API без деплоя. Перед вызовом LLM считается `price_quote`: базовая цена и цена со скидкой активного промокода; баланс обязан покрывать именно цену со скидкой. Списание — после успешного ответа: `UPDATE workspaces SET balance_minor = balance_minor - price WHERE id = … AND balance_minor >= price RETURNING balance_minor`, затем транзакция `charge` с базовой и итоговой ценой. Если баланс израсходовал параллельный запрос, оркестратор закрывает журнал `failed` с `insufficient_funds` и отдаёт `402`. Транзакции `topup`/`bonus`/`charge` — в `balance_transactions`.

**Идемпотентность и округление.** Частичный уникальный индекс `uq_balance_transactions_charge_request_log` (по `request_log_id` при `kind='charge'`) запрещает второе списание за одну задачу; повторный вызов возвращает сумму первой транзакции. Скидка и бонус считаются целочисленно с округлением до копейки вверх `(base * (100 - percent) + 50) // 100`. Пополнение принимает `Idempotency-Key` (до 128 знаков), частичный уникальный индекс по `idempotency_key` не даёт зачислить сумму дважды, повтор возвращает первое начисление.

**Грейс-режим.** `BILLING_ENFORCED=true` — проверка баланса и списание включены. `BILLING_ENFORCED=false` — ни проверки, ни списания: журнал пишется с нулевыми ценами (`Charge.free()`), ответы не отклоняются. Флаг читается и в API, и в Telegram, и в кнопках сценария; прокинут в `docker-compose.yml` и `docker-compose.prod.yml` со значением по умолчанию `true`.

**Недостаточно средств.** API: `402 insufficient_funds` с `details.balance_minor` и `details.price_minor`. Telegram: ответ-заглушка пользователю и уведомление администраторам ассистента, не чаще раза в `BILLING_NO_FUNDS_NOTIFY_HOURS` (24 часа) на аккаунт через кулдаун в кэше.

**Промокоды.** `promo_codes`: `kind` (`bonus`/`discount`), `percent`, `discount_days` (срок действия скидки после активации), `expires_at` (срок жизни кода), `max_redemptions`, `redemptions_count`, `is_active`. Погашение атомарно: `UPDATE promo_codes SET redemptions_count = redemptions_count + 1 WHERE … AND (max_redemptions IS NULL OR redemptions_count < max_redemptions) RETURNING` плюс запись `promo_redemptions` с уникальным ограничением `(promo_code_id, workspace_id)`. Ошибки — `400 promo_code_invalid` с кодами `promo_code_expired`, `promo_code_exhausted`, `promo_code_already_used`. Коды нормализуются в верхний регистр. Скидка активируется владельцем аккаунта (`POST /workspaces/{id}/billing/promo-code`) и хранится в `workspaces.discount_promo_code_id`/`discount_until`; бонус применяется при пополнении в админке и начисляется отдельной транзакцией `bonus`.

**Лимит частоты.** Fixed-window в Redis, ключ `rate:public_api:{action}:{api_key.id}`, окно 60 секунд: `query` и `tasks` получают `PUBLIC_API_RATE_LIMIT_PER_MINUTE` (60), `task_status` — в 10 раз больше, поскольку опрос статуса идёт чаще самого запроса. При превышении — `429 rate_limited` с `details.retry_after=60` и `details.limit`. Без Redis (`RATE_LIMIT_ENABLED=false` или NullCache) лимит не применяется.

**Журнал.** `request_logs` хранит канал, `external_user_id`, вопрос, ответ, полный `response_payload`, статус, `error_code`/`error_message`, длительность, базовую и итоговую цену и списанную сумму, `api_key_id`. Любая ошибка генерации закрывает журнал `failed` с `internal_error`/`llm_provider_error`/`insufficient_funds`; текст исключения остаётся только в логах. Панель читает журнал по `GET /api/v1/workspaces/{ws}/assistants/{a}/request-logs` с фильтрами по каналу и статусу.

**Документация.** OpenAPI 3 собирается FastAPI: описание авторизации и кодов ошибок в `description`, `responses` с моделью `ErrorResponse`, примеры `curl` в docstring эндпоинтов. Swagger — `/docs`, схема — `/openapi.json`; nginx проксирует оба адреса на backend.

**Telegram и кнопки сценария.** Обычный ответ идёт через оркестратор: проверка баланса, журнал, списание. Нажатие кнопки сценария обрабатывается отдельно (`_handle_scenario_callback`), потому что оркестратор ведёт сценарий только по тексту: там те же шаги — проверка баланса до перехода, `RequestLog` канала `telegram`, списание после успешного ответа, отказ и уведомление при недостатке средств.

## Risks / Trade-offs
- Утечка ключа даёт доступ к базе знаний ассистента: хеширование, маска, быстрый перевыпуск, лимит частоты.
- Fixed-window лимит на границе окна пропускает до двух лимитов подряд; для защиты от злоупотреблений этого достаточно, для точного учёта — нет.
- TTL 60 минут — компромисс: короче TTL рвёт медленные сценарии, длиннее увеличивает объём журнала и время жизни неудачных задач.
- Грейс-режим требует ручного переключения `BILLING_ENFORCED`: при включении списания у владельцев без баланса боты и API замолкают, поэтому нужен период предупреждения.
- Единый журнал и история быстро растут: ретеншен не реализован, партиционирование не сделано.
- Скидка и глобальная цена сосуществуют: приоритет у скидки, расчёт в момент списания, в транзакции и журнале хранятся обе цены.
- Ошибки генерации бесплатны: при сбоях провайдера нагрузка не оплачивается, поэтому нужен мониторинг журнала.

## Migration Plan
- `0007_channels_billing_public_api`: таблицы `billing_settings`, `promo_codes`, `api_keys`, `request_logs`, `balance_transactions`; поля канала и `external_user_id` в `conversations`, `messages`, `scenario_dialog_state`, `intent_log`; `workspaces.balance_minor`, `discount_promo_code_id`, `discount_until`; перенос истории Telegram в единую модель.
- `0008_billing_hardening`: `assistants.api_enabled`; `promo_codes.expires_at`, `max_redemptions`, `redemptions_count`; таблица `promo_redemptions`; `balance_transactions.idempotency_key` и частичные уникальные индексы идемпотентности и списания; частичный уникальный индекс одного активного ключа с предварительным отзывом лишних ключей.
- Порядок выката: миграции → ключи и синхронный API → асинхронные задачи и cron → журнал и панель → промокоды → биллинг Telegram. Включение `BILLING_ENFORCED=true` — отдельным шагом после предупреждения владельцев.
- Обратная совместимость: без ключа ассистент недоступен по API, Telegram продолжает работать; при `BILLING_ENFORCED=false` поведение ответов не меняется, журнал только заполняется.

## Open Questions
- Нужен ли вебхук как альтернатива опросу `task_id` и в каком релизе?
- Появится ли самостоятельное пополнение баланса (эквайринг) вместо ручного пополнения супер-администратором?
- Какой ретеншен истории сообщений и журнала задать и нужен ли отдельный для бесплатных аккаунтов?
- Нужно ли уведомлять владельца о низком остатке баланса заранее, до нуля?
