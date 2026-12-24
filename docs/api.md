# REST API

Справочник по HTTP API платформы. Маршруты сверены с
`backend/app/modules/*/router.py`, `backend/app/modules/*/*router*.py`,
`backend/app/core/modules/router.py` и `backend/modules/*`; описание отражает текущее
состояние кода.
Смежные документы: [architecture.md](architecture.md), [security.md](security.md),
[deployment.md](deployment.md), [user-guide.md](user-guide.md).

## 1. Базовый адрес и версия

- Префикс версии — `/api/v1` (`API_V1_PREFIX` в `backend/app/main.py` и `prefix` каждого
  роутера). В dev-стеке API доступно на `http://localhost:8000/api/v1`, в продакшене —
  на том же домене, что и панель (`https://<домен>/api/v1`), nginx фронтенда проксирует
  `/api/` на `backend-internal:8000` — уникальный алиас сети `internal`
  (см. [deployment.md](deployment.md#сеть-и-трафик)).
- Формат данных — JSON (`application/json`), кроме загрузки файлов
  (`multipart/form-data`).
- Аватары раздаются статикой только по `/media/avatars` (`StaticFiles` в
  `backend/app/main.py`, каталог `MEDIA_ROOT/avatars`). Документы базы знаний по HTTP не
  отдаются: `/media` и `/media/documents/...` отвечают `404`.

На всех ответах есть `X-Request-ID` (см. раздел 4) и заголовки безопасности, включая
`Content-Security-Policy-Report-Only` и HSTS в HTTPS/продакшене — подробности в
[security.md](security.md).

**Сколько маршрутов.** В таблицах этого документа описано **80** маршрутов:
**78** объявлены декораторами маршрутов (`@router.*`, а у журнала действий
платформы — `@admin_router.get`) и **2** — через второй роутер `invites_router` в
`backend/app/modules/workspaces/router.py` (приглашения по адресу `/api/v1/invites`).
Всего в `backend/app` и `backend/modules` сейчас **112** маршрутов-декораторов
(`@*.get/post/patch/put/delete` в `backend/app/modules/*/router.py`,
`backend/app/modules/*/*router*.py`, `backend/app/core/modules/router.py`,
`backend/modules/*/routes.py` и `backend/modules/*/public_routes.py`); ещё 32 в таблицы
этого документа не входят: `billing` — 11 (`billing/router.py` — 3,
`billing/admin_router.py` — 8, в этом документе не описаны), ядро модулей — 5
(`backend/app/core/modules/router.py`, [modules.md](modules.md)), «Записи» — 16
(`backend/modules/booking/routes.py` — 10 и `public_routes.py` — 6,
[modules/booking.md](modules/booking.md)). Дополнительно есть служебный
`GET /api/v1/live`, `GET /api/v1/ready` и `GET /api/v1/health`, объявленные в
`backend/app/main.py` декоратором `@app.get`; они не входят ни в одно из этих чисел и
описаны отдельным разделом.

## 2. Аутентификация

Схема — access-JWT плюс refresh-сессия в httpOnly cookie.

| Параметр | Значение | Где задано |
|---|---|---|
| Access-токен | JWT, `HS256`, живёт **15 минут** (`ACCESS_TOKEN_TTL_MINUTES`), передаётся заголовком `Authorization: Bearer <access_token>` | `backend/app/core/security.py`, `backend/app/core/config.py` |
| Refresh-токен | httpOnly cookie `refresh_token`, путь **`/api/v1/auth`**, `SameSite=Lax`, `Secure` при `APP_ENV=production` | `backend/app/modules/auth/cookies.py` |
| «Запомнить меня» включено | сессия **365** дней (`REFRESH_TOKEN_TTL_DAYS_REMEMBER`) | `backend/app/core/config.py` |
| «Запомнить меня» выключено | сессия **7** дней (`REFRESH_TOKEN_TTL_DAYS`) | `backend/app/core/config.py` |
| Ротация | при `POST /refresh` старый refresh-токен отзывается и выдаётся новый | `backend/app/modules/auth/actions/refresh_session_action.py` |

Практические следствия:

- Access-токен живёт недолго: клиент обновляет его через `POST /api/v1/auth/refresh`,
  браузер сам прикладывает cookie, потому что она выдана с путём `/api/v1/auth`.
- Refresh-токен в теле ответа не возвращается — только cookie. В базе хранится его
  sha256-хеш (`refresh_tokens.token_hash`).
- Выход (`POST /logout`) отзывает текущую сессию и удаляет cookie; ответ `204`.
- Недействительная или истёкшая сессия при обновлении — `401` с кодом
  `invalid_refresh_token`. `POST /api/v1/auth/refresh` ограничен rate limit по IP
  (`RATE_LIMIT_REQUESTS` / `RATE_LIMIT_WINDOW_SECONDS`), превышение — `429 rate_limited`.

**Подтверждение email.** Неподтверждённый пользователь не проходит вход (`403
email_not_confirmed`, «Подтвердите email, чтобы продолжить»), обновление сессии,
принятие приглашения и ни один маршрут с access-токеном (`CurrentUser`,
`WorkspaceAccess`, `SuperAdmin`): проверка стоит в `get_current_user`
(`backend/app/core/rbac.py`), `LoginUserAction`, `RefreshSessionAction` и
`AcceptInviteAction`; членство в Workspace при отказе не создаётся. В `LoginUserAction`
она идёт после проверки пароля и активности, поэтому неверный пароль по-прежнему даёт
`401 unauthenticated`. Первый зарегистрированный пользователь и
`python -m app.cli seed-superadmin` получают `is_email_confirmed = true` сразу; остальным
письмо со ссылкой ставит в очередь `send_confirmation_email` (нужен SMTP).

### Заголовки

| Заголовок | Когда нужен |
|---|---|
| `Authorization: Bearer <access_token>` | все маршруты, кроме публичных |
| `Cookie: refresh_token=…` | `/auth/refresh`, `/auth/logout` |
| `X-Telegram-Bot-Api-Secret-Token` | `POST /api/v1/telegram/webhook/{assistant_id}` |

## 3. Роли

| Обозначение в таблицах | Кто проходит |
|---|---|
| **без токена** | запрос не требует аутентификации |
| **вход** | любой аутентифицированный пользователь (`CurrentUser`) |
| **участник** | член Workspace с любой ролью: owner, admin, editor (`WorkspaceMember`) |
| **админ** | owner или admin (`WorkspaceAdmin`) |
| **владелец** | только owner (`WorkspaceOwner`) |

Super-admin платформы получает эффективную роль `owner` в любом Workspace
(`resolve_workspace_access` в `backend/app/core/rbac.py`). Проверки описаны в
[security.md](security.md).

Порядок проверок при обращении к чужому Workspace: без токена — `401`, Workspace не
найден — `404`, нет членства — `403`, роль ниже требуемой — `403`.

## 4. Ошибки

Тело любой ошибки — единый конверт:

```json
{
  "error": {
    "code": "forbidden",
    "message": "Недостаточно прав для этого действия",
    "details": null
  },
  "trace_id": "9f2c1d7e4b6a4c8f9e0d1a2b3c4d5e6f"
}
```

`details` заполняется не всегда: у `429` это `{"retry_after": 60, "limit": 10}`, у
`validation_failed` — список полей с ошибками. `trace_id` — 32 hex-символа, совпадает с
заголовком `X-Request-ID` этого ответа и пишется в лог необработанной ошибки. Заголовок
`X-Request-ID` и заголовки безопасности присутствуют на всех ответах, включая ошибки.

| HTTP | `code` | Когда |
|---|---|---|
| 400 | `bad_request` | некорректный запрос, в том числе `405` от роутера |
| 400 | `unsupported_file` | расширение файла не поддерживается |
| 400 | `file_too_large` | файл больше 20 МБ (документ) или 2 МБ (аватар) |
| 400 | `file_corrupted` | файл повреждён, защищён паролем или это не картинка |
| 400 | `invalid_bot_token` | Telegram не принял токен бота |
| 400 | `llm_not_configured` | не задан ключ Workspace и нет глобального ключа LLM; либо не задан ключ отдельного эндпоинта чата/эмбеддингов (`LLM_CHAT_API_KEY`, `LLM_EMBEDDING_API_KEY`, ключи Workspace) |
| 401 | `unauthenticated` | нет или истёк access-токен |
| 401 | `invalid_refresh_token` | refresh-сессия недействительна, отозвана или истекла |
| 403 | `forbidden` | нет членства или роль ниже требуемой; неверный секрет вебхука |
| 403 | `email_not_confirmed` | почта не подтверждена: вход, refresh, принятие приглашения и маршруты с access-токеном |
| 403 | `insufficient_scope` | у ключа API нет нужного права на действие; `details` — `{"required_scope": "…"}` |
| 404 | `not_found` | объект не найден (в том числе чужой Workspace) |
| 409 | `conflict` | конфликт данных, например дубликат |
| 409 | `documents_limit_reached` | больше 20 документов на ассистента |
| 409 | `broadcast_rate_limited` | рассылка уже запускалась в этот час |
| 422 | `validation_failed` | ошибка валидации тела или query; `details` — список полей |
| 422 | `module_integrity_failed` | архив модуля не прошёл проверку целостности; `details` — `key`, `version` и при наличии `expected_sha256`/`actual_sha256` или `manifest_key`/`manifest_version` (см. [modules.md](modules.md)) |
| 429 | `rate_limited` | превышен лимит запросов, `details.retry_after` — через сколько секунд повторить |
| 500 | `internal_error` | необработанная ошибка сервера; сообщение «Внутренняя ошибка сервера», без текста исключения |
| 500 (503 при таймауте блокировки) | `module_migration_failed` | миграции модуля не применились или не дождались блокировки; установка переходит в `failed`, повтор допустим (см. [modules.md](modules.md)) |
| 502 | `telegram_error` | Telegram Bot API недоступен |
| 502 | `llm_provider_error` | LLM-провайдер недоступен или вернул неверные данные |
| 502 | `bad_gateway` | прочие ответы 502 от роутера |
| 503 | `queue_unavailable` | очередь фоновых задач недоступна: вебхук Telegram (запись `processed_updates` снимается, Telegram повторит) и создание рассылки (рассылка помечается `failed`) |

Источник соответствий — `backend/app/core/errors.py` (`STATUS_TO_CODE` и доменные
исключения) и `backend/app/shared/responses.py` (`error_payload`).

Коды конструктора сценариев (`scenario_invalid`, `scenario_not_published`,
`scenario_limit_reached`, `scenario_nodes_limit_reached`, `scenario_generation_limit_reached`,
`scenario_read_only`, `scenario_generation_failed`, `activation_order_mismatch`) вынесены в
таблицу §14 вместе с содержимым `details`.

Публичный API (`/api/v1/public/...`) и публичные маршруты модулей
(`/api/v1/public/modules/...`) авторизуются ключом `Authorization: Bearer ast_…` и
ограничены по идентификатору ключа: `PUBLIC_API_RATE_LIMIT_PER_MINUTE` в минуту (по
умолчанию 60; `task_status` — в 10 раз выше), превышение — `429 rate_limited`. У ключа
проверяется право (scope) на конкретный маршрут; без него — `403 insufficient_scope` с
`details.required_scope` (раздел 16). При статусе задачи `failed`
`GET /api/v1/public/assistant/tasks/{task_id}` отдаёт `error.code` из журнала и
обобщённое `error.message` «Не удалось получить ответ» без сохранённого текста ошибки.

## 5. Пагинация

Списки, которые отдают маршруты с `page_params`, принимают query-параметры `page`
(от 1, по умолчанию 1) и `page_size` (от 1 до 200, по умолчанию 100) и возвращают
массив элементов текущей страницы (`backend/app/shared/pagination.py`). Общее
количество в этих ответах не передаётся, кроме списка пользователей бота: он
по-прежнему отдаёт `{items, total}`.

Пагинация добавлена спискам: пользователи бота (`tag`, `search`), теги, рассылки,
история версий сценария, сценарии ассистента, API-ключи, каталог модулей, модули
ассистента, промокоды (`GET /api/v1/admin/promo-codes`), а также ранее переведённым
спискам Workspace, участников, приглашений, ассистентов, документов, заявок, журнала
запросов, аудита и биллинга. Формы ответов-массивов сохранены.

В списке пользователей бота `tag` фильтруется в Python: SQL выбирает пользователей
ассистента (с учётом `search`), затем считается и применяется фильтр по тегу, после
чего возвращается страница; `total` — число пользователей после фильтра. Значение тега
сравнивается без учёта регистра и крайних пробелов, по объединению `tags` и
`tags_manual`.

Исключение — записи модуля «Записи» (`GET .../modules/booking/appointments`): у них
нет `page`/`page_size`, выборка ограничена периодом `date_from`/`date_to` (при обеих
датах — включительно, максимум 62 дня). Без дат берётся окно «сегодня − 30 дней …
сегодня + 90 дней» в часовом поясе ассистента (`Settings.timezone`).

## 6. Аутентификация — маршруты

Префикс: `/api/v1/auth`.

| Метод | Путь | Назначение | Роль | Тело запроса | Ответ |
|---|---|---|---|---|---|
| POST | `/register` | Регистрация по email и паролю | без токена, rate limit | `email`, `password` (8–128), `full_name` | 201, пользователь: `id`, `email`, `full_name`, `is_superadmin`, `is_email_confirmed` |
| POST | `/confirm-email` | Подтвердить email по токену из письма | без токена, rate limit | `token` | `email`, `is_email_confirmed` |
| POST | `/resend-confirmation` | Повторно отправить письмо подтверждения | без токена, rate limit по IP | `email` | `status` («sent»), `email` |
| POST | `/login` | Вход: access-токен в теле, refresh-токен в cookie | без токена, rate limit | `email`, `password`, `remember_me` | `access_token`, `token_type`, `expires_in`, `user`; `Set-Cookie: refresh_token`; неподтверждённый email — `403 email_not_confirmed` |
| POST | `/refresh` | Ротация сессии по cookie | без токена, нужна cookie, rate limit | — | как у `/login`, плюс новая cookie; неподтверждённый email — `403 email_not_confirmed` |
| POST | `/logout` | Отозвать сессию и удалить cookie | без токена, нужна cookie | — | 204 |
| GET | `/me` | Текущий пользователь и его роли по Workspace | вход | — | `id`, `email`, `full_name`, `is_superadmin`, `is_email_confirmed`, `memberships[]` (`workspace_id`, `workspace_name`, `role`) |

Регистрация не выдаёт сессию: первый зарегистрированный пользователь становится
супер-администратором и приходит сразу подтверждённым (`is_email_confirmed = true`);
у остальных `is_email_confirmed = false`, а письмо со ссылкой ставит в очередь
`send_confirmation_email`. `POST /confirm-email` принимает одноразовый токен сроком
`EMAIL_CONFIRMATION_TTL_HOURS` (48 ч): неизвестный — `404 not_found`, использованный —
`409 conflict`, истёкший — `400 bad_request`.

`POST /resend-confirmation` публичный: на валидный `email` всегда отвечает `200
{"status": "sent", "email": ...}`. Существующему неподтверждённому пользователю
инвалидируются прежние токены и уходит новое письмо; неизвестный или уже подтверждённый
email не отправляется и не раскрывается. Невалидный email — `422 validation_failed`.
Маршрут ограничен rate limit по IP.

## 7. Workspace и приглашения

Префикс: `/api/v1/workspaces`.

| Метод | Путь | Назначение | Роль | Тело запроса | Ответ |
|---|---|---|---|---|---|
| GET | `` | Список доступных Workspace | вход | — (пагинация) | массив `id`, `name`, `slug`, `role`, `created_at` |
| POST | `` | Создать Workspace; автор становится owner | вход | `name` | 201, карточка Workspace с `role` |
| GET | `/{workspace_id}` | Карточка Workspace с настройками LLM и состоянием индекса | участник | — | `WorkspaceDetail` (описание ниже) |
| PATCH | `/{workspace_id}` | Переименовать Workspace, задать или сбросить ключи LLM и эндпоинты чата/эмбеддингов | админ | `name`, `llm_api_key`, `llm_chat_base_url`, `llm_chat_model`, `llm_chat_api_key`, `llm_embedding_provider`, `llm_embedding_base_url`, `llm_embedding_model`, `llm_embedding_api_key` — все необязательные | карточка Workspace |
| DELETE | `/{workspace_id}` | Удалить Workspace со всеми ассистентами, документами и коллекцией Qdrant | владелец | query `confirm=true` | 204 |
| GET | `/{workspace_id}/members` | Участники Workspace | участник | — (пагинация) | массив `user_id`, `email`, `full_name`, `role`, `created_at` |
| POST | `/{workspace_id}/invites` | Пригласить по email | админ | `email`, `role` (`admin` или `editor`) | 201, `id`, `email`, `role`, `expires_at`, `token` |
| GET | `/{workspace_id}/invites` | Ожидающие приглашения | админ | — (пагинация) | массив `id`, `email`, `role`, `expires_at` |
| DELETE | `/{workspace_id}/invites/{invite_id}` | Отозвать приглашение | админ | — | 204 |

Токен приглашения возвращается в ответе на создание, поэтому приглашение работает и без
настроенного SMTP. Срок жизни — 7 дней (`INVITE_TTL_DAYS`).

**Карточка Workspace (`WorkspaceDetail`).** Поля: `id`, `name`, `slug`, `role`,
`llm_api_key_masked`, `llm_chat_base_url`, `llm_chat_model`, `llm_chat_api_key_masked`,
`llm_embedding_provider`, `llm_embedding_base_url`, `llm_embedding_model`,
`llm_embedding_api_key_masked`, `llm_defaults`, `embedding_index_model`,
`embedding_index_dim`, `embedding_reindex_required`, `created_at`, `updated_at`.
Переопределения Workspace (`llm_chat_*`, `llm_embedding_*`) приходят как есть, `null` —
значение не задано и действует глобальное. Ключи возвращаются только масками
(`SecretCipher.masked`), сами ключи не отдаются и не пишутся в логи. `llm_defaults`
(`LLMDefaultsRead`, read-only) — эффективные глобальные значения без переопределений
Workspace: `chat_base_url` (`LLM_CHAT_BASE_URL`, иначе `OPENCODE_GO_BASE_URL`),
`chat_model`, `embedding_provider`, `embedding_base_url` (`LLM_EMBEDDING_BASE_URL`, иначе
`OPENCODE_GO_BASE_URL`), `embedding_model`. `embedding_index_model` и
`embedding_index_dim` — чем реально построен индекс Qdrant (заполняются при успешной
индексации документа, миграция `0018_workspace_llm_settings`); `embedding_reindex_required`
(`bool`) — индекс построен другой конфигурацией эмбеддингов, нужна полная переиндексация
(`POST .../knowledge/reindex`, раздел 10); до переиндексации поиск по локальной базе
пропускается ([architecture.md](architecture.md), раздел 4).

**Правила `PATCH`.** Непереданное поле не меняется; пустая строка или `null` сбрасывает
значение к глобальному умолчанию (`null` в карточке). Ключи (`llm_api_key`,
`llm_chat_api_key`, `llm_embedding_api_key`, до 500 символов) шифруются перед сохранением.
`llm_embedding_provider` принимает только `openai` или `ollama`. URL чата и эмбеддингов
(`llm_chat_base_url`, `llm_embedding_base_url`, до 500 символов) проходят SSRF-проверку
`validate_llm_url` (`backend/app/shared/llm/url_guard.py`): только `http`/`https` с хостом,
запрещены локальные имена (`localhost`, `*.localhost`, `*.local`) и приватные/локальные
адреса — IP-литерал или результат DNS-резолва; небезопасный адрес — `422
validation_failed`. Проверку отключает `LLM_ALLOW_PRIVATE_LLM_URLS=true` (для разработки).
Длины: модели — до 200 символов. Приоритеты резолва (Workspace → ENV → общий провайдер) —
в [architecture.md](architecture.md) (раздел 5). Редактор получает `403 forbidden`.

**Приглашения.** Отдельный роутер `invites_router`, префикс `/api/v1/invites`
(два маршрута, объявлены не через `@router.*`).

| Метод | Путь | Назначение | Роль | Тело запроса | Ответ |
|---|---|---|---|---|---|
| GET | `/api/v1/invites/{token}` | Публичная карточка приглашения для экрана принятия | без токена, rate limit | — | `workspace_name`, `email`, `role`, `expires_at`, `status` (`pending`, `accepted`, `expired`) |
| POST | `/api/v1/invites/{token}/accept` | Принять приглашение и стать участником | вход, подтверждённый email | — | `workspace_id`, `role` |

Принять приглашение может только пользователь с подтверждённым email: неподтверждённый
получает `403 email_not_confirmed`, членство не создаётся. Приглашение на чужой email —
`403 forbidden`.

## 8. Ассистенты

Префикс: `/api/v1/workspaces`.

| Метод | Путь | Назначение | Роль | Тело запроса | Ответ |
|---|---|---|---|---|---|
| GET | `/{workspace_id}/assistants` | Список ассистентов Workspace | участник | — (пагинация) | массив карточек ассистента |
| POST | `/{workspace_id}/assistants/validate-token` | Проверить новый токен до создания ассистента | админ, rate limit | `bot_token` | `ok`, `bot_username`, `bot_id`, `error` |
| POST | `/{workspace_id}/assistants` | Создать ассистента | админ | `name`, `system_prompt`, `tone`, `language`, `admin_ids`, `bot_token`, `reactivation_enabled`, `reactivation_days`, `reactivation_text` | 201, карточка ассистента |
| GET | `/{workspace_id}/assistants/{assistant_id}` | Карточка ассистента | участник | — | карточка ассистента |
| PATCH | `/{workspace_id}/assistants/{assistant_id}` | Частично обновить; непереданные поля не меняются | админ | те же поля, все необязательные | карточка ассистента |
| DELETE | `/{workspace_id}/assistants/{assistant_id}` | Удалить ассистента, снять webhook и удалить векторы | админ | query `confirm=true` | 204 |
| POST | `/{workspace_id}/assistants/{assistant_id}/duplicate` | Дублировать ассистента без токена бота | админ | — | 201, карточка копии |
| POST | `/{workspace_id}/assistants/{assistant_id}/activate` | Включить ассистента и зарегистрировать webhook | админ | — | карточка ассистента |
| POST | `/{workspace_id}/assistants/{assistant_id}/deactivate` | Выключить ассистента и снять webhook | админ | — | карточка ассистента |
| POST | `/{workspace_id}/assistants/{assistant_id}/validate-token` | Проверить токен существующего ассистента | админ | `bot_token` | `ok`, `bot_username`, `bot_id`, `error` |
| POST | `/{workspace_id}/assistants/{assistant_id}/avatar` | Загрузить аватар | админ | multipart `file`: PNG, JPEG или WebP до 2 МБ | карточка ассистента |

Карточка ассистента (`AssistantRead`): `id`, `workspace_id`, `name`, `avatar_url`,
`bot_username`, `telegram_bot_id`, `bot_token_masked` (не сам токен), `admin_ids`,
`system_prompt`, `tone`, `language`, `is_active`, `webhook_status`, `webhook_error`,
`reactivation_enabled`, `reactivation_days`, `reactivation_text`, `documents_count`,
`created_at`, `updated_at`.

## 9. Тест-чат и проверка доставки

Префикс: `/api/v1/workspaces`.

| Метод | Путь | Назначение | Роль | Тело запроса | Ответ |
|---|---|---|---|---|---|
| POST | `/{workspace_id}/assistants/{assistant_id}/test-chat` | Ответ ассистента по базе знаний без Telegram | участник, rate limit | `message` (до 8000), `history[]` (`role`, `content`) | `answer`, `sources[]` (`filename`, `page`, `score`, `origin` — `local` или `external`), `fallback`, `escalated`, `lead_id`, `lead_delivery_status` |
| POST | `/{workspace_id}/assistants/{assistant_id}/test-telegram` | Отправить тестовое сообщение администраторам бота и показать диагностику webhook | админ | — | `ok`, `delivered_to[]`, `failed[]` (`chat_id`, `error`), `webhook_url`, `pending_update_count`, `last_error_message`, `webhook_status` |

Тест-чат идёт тем же пайплайном, что и Telegram: если ключ LLM не задан или случилась
доменная ошибка пайплайна, ответ приходит нейтральным текстом с `escalated=true`, а код
ответа остаётся `200`. Необработанное исключение отдаёт `500 internal_error` с сообщением
«Внутренняя ошибка сервера» без текста исключения, в журнале запроса сохраняется
`error_message = "Внутренняя ошибка"`, а в серверный лог пишется traceback с `trace_id`.
Сценарии конструктора в тест-чате не исполняются — маршрутизация подключена только к
обработчику Telegram (`backend/app/modules/telegram/handler.py`), поэтому тест-чат отвечает
по базе знаний; поведение сценариев описано в [scenarios.md](scenarios.md).
`test-telegram` требует сохранённого токена бота, иначе `400` с кодом `bad_request`.

Тест-чат создаёт заявку, если модель в ответ на сообщение вызвала инструмент
`create_lead`, но администраторам её не отправляет: заявка сохраняется со
`delivery_status = pending`, а в ответе приходят `lead_id` и `lead_delivery_status`
(`null`, если заявки не было). Отправить карточку можно `POST .../leads/{lead_id}/resend`
(раздел «Заявки»). Клиент тест-чата — `external_user_id = panel:<user_id>`, канал `api`.

Поля диагностики в ответе `test-telegram` берутся из `getWebhookInfo`:

- `webhook_url` — фактический адрес вебхука в Telegram (`null`, если Telegram его не вернул
  или `getWebhookInfo` недоступен);
- `pending_update_count` — число апдейтов, ожидающих доставки;
- `last_error_message` — последняя ошибка доставки Telegram;
- `webhook_status` — `ok`, если `webhook_url` совпадает с ожидаемым
  `<TELEGRAM_WEBHOOK_BASE_URL>/api/v1/telegram/webhook/{assistant_id}`, иначе `error`.

Ошибка `getWebhookInfo` не валит запрос: отправка тестового сообщения выполняется в любом случае.

## 10. База знаний

Префикс: `/api/v1/workspaces`.

| Метод | Путь | Назначение | Роль | Тело запроса | Ответ |
|---|---|---|---|---|---|
| POST | `/{workspace_id}/knowledge/reindex` | Полная переиндексация базы знаний Workspace | админ | — | 202, `{"queued": N}` |
| GET | `/{workspace_id}/assistants/{assistant_id}/documents` | Список документов ассистента | участник | — (пагинация) | массив документов |
| POST | `/{workspace_id}/assistants/{assistant_id}/documents` | Загрузить документы | участник | multipart `files`: pdf, docx, txt, md, csv, html до 20 МБ | 201, массив документов |
| GET | `/{workspace_id}/assistants/{assistant_id}/documents/{document_id}` | Один документ | участник | — | документ |
| DELETE | `/{workspace_id}/assistants/{assistant_id}/documents/{document_id}` | Удалить документ, файл и векторы | участник | — | 204 |
| POST | `/{workspace_id}/assistants/{assistant_id}/documents/{document_id}/reindex` | Переиндексировать документ | участник | — | 202, документ |

Документ (`DocumentRead`): `id`, `assistant_id`, `workspace_id`, `filename`,
`content_type`, `ext`, `size_bytes`, `status` (`uploaded`, `processing`, `ready`,
`error`), `error_message`, `chunks_count`, `progress` (0–100), `created_at`.

При загрузке проверяются расширение, сигнатура файла (для pdf и docx) и читаемость
парсером; лимит — 20 документов на ассистента и 20 МБ на файл. Индексация выполняется
фоновой задачей, поэтому сразу после загрузки статус `uploaded` или `processing`.

**Полная переиндексация.** `POST /api/v1/workspaces/{workspace_id}/knowledge/reindex`
(`ReindexWorkspaceAction`, `backend/app/modules/knowledge/actions/reindex_workspace_action.py`)
удаляет коллекцию Qdrant Workspace целиком, сбрасывает все документы Workspace в
`uploaded` (`progress = 0`, `chunks_count = 0`, `error_message = null`), обнуляет сигнатуру
индекса (`embedding_index_signature`, `embedding_index_model`, `embedding_index_dim`) и
ставит задачу `index_document` на каждый документ. Ответ — `202` с `{"queued": N}` —
числом поставленных в очередь документов; эмбеддинги считает воркер, запрос их не ждёт.
Сигнатура индекса запишется заново при первой успешной индексации. Постановка задач идёт
через `safe_enqueue`: сбой очереди только логируется, ответ всё равно `202`, документы
остаются в `uploaded` до повторной постановки. Переиндексация нужна после смены
провайдера, адреса или модели эмбеддингов: пока индекс несовместим
(`embedding_reindex_required = true` в карточке Workspace), поиск по локальной базе в
диалоге пропускается. Переиндексация одного документа — прежний
`POST .../documents/{document_id}/reindex` (доступен участнику).

### Внешняя база знаний

Настройки внешней базы знаний rag-search хранятся на ассистенте, а не на Workspace.

| Метод | Путь | Назначение | Роль | Тело запроса | Ответ |
|---|---|---|---|---|---|
| GET | `/{workspace_id}/assistants/{assistant_id}/external-knowledge` | Настройки внешней базы знаний | участник | — | `enabled`, `url`, `project_id`, `api_key_masked` |
| PUT | `/{workspace_id}/assistants/{assistant_id}/external-knowledge` | Сохранить настройки | админ | `enabled`, `url`, `project_id`, `api_key?`, `clear_api_key?` | `enabled`, `url`, `project_id`, `api_key_masked` |
| POST | `/{workspace_id}/assistants/{assistant_id}/external-knowledge/check` | Проверить подключение | участник | опционально `url`, `project_id`, `api_key` | `ok`, `status`, `message` |

`ExternalKnowledgeSettingsRead`: `enabled` (`bool`, по умолчанию `false`), `url` (`string | null`),
`project_id` (`string | null`), `api_key_masked` (`string | null`). API возвращает ключ только
маской (`SecretCipher.masked`), сам ключ не отдаётся и не пишется в логи.

Правила `PUT`:

- непустой `api_key` заменяет ключ и шифруется; отсутствующий или пустой `api_key`
  сохраняет прежний ключ;
- `clear_api_key = true` очищает сохранённый ключ; одновременно передать непустой `api_key`
  и `clear_api_key = true` нельзя — `422 validation_failed`;
- пустые `url` и `project_id` сохраняются как `null`; непустой `url` должен быть `https` с
  хостом и пройти SSRF-guard (`backend/app/shared/ssrf.py`): запрещены пробелы внутри
  адреса (крайние обрезаются), обратные слэши, логин/пароль в адресе, приватные, loopback,
  link-local, multicast, reserved и неглобальные адреса. Hostname резолвится, и все
  полученные адреса должны быть публичными;
  ошибка или пустой DNS-ответ — отказ. Исключение — `EXTERNAL_KB_ALLOWED_HOSTS` (точные
  hostname через запятую, только для разработки и тестов): для них DNS- и IP-проверка не
  выполняется, но `https` и запрет userinfo остаются. Проверка идёт и при `enabled = false`;
  небезопасный адрес — `422 validation_failed`, `details.field = "url"`;
- длины полей: `url` — до 512 символов, `project_id` — до 128, `api_key` — до 512;
- при `enabled = true` обязательны `url`, `project_id` и ключ — новый или уже сохранённый;
  иначе доменная ошибка валидации (`validation_failed`). Уже сохранённые `http://` адреса
  после обновления отклоняются — замените их на `https://`.

`POST .../external-knowledge/check` отвечает `200` с `{ok, status, message}`; `message` на
русском. Непереданные или пустые `url`, `project_id`, `api_key` в теле берутся из сохранённых
настроек. Статусы: `ok` — подключение работает; `unauthorized` — ключ отклонён (`401`/`403`);
`not_found` — проект не найден (`404`); `invalid_url` — некорректная, небезопасная или
недоступная по DNS ссылка (сообщение guard объясняет причину); `unavailable` — сервис
недоступен (сетевая ошибка или `5xx`); `timeout` — истёк таймаут; `not_configured` — не
хватает настроек для проверки; `error` — прочий HTTP-статус, перенаправление `3xx` или
неожиданный сбой (реальный клиент сам возвращает `error` с сообщением «Не удалось проверить
подключение»). Если исключение выброшено наружу другой реализацией клиента, сервис отвечает
`200` с `ok = false`, `status = unavailable` и тем же сообщением. Редактор может читать
настройки и проверять подключение, но не изменять их; чужой ассистент — `404 not_found`.

Сервис rag-search (базовый URL вида `https://rag.w1do.ru/api/v1`) проверяется запросом
`GET {base}/projects/{project_id}` с заголовком `X-Api-Key`. Перед каждым запросом
`RagSearchClient` заново проверяет адрес SSRF-guard'ом (изменение DNS после сохранения
ловится) и не следует перенаправлениям: `3xx` — ошибка (`RagSearchError` со статусом
`error` или `status = "error"` при проверке). Поиск идёт через `POST {base}/search` с
заголовком `X-Api-Key` и телом `{"project_id", "query", "limit"}` (клиент обрезает `query`
до 2000 символов и ограничивает `limit` диапазоном 1–50); ответ — `hits` (`source_id`,
`title`, `version`, `text`, `score`, `locator`) и `warning` (`null` или строка). Ошибки
сервиса приходят как `{"detail": {"code", "message"}}`, `401` — `unauthorized`. Используется
`/search` (хиты с источниками), а не `/context`. Таймаут запроса —
`RAG_SEARCH_TIMEOUT_SECONDS` (по умолчанию 15 секунд). Как источники попадают в ответ
ассистента — в [architecture.md](architecture.md) (раздел 6, шаг 9).

## 11. Telegram

Префикс: `/api/v1/telegram`.

| Метод | Путь | Назначение | Роль | Тело запроса | Ответ |
|---|---|---|---|---|---|
| POST | `/webhook/{assistant_id}` | Приём обновлений Telegram | заголовок `X-Telegram-Bot-Api-Secret-Token` | объект Update из Bot API | `{"ok": true}` (или `503 queue_unavailable` при недоступной очереди) |

Регистрацию webhook выполняет `POST .../activate`, а также создание ассистента и
`PATCH` включённого ассистента. После `setWebhook` backend вызывает `getWebhookInfo` и сверяет адрес.
Ответ `200` от `setWebhook` ещё не означает успеха: при пустом или чужом адресе ассистент получает
`webhook_status = error`, а `webhook_error` содержит фактический адрес и последнюю ошибку доставки.
Ассистент становится активным (`is_active = true`) только при `webhook_status = ok`. Если
`TELEGRAM_WEBHOOK_BASE_URL` указывает на хост прокси Bot API, `setWebhook` не вызывается, и
`webhook_error` содержит предупреждение об этом. Подробности — в [operations.md](operations.md).

Ответы вебхука:

- `404` — ассистента с таким `assistant_id` нет;
- `403` — секрет не совпал с `assistant.webhook_secret`;
- `400` — тело не JSON-объект или в нём нет `update_id`;
- `503 queue_unavailable` — обновление принято, но задачу `handle_update` не удалось
  поставить в очередь (Redis или arq недоступны): запись `processed_updates` удаляется,
  чтобы Telegram повторил доставку;
- `{"ok": true}` — обновление принято, уже обработано ранее (идемпотентность по
  `update_id`) или ассистент выключен.

Обработка выполняется в воркере: маршрут только проверяет секрет, фиксирует `update_id`
в `processed_updates` и ставит задачу `handle_update` в очередь. Если постановка не
удалась, запись `processed_updates` удаляется отдельной транзакцией, а ответ — `503`,
чтобы Telegram повторил доставку после восстановления очереди. Подробный маршрут
сообщения — в [architecture.md](architecture.md).

## 12. Вовлечение пользователей

Префикс: `/api/v1/workspaces`.

| Метод | Путь | Назначение | Роль | Тело запроса | Ответ |
|---|---|---|---|---|---|
| GET | `/{workspace_id}/assistants/{assistant_id}/users` | Пользователи бота, фильтры `tag` и `search` | админ | — (пагинация) | `{items[], total}` |
| GET | `/{workspace_id}/assistants/{assistant_id}/users/tags` | Теги и количество пользователей | админ | — (пагинация) | массив `tag`, `count` |
| GET | `/{workspace_id}/assistants/{assistant_id}/users/{bot_user_id}` | Карточка пользователя бота | админ | — | пользователь бота |
| GET | `/{workspace_id}/assistants/{assistant_id}/users/{bot_user_id}/messages` | История сообщений, `limit` 1–200 (по умолчанию 50) | админ | — | массив `id`, `role`, `content`, `sources`, `is_fallback`, `is_escalation`, `created_at` |
| PATCH | `/{workspace_id}/assistants/{assistant_id}/users/{bot_user_id}` | Заменить ручные теги | админ | `tags_manual` (до 20 тегов по 32 символа) | пользователь бота |
| POST | `/{workspace_id}/assistants/{assistant_id}/broadcasts` | Создать рассылку | админ | `tag` (пусто — все пользователи), `text` до 4096 | 201, рассылка |
| GET | `/{workspace_id}/assistants/{assistant_id}/broadcasts` | История рассылок ассистента | админ | — (пагинация) | массив рассылок |
| GET | `/{workspace_id}/assistants/{assistant_id}/broadcasts/{broadcast_id}` | Одна рассылка | админ | — | рассылка |
| POST | `/{workspace_id}/assistants/{assistant_id}/broadcasts/{broadcast_id}/cancel` | Отменить незавершённую рассылку | админ | — | рассылка |

Пользователь бота (`BotUserRead`): `id`, `telegram_user_id`, `username`, `first_name`,
`last_name`, `language_code`, `tags`, `tags_manual`, `is_blocked`, `messages_count`,
`first_seen_at`, `last_message_at`, `last_reactivation_at`.

Рассылка (`BroadcastRead`): `id`, `assistant_id`, `tag`, `text`, `status` (`draft`,
`queued`, `sending`, `done`, `failed`, `cancelled`), `total`, `sent`, `failed`, `blocked`,
`created_by_id`, `started_at`, `finished_at`, `created_at`.

Ограничения: не более одной рассылки в час на ассистента (`broadcast_rate_limited`,
`409`), скорость отправки — `BROADCAST_MESSAGES_PER_SECOND` (25 сообщений в секунду).
Если под выбранный тег не подходит ни один пользователь, рассылка не создаётся — `400`
с кодом `bad_request`. Если задача не встала в очередь (Redis или arq недоступны), рассылка
сохраняется со статусом `failed`, а ответ — `503` с кодом `queue_unavailable`.
Повтор отправки уже созданной рассылки отдельным эндпоинтом не предусмотрен.

## 13. Заявки

Префикс: `/api/v1/workspaces`. Заявку создаёт бот (свободный диалог или сценарий), панель
её читает, повторяет доставку карточки администраторам и отмечает обработанной. Поток
заявки — в [architecture.md](architecture.md) (раздел 6), пользовательская часть — в
[user-guide.md](user-guide.md).

| Метод | Путь | Назначение | Роль | Тело / параметры | Ответ |
|---|---|---|---|---|---|
| GET | `/{workspace_id}/assistants/{assistant_id}/leads` | Список заявок ассистента, новые первыми | участник | `status`, `delivery_status`, пагинация | массив `LeadRead` |
| GET | `/{workspace_id}/assistants/{assistant_id}/leads/{lead_id}` | Одна заявка | участник | — | `LeadRead` |
| POST | `/{workspace_id}/assistants/{assistant_id}/leads/{lead_id}/resend` | Повторно отправить карточку всем `admin_ids` и обновить `delivery_*` | админ | — | `LeadRead` |
| PATCH | `/{workspace_id}/assistants/{assistant_id}/leads/{lead_id}` | Статус из панели | админ | `status`: `new` или `done` | `LeadRead` |

`LeadRead`: `id`, `workspace_id`, `assistant_id`, `bot_user_id`, `conversation_id`,
`channel` (`telegram`, `api`, `avito`, `max`), `external_user_id`, `source` (`chat`,
`scenario`), `client_name`, `contact`, `service`, `preferred_time`, `comment`, `details`,
`status`, `delivery_status`, `delivered_count`, `delivery_errors` (список `{chat_id, error}`),
`decided_by` (устаревшее поле, всегда `null`), `created_at`, `updated_at`,
`delivered_at`.

Статусы: `status` — `new` (ждёт обработки) и `done` (обработана); `delivery_status` —
`pending` (заявка сохранена, карточка ещё не уходила: тест-чат панели), `delivered`, `partial`
(часть администраторов не получила), `failed`, `no_admins`.

Особенности:

- заявка сохраняется до отправки карточки, поэтому `resend` работает и после отметки
  «обработана», и когда Telegram был недоступен: он заново пишет `delivered_count`,
  `delivery_errors` и `delivered_at`;
- `PATCH` меняет только статус в базе: карточку в Telegram панель не правит и клиенту ничего
  не отправляет, а неизвестный статус даёт `422 validation_failed`;
- одинаковое обращение того же `external_user_id` за 10 минут — та же заявка, второй записи
  не появляется;
- заявка другого ассистента в этом `assistant_id` не находится: `404 not_found`.

## 14. Конструктор сценариев

Префикс: `/api/v1/workspaces`. Пользовательская часть — в [scenarios.md](scenarios.md),
место домена в пайплайне ответа — в [architecture.md](architecture.md).

Библиотека сценариев живёт на уровне Workspace, активации — у ассистента. Черновик
правится в `scenario.draft_graph`, публикация создаёт неизменяемую версию в
`scenario_version`; бот исполняет только опубликованные и включённые активации.
Лимиты библиотеки — переменные окружения `SCENARIO_*` (значения и таблица — в
[scenarios.md](scenarios.md)).

### Библиотека и CRUD

| Метод | Путь | Назначение | Роль | Тело запроса | Ответ |
|---|---|---|---|---|---|
| GET | `/{workspace_id}/scenarios` | Библиотека проекта, фильтр `status` (`draft` или `published`) | участник | — (пагинация) | массив карточек сценария |
| POST | `/{workspace_id}/scenarios` | Создать черновик | админ | `name` (1–255), `priority` (0–100, по умолчанию 0), `triggers[]` (необязательный, до 30 фраз по 2–64 символа) | 201, сценарий с деталями |
| GET | `/{workspace_id}/scenarios/{scenario_id}` | Сценарий с черновиком, активной версией и проблемами графа | участник | — | сценарий с деталями |
| PATCH | `/{workspace_id}/scenarios/{scenario_id}` | Переименовать, сменить приоритет, заменить триггеры или черновик | админ | `name`, `priority`, `triggers`, `graph` — все необязательные | сценарий с деталями |
| DELETE | `/{workspace_id}/scenarios/{scenario_id}` | Удалить сценарий вместе с версиями и активациями | админ | — | 204 |

`PATCH` с полем `graph` заменяет черновик целиком, а не сливает с прежним; явный
`"graph": null` очищает черновик. Структурные нарушения схемы (например, семь кнопок в
ноде или поле вне контракта) отклоняются сразу — `422 validation_failed` со списком полей.
Проблемы валидатора (пустой текст, кнопка без ветки, недостижимая нода, нет стартовой)
сохраняются вместе с черновиком: их список приходит в `validation`, а публикацию они
блокируют.

`triggers` — триггерные фразы сценария, по которым бот запускает его до вызова
LLM-классификатора. Сервер нормализует список: обрезает края, приводит к нижнему регистру,
схлопывает повторные пробелы, выбрасывает пустые строки и дубли. Лимиты — до 30 фраз,
длина каждой 2–64 символа; нарушение — `422 validation_failed`. `PATCH` с `triggers`
заменяет список целиком, `"triggers": []` очищает его, отсутствие поля список не меняет.
Фразы хранятся в записи сценария (не в версии), поэтому действуют без публикации, но
учитываются только у опубликованного и включённого у бота сценария. Уровни совпадения и
примеры — в [scenarios.md](scenarios.md).

`DELETE` необратим: каскадом удаляются `scenario_version` и `scenario_activation` —
сценарий исчезает у всех ботов, где был активирован. Ссылки в `intent_log`,
`scenario_dialog_state` и `scenario_generation` обнуляются (`ON DELETE SET NULL`), поэтому
история маршрутизации и собранные заявки остаются без привязки к сценарию.
Ответ — `204 No Content`; чужой или несуществующий сценарий — `404 not_found`, редактор —
`403 forbidden`. Флаг `is_read_only` удаление не блокирует — он запрещает только правку,
публикацию и откат.

Карточка сценария (`ScenarioRead`): `id`, `workspace_id`, `name`, `status` (`draft`,
`published`), `current_version`, `priority`, `triggers[]`, `is_read_only`, `created_by_id`,
`created_at`, `updated_at`. Сценарий с деталями (`ScenarioDetail`) добавляет `draft_graph`,
`active_graph` (граф активной версии или `null`) и `validation[]` — проблемы черновика с
полями `code`, `message`, `node_id`, `edge_id`.

### Публикация, версии и откат

| Метод | Путь | Назначение | Роль | Тело запроса | Ответ |
|---|---|---|---|---|---|
| POST | `/{workspace_id}/scenarios/{scenario_id}/publish` | Проверить черновик и создать неизменяемую версию | админ | — | сценарий с деталями, `status = published` |
| GET | `/{workspace_id}/scenarios/{scenario_id}/versions` | История версий | участник | — (пагинация) | массив версий |
| POST | `/{workspace_id}/scenarios/{scenario_id}/versions/{version_number}/rollback` | Переключить активную версию | админ | — | сценарий с деталями |

Версия (`ScenarioVersionRead`): `id`, `scenario_id`, `version_number`, `graph`,
`created_by_id`, `created_at`. Номера растут от 1; откат не создаёт новую версию, а
переключает `current_version` и оставляет историю без изменений. Несуществующий номер —
`404 not_found`.

### Активация у ассистента и порядок

| Метод | Путь | Назначение | Роль | Тело запроса | Ответ |
|---|---|---|---|---|---|
| GET | `/{workspace_id}/assistants/{assistant_id}/scenarios` | Сценарии бота с порядком приоритета | участник | — (пагинация) | массив активаций |
| POST | `/{workspace_id}/assistants/{assistant_id}/scenarios/{scenario_id}` | Активировать опубликованный сценарий | админ | — | 201, активация |
| PATCH | `/{workspace_id}/assistants/{assistant_id}/scenarios/{scenario_id}` | Включить или выключить без удаления активации | админ | `is_enabled` | активация |
| PUT | `/{workspace_id}/assistants/{assistant_id}/scenarios/order` | Задать порядок всех активаций сразу | админ | `scenario_ids[]` (1–100) | массив активаций |

Активация (`ScenarioActivationRead`): `id`, `workspace_id`, `assistant_id`, `scenario_id`,
`scenario_name`, `scenario_status`, `position`, `is_enabled`, `created_at`. Повторная
активация того же сценария дубль не создаёт, а включает существующую запись
(`is_enabled = true`). Новая активация встаёт в конец списка.

`PUT .../order` принимает **полный** набор активаций бота: несовпадение состава — `400
activation_order_mismatch`. Порядок (`position`, от 0) решает, какой сценарий выберет
классификатор; поле `priority` у самого сценария задаёт только порядок в библиотеке и то,
какие сценарии остаются редактируемыми при понижении лимита.

### Шаблоны, генерация и применение черновика

| Метод | Путь | Назначение | Роль | Тело запроса | Ответ |
|---|---|---|---|---|---|
| GET | `/{workspace_id}/scenarios/templates` | Каталог заготовок, без вызова LLM | участник | — | массив заготовок |
| POST | `/{workspace_id}/scenarios/generate` | AI-генерация черновика по промпту | админ | `prompt` (1–2000), `name` (необязательный, 1–255) | 201, черновик |
| POST | `/{workspace_id}/scenarios/{scenario_id}/apply` | Активировать черновик у ассистента | админ | `assistant_id` | `scenario`, `activation` |

Заготовка (`ScenarioTemplateRead`): `id`, `title`, `description`, `prompt`, `graph`.
Ответ генерации (`ScenarioGeneratedDraft`): `scenario` (карточка), `draft_graph`,
`warnings[]` (замечания валидатора), `attempts` (сколько раз вызывалась модель).
Генерация всегда сохраняет результат черновиком и не публикует его; лимит генераций
тратит только успешная генерация. `apply` создаёт активацию, но сценарий начнёт
отвечать только после публикации — маршрутизация читает опубликованные версии.

### JSON-схема графа v1

Схема версионируется полем `meta.schema_version`; поддерживается только `"1"`
(`SCHEMA_VERSION` в `backend/app/modules/scenarios/schemas.py`). Документ без этого поля
читается как v1, незнакомая версия отклоняется с `422 validation_failed`. Лишние поля
запрещены (`extra="forbid"`).

```json
{
  "nodes": [
    {
      "id": "start",
      "type": "message",
      "text": "Здравствуйте! Записать вас на сервис?",
      "buttons": [{"id": "b1", "label": "Да"}, {"id": "b2", "label": "Нет"}],
      "action": {"kind": "none"},
      "position": {"x": 0, "y": 0}
    }
  ],
  "edges": [
    {
      "id": "e1",
      "source": "start",
      "target": "form",
      "mode": "await_input",
      "condition": {"button_id": "b1"}
    }
  ],
  "meta": {"schema_version": "1", "start_node_id": "start", "fallback_node_id": null}
}
```

| Часть графа | Поля и ограничения |
|---|---|
| `nodes[]` | `id` — `[A-Za-z0-9_-]`, 1–64 символа; `type` — всегда `message`; `text` — до 1024 символов; `buttons[]` — до 6; `action.kind` — `none`, `handoff`, `collect_contact`, `collect_lead`; `position` — `x`, `y` |
| `buttons[]` | `id` — как `nodes[].id`; `label` — 1–64 символа, обрезается по краям |
| `edges[]` | `id`, `source`, `target`; `mode` — `await_input` (ждать ответ пользователя) или `continue` (идти сразу); `condition` — `button_id` и/или `intent` (до 255 символов) |
| `meta` | `schema_version` (`"1"`), `start_node_id`, `fallback_node_id`; пустая строка в двух последних читается как `null` |

Ожидание ввода в диалоге живёт 15 минут (`AWAIT_INPUT_TTL_MINUTES`). Проверки графа —
`backend/app/modules/scenarios/validation.py`; их коды и лимиты перечислены в
[scenarios.md](scenarios.md).

### Ошибки конструктора

| HTTP | `code` | Когда | `details` |
|---|---|---|---|
| 400 | `activation_order_mismatch` | `PUT .../order` получил неполный или чужой набор сценариев | — |
| 409 | `scenario_invalid` | публикация графа с ошибками валидатора | список проблем: `code`, `message`, `node_id`, `edge_id` |
| 409 | `scenario_not_published` | активация сценария без опубликованной версии | — |
| 409 | `scenario_limit_reached` | создание сценария или AI-генерация сверх `SCENARIO_LIMIT` | `{"limit": N, "current": N}` |
| 409 | `scenario_nodes_limit_reached` | в графе больше `SCENARIO_NODES_LIMIT` нод | `{"limit": N, "current": N}` |
| 409 | `scenario_read_only` | правка, публикация или откат сценария сверх лимита библиотеки | — |
| 409 | `scenario_generation_limit_reached` | исчерпан месячный лимит `SCENARIO_GENERATION_LIMIT` | `{"limit": N, "current": N}` |
| 422 | `scenario_generation_failed` | ни одна попытка модели не дала граф по схеме v1 | `{"attempts": N, "reason": "…"}` |

Флаг `is_read_only` пересчитывается при каждом чтении библиотеки или сценария: за
пределами первых `SCENARIO_LIMIT` сценариев (по `priority`, затем по времени создания)
сценарии остаются в библиотеке, но не редактируются. Проверяют флаг `PATCH`, `publish` и
`rollback`; удаление и `apply` остаются доступными.

Чтение — роль «участник»; создание, правка, публикация, откат, активация и генерация —
«админ» (owner или admin). Редактор получает `403 forbidden`.

## 15. API-ключи ассистента

Префикс: `/api/v1/workspaces/{workspace_id}/assistants/{assistant_id}/api-keys`; все
маршруты — админ (`WorkspaceAdmin`), редактор получает `403 forbidden`. Реализация —
`backend/app/modules/public_api/panel_router.py`, права — `public_api/scopes.py`.

| Метод | Путь | Назначение | Тело запроса | Ответ |
|---|---|---|---|---|
| GET | `` | Список ключей ассистента | — (пагинация) | массив `ApiKeyRead` |
| POST | `` | Выпустить ключ | необязательное `{"scopes": [...]}` | 201, `ApiKeyCreated` |
| POST | `/rotate` | Перевыпустить: отозвать активные и выпустить новый | необязательное `{"scopes": [...]}` | 201, `ApiKeyCreated` |
| POST | `/{key_id}/revoke` | Отозвать ключ | — | `ApiKeyRead` (`is_active = false`, `revoked_at`) |

`ApiKeyRead`: `id`, `masked` (`ast_XXXX…YYYY`), `prefix`, `last4`, `scopes`, `is_active`,
`created_at`, `revoked_at`, `last_used_at`; `ApiKeyCreated` добавляет `key` — полное
значение ключа показывается один раз при выпуске и перевыпуске, в базе хранится только
sha256-хеш. Второй активный ключ вернуть нельзя — `409 conflict` (используйте перевыпуск).

Права ключа (`scopes`) — значения `query`, `tasks`, `task_status`, `modules`; без
явного списка новый ключ и ключи, выпущенные до миграции `0016_api_key_scopes`, получают
все четыре (`DEFAULT_API_KEY_SCOPES`). При создании без тела или с `{"scopes": null}` —
все права; при перевыпуске без тела права остаются от текущего активного ключа. Явный
список нормализуется (обрезка, уникальность с сохранением порядка); пустой список или
неизвестное значение — `422 validation_failed`. `ApiKeyRead`/`ApiKeyCreated` всегда
возвращают `scopes`.

Какие права нужны публичным маршрутам, описано в разделе 16; `modules` требуется всем
публичным маршрутам модулей (`/api/v1/public/modules/<key>/*`). Права не заменяют
проверки активности ключа, `assistant.api_enabled`, установки/включения модуля и rate
limit: например, ключ с `query` без `tasks` на `POST /api/v1/public/assistant/tasks`
получает `403 insufficient_scope` с `details.required_scope = "tasks"`.

```bash
# выпуск ключа только на запросы и статус задач
curl -s -X POST \
  http://localhost:8000/api/v1/workspaces/$WORKSPACE_ID/assistants/$ASSISTANT_ID/api-keys \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"scopes": ["query", "task_status"]}'

# перевыпуск с другим набором прав; без тела права сохраняются
curl -s -X POST \
  http://localhost:8000/api/v1/workspaces/$WORKSPACE_ID/assistants/$ASSISTANT_ID/api-keys/rotate \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"scopes": ["query", "tasks", "task_status", "modules"]}'
```

## 16. Публичный API

Префикс: `/api/v1/public`. Авторизация — ключ ассистента `Authorization: Bearer ast_…`
(выпускается в разделе 15). Реализация — `backend/app/modules/public_api/router.py`;
публичные маршруты модулей монтируются в `/api/v1/public/modules/<key>/...`
(«Записи» — [modules/booking.md](modules/booking.md), раздел 12).

| Метод | Путь | Назначение | Scope | Ответ |
|---|---|---|---|---|
| POST | `/assistant/query` | Синхронный ответ ассистента | `query` | `AssistantReplyDTO` |
| POST | `/assistant/tasks` | Поставить асинхронную задачу | `tasks` | 202, `PublicTaskAccepted` (`task_id`, `status`) |
| GET | `/assistant/tasks/{task_id}` | Статус и результат задачи | `task_status` | `PublicTaskStatus` (`task_id`, `status`, `reply`, `error`) |

Тело `PublicQueryRequest`: `assistant_id` (UUID), `message` (1–4000), `external_user_id`
(1–255), `channel` (`api`, `avito`, `max`; по умолчанию `api`). Ключ выдан конкретному
ассистенту: чужой `assistant_id` в теле — `403 forbidden`, данные и баланс не
затрагиваются. Ответ `AssistantReplyDTO`: `text`, `buttons`, `links`, `actions`,
`scenario_id`, `node_id`, `sources`, `fallback`, `lead_id`, `lead_delivery_status`.
При `status = failed` в `PublicTaskStatus` поле `error` содержит `code` из журнала и
обобщённое `message` «Не удалось получить ответ» (раздел 4).

В числе проверок публичного запроса: ключ (неизвестный или отозванный — `401
unauthenticated`), активность API ассистента (`403 api_disabled`), scope маршрута
(`403 insufficient_scope` с `details.required_scope`), совпадение `assistant_id`
(`403 forbidden`), баланс при включённом биллинге (`402 insufficient_funds`), лимит
запросов (`429 rate_limited`). Ошибки scopes не раскрывают ключ и не списывают
средства. Rate limit — по идентификатору ключа: `PUBLIC_API_RATE_LIMIT_PER_MINUTE` в
минуту (по умолчанию 60) на `query` и `tasks`; для `task_status` он в 10 раз выше.
Публичные маршруты модулей требуют scope `modules` и имеют отдельный счётчик лимита на
каждый маршрут (`PUBLIC_API_RATE_LIMIT_PER_MINUTE`).

```bash
curl -s -X POST https://panel.example.ru/api/v1/public/assistant/query \
  -H "Authorization: Bearer $AST_KEY" -H 'Content-Type: application/json' \
  -d '{"assistant_id":"<uuid>","message":"Сколько идёт доставка?",
       "external_user_id":"avito-user-42","channel":"avito"}'
```

## 17. Аудит-журнал

Журнал действий платформы: таблица `audit_logs` (модель `AuditLog`,
`backend/app/modules/audit/`, миграция `0015_audit_log`). Запись добавляет
`record_audit` в транзакции вызывающего действия; коммит делает вызывающий обработчик,
поэтому незафиксированное действие следа не оставляет. `AuditLogRead`: `id`,
`workspace_id` (`null` у глобальных действий суперадминистратора), `actor_user_id`,
`actor_email` (снимок на момент действия), `action`, `target_type`, `target_id`,
`details`, `created_at`. Секреты в журнал не пишутся: `details` содержит идентификаторы,
префиксы, суммы, роли, e-mail приглашённого и имена полей.

| Метод | Путь | Роль | Query |
|---|---|---|---|
| GET | `/api/v1/workspaces/{workspace_id}/audit-logs` | `WorkspaceAdmin` (owner/admin; super-admin — owner) | `page`, `page_size` (по умолчанию 100, до 200), `action`, `target_type` |
| GET | `/api/v1/admin/audit-logs` | `SuperAdmin` | `page`, `page_size`, `workspace_id`, `action` |

Ответ — массив `AuditLogRead` текущей страницы, новые первыми (`created_at` по убыванию,
затем `id`); общее число не возвращается. Записи workspace-маршрута отфильтрованы по
`workspace_id` из пути; платформенный маршрут видит все аккаунты и глобальные записи
(`workspace_id = null`). Неизвестный Workspace — `404 not_found`, редактор — `403
forbidden`, без токена — `401`. Автоочистки у журнала нет: `cleanup_expired_tokens` его
не удаляет; отдельного экрана в панели в текущей версии нет.

Записанные действия (`action`, `target_type`, `target_id`, `details`):

| `action` | Цель | `details` |
|---|---|---|
| `workspace.invite_created` | `invite` (id приглашения) | `email`, `role` |
| `workspace.invite_revoked` | `invite` (id приглашения) | `null` |
| `workspace.invite_accepted` | `invite` (id приглашения) | `email`, `role` |
| `api_key.created`, `api_key.rotated`, `api_key.revoked` | `api_key` (id ключа) | `assistant_id`, `key_id`, `prefix`, `last4` |
| `billing.request_price_updated` | `billing_settings` (`null`) | `request_price_minor`; `workspace_id = null` |
| `billing.balance_topped_up` | `workspace` (id) | `amount_minor`, `credited_minor`, `bonus_minor`, `promo_code`; только когда баланс изменился — идемпотентный повтор без дубля |
| `billing.promo_created` | `promo_code` (id) | `code`, `kind`, `percent`, `is_active`; `workspace_id = null` |
| `billing.promo_updated` | `promo_code` (id) | `code`, `fields` (отсортированные имена изменённых полей); `workspace_id = null` |
| `billing.promo_deleted` | `promo_code` (id) | `code`; `workspace_id = null` |
| `module.installed` | `module` (ключ) | `module_key`, `version`, `previous_version`; только успешная установка/обновление, не идемпотентный повтор и не ошибка |
| `module.uninstalled` | `module` (ключ) | `module_key`, `version` |
| `module.assistant_settings_updated` | `assistant_module` (ключ) | `assistant_id`, `enabled`, `module_key` |

## 18. Служебные маршруты

| Метод | Путь | Назначение | Роль | Ответ |
|---|---|---|---|---|
| GET | `/api/v1/live` | Liveness: процесс жив и принимает HTTP, зависимости не проверяются | без токена | `200` `{"status": "ok"}` |
| GET | `/api/v1/ready` | Readiness: доступность БД и Redis | без токена | `200` `{"status": "ok", "db": "ok", "redis": "ok"\|"skipped"}` или `503` `{"status": "degraded", "db": "ok"\|"error", "redis": "ok"\|"error"\|"skipped"}` |
| GET | `/api/v1/health` | Доступность базы | без токена | `200` `{"status": "ok", "db": "ok"}` или `503` `{"status": "degraded", "db": "error"}` |

Маршруты объявлены в `backend/app/main.py`, а не в модуле, поэтому в счёт маршрутов
`@router.*` не входят. `/live` используют `HEALTHCHECK` образа и healthcheck контейнера
`backend`, `/ready` — readiness-проверка оркестратора, `/health` остаётся для диагностики
доступности базы. `"redis": "skipped"` означает, что Redis-клиент не создан при старте
(Redis недоступен или `REDIS_URL` пуст): при доступной БД `/ready` отвечает `200`;
подробности — в [operations.md](operations.md).

## 19. Сводка

| Модуль | Файл | Маршрутов |
|---|---|---|
| Аутентификация | `backend/app/modules/auth/router.py` | 7 |
| Workspace | `backend/app/modules/workspaces/router.py` (`router`) | 9 |
| Приглашения | `backend/app/modules/workspaces/router.py` (`invites_router`) | 2 |
| Ассистенты | `backend/app/modules/assistants/router.py` | 11 |
| Чат и проверка доставки | `backend/app/modules/chat/router.py` | 4 |
| База знаний | `backend/app/modules/knowledge/router.py` | 9 |
| Telegram | `backend/app/modules/telegram/router.py` | 1 |
| Вовлечение | `backend/app/modules/engagement/router.py` | 9 |
| Конструктор сценариев | `backend/app/modules/scenarios/router.py` | 15 |
| Заявки | `backend/app/modules/leads/router.py` | 4 |
| API-ключи | `backend/app/modules/public_api/panel_router.py` | 4 |
| Публичный API | `backend/app/modules/public_api/router.py` | 3 |
| Аудит-журнал | `backend/app/modules/audit/router.py` | 2 |
| **Итого** | | **80** |

Из 80 маршрутов 78 объявлены декораторами (`@router.*`, у платформенного журнала —
`@admin_router.get`), 2 — через `invites_router`. Ещё 32 в таблицу не входят: `billing`
(11) в этом документе не описаны; ядро модулей (5) и «Записи» (16) — в
[modules.md](modules.md) и [modules/booking.md](modules/booking.md). Плюс служебный
служебные `GET /api/v1/live`, `GET /api/v1/ready` и `GET /api/v1/health` в
`backend/app/main.py`.
