# REST API

Справочник по HTTP API платформы. Все маршруты собраны из
`backend/app/modules/*/router.py`; описание отражает текущее состояние кода.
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
- Файлы и аватары раздаются статикой по `/media` (`StaticFiles` в `backend/app/main.py`).

**Сколько маршрутов.** В модулях, описанных в этом документе, объявлено **70** маршрутов:
**68** через декораторы `@router.*` и **2** через второй роутер `invites_router` в
`backend/app/modules/workspaces/router.py` (приглашения по адресу `/api/v1/invites`).
Общий `grep -rhnE "@router\.(get|post|patch|put|delete)" backend/app/modules/*/router.py |
wc -l` вернёт больше (**74**): в документе пока не описаны маршруты модулей `billing`
(`billing/router.py`, 3) и `public_api` (`public_api/router.py`, 3; выпуск и отзыв ключей —
`public_api/panel_router.py`, 4). Дополнительно есть служебный `GET /api/v1/health`,
объявленный в `backend/app/main.py` декоратором `@app.get`; он не входит ни в одно из этих
чисел и описан отдельным разделом.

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
  `invalid_refresh_token`.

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
  }
}
```

`details` заполняется не всегда: у `429` это `{"retry_after": 60, "limit": 10}`, у
`validation_failed` — список полей с ошибками.

| HTTP | `code` | Когда |
|---|---|---|
| 400 | `bad_request` | некорректный запрос, в том числе `405` от роутера |
| 400 | `unsupported_file` | расширение файла не поддерживается |
| 400 | `file_too_large` | файл больше 20 МБ (документ) или 2 МБ (аватар) |
| 400 | `file_corrupted` | файл повреждён, защищён паролем или это не картинка |
| 400 | `invalid_bot_token` | Telegram не принял токен бота |
| 400 | `llm_not_configured` | не задан ключ Workspace и нет глобального ключа LLM |
| 401 | `unauthenticated` | нет или истёк access-токен |
| 401 | `invalid_refresh_token` | refresh-сессия недействительна, отозвана или истекла |
| 403 | `forbidden` | нет членства или роль ниже требуемой; неверный секрет вебхука |
| 404 | `not_found` | объект не найден (в том числе чужой Workspace) |
| 409 | `conflict` | конфликт данных, например дубликат |
| 409 | `documents_limit_reached` | больше 20 документов на ассистента |
| 409 | `broadcast_rate_limited` | рассылка уже запускалась в этот час |
| 422 | `validation_failed` | ошибка валидации тела или query; `details` — список полей |
| 429 | `rate_limited` | превышен лимит запросов, `details.retry_after` — через сколько секунд повторить |
| 500 | `internal_error` | необработанная ошибка сервера |
| 502 | `telegram_error` | Telegram Bot API недоступен |
| 502 | `llm_provider_error` | LLM-провайдер недоступен или вернул неверные данные |
| 502 | `bad_gateway` | прочие ответы 502 от роутера |

Источник соответствий — `backend/app/core/errors.py` (`STATUS_TO_CODE` и доменные
исключения) и `backend/app/shared/responses.py` (`error_payload`).

Коды конструктора сценариев (`scenario_invalid`, `scenario_not_published`,
`scenario_limit_reached`, `scenario_nodes_limit_reached`, `scenario_generation_limit_reached`,
`scenario_read_only`, `scenario_generation_failed`, `activation_order_mismatch`) вынесены в
таблицу §13 вместе с содержимым `details`.

## 5. Пагинация

Маршруты, которые отдают списки через `page_params`, принимают query-параметры `page`
(от 1, по умолчанию 1) и `page_size` (от 1 до 200, по умолчанию 100) и возвращают
массив элементов текущей страницы (`backend/app/shared/pagination.py`). Общее
количество в этих ответах не передаётся, кроме списка пользователей бота: он отдаёт
`{items, total}`.

## 6. Аутентификация — маршруты

Префикс: `/api/v1/auth`.

| Метод | Путь | Назначение | Роль | Тело запроса | Ответ |
|---|---|---|---|---|---|
| POST | `/register` | Регистрация по email и паролю | без токена, rate limit | `email`, `password` (8–128), `full_name` | 201, пользователь: `id`, `email`, `full_name`, `is_superadmin`, `is_email_confirmed` |
| POST | `/confirm-email` | Подтвердить email по токену из письма | без токена, rate limit | `token` | `email`, `is_email_confirmed` |
| POST | `/resend-confirmation` | Повторно отправить письмо подтверждения | вход, rate limit | — | `status` («sent»), `email` |
| POST | `/login` | Вход: access-токен в теле, refresh-токен в cookie | без токена, rate limit | `email`, `password`, `remember_me` | `access_token`, `token_type`, `expires_in`, `user`; `Set-Cookie: refresh_token` |
| POST | `/refresh` | Ротация сессии по cookie | без токена, нужна cookie | — | как у `/login`, плюс новая cookie |
| POST | `/logout` | Отозвать сессию и удалить cookie | без токена, нужна cookie | — | 204 |
| GET | `/me` | Текущий пользователь и его роли по Workspace | вход | — | `id`, `email`, `full_name`, `is_superadmin`, `is_email_confirmed`, `memberships[]` (`workspace_id`, `workspace_name`, `role`) |

## 7. Workspace и приглашения

Префикс: `/api/v1/workspaces`.

| Метод | Путь | Назначение | Роль | Тело запроса | Ответ |
|---|---|---|---|---|---|
| GET | `` | Список доступных Workspace | вход | — (пагинация) | массив `id`, `name`, `slug`, `role`, `created_at` |
| POST | `` | Создать Workspace; автор становится owner | вход | `name` | 201, карточка Workspace с `role` |
| GET | `/{workspace_id}` | Карточка Workspace | участник | — | `id`, `name`, `slug`, `role`, `llm_api_key_masked`, `created_at`, `updated_at` |
| PATCH | `/{workspace_id}` | Переименовать Workspace, задать или сбросить ключ LLM | админ | `name`, `llm_api_key` (пустая строка сбрасывает ключ) | карточка Workspace |
| DELETE | `/{workspace_id}` | Удалить Workspace со всеми ассистентами, документами и коллекцией Qdrant | владелец | query `confirm=true` | 204 |
| GET | `/{workspace_id}/members` | Участники Workspace | участник | — (пагинация) | массив `user_id`, `email`, `full_name`, `role`, `created_at` |
| POST | `/{workspace_id}/invites` | Пригласить по email | админ | `email`, `role` (`admin` или `editor`) | 201, `id`, `email`, `role`, `expires_at`, `token` |
| GET | `/{workspace_id}/invites` | Ожидающие приглашения | админ | — (пагинация) | массив `id`, `email`, `role`, `expires_at` |
| DELETE | `/{workspace_id}/invites/{invite_id}` | Отозвать приглашение | админ | — | 204 |

Токен приглашения возвращается в ответе на создание, поэтому приглашение работает и без
настроенного SMTP. Срок жизни — 7 дней (`INVITE_TTL_DAYS`).

**Приглашения.** Отдельный роутер `invites_router`, префикс `/api/v1/invites`
(два маршрута, объявлены не через `@router.*`).

| Метод | Путь | Назначение | Роль | Тело запроса | Ответ |
|---|---|---|---|---|---|
| GET | `/api/v1/invites/{token}` | Публичная карточка приглашения для экрана принятия | без токена, rate limit | — | `workspace_name`, `email`, `role`, `expires_at`, `status` (`pending`, `accepted`, `expired`) |
| POST | `/api/v1/invites/{token}/accept` | Принять приглашение и стать участником | вход | — | `workspace_id`, `role` |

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
| POST | `/{workspace_id}/assistants/{assistant_id}/test-chat` | Ответ ассистента по базе знаний без Telegram | участник | `message` (до 8000), `history[]` (`role`, `content`) | `answer`, `sources[]` (`filename`, `page`, `score`, `origin` — `local` или `external`), `fallback`, `escalated`, `lead_id`, `lead_delivery_status` |
| POST | `/{workspace_id}/assistants/{assistant_id}/test-telegram` | Отправить тестовое сообщение администраторам бота и показать диагностику webhook | админ | — | `ok`, `delivered_to[]`, `failed[]` (`chat_id`, `error`), `webhook_url`, `pending_update_count`, `last_error_message`, `webhook_status` |

Тест-чат идёт тем же пайплайном, что и Telegram: если ключ LLM не задан или пайплайн
упал, ответ приходит нейтральным текстом с `escalated=true`, а код ответа остаётся `200`.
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
- пустые `url` и `project_id` сохраняются как `null`; непустой `url` должен быть `http` или
  `https` с хостом (проверяется и при `enabled = false`);
- длины полей: `url` — до 512 символов, `project_id` — до 128, `api_key` — до 512;
- при `enabled = true` обязательны `url`, `project_id` и ключ — новый или уже сохранённый;
  иначе доменная ошибка валидации (`validation_failed`).

`POST .../external-knowledge/check` отвечает `200` с `{ok, status, message}`; `message` на
русском. Непереданные или пустые `url`, `project_id`, `api_key` в теле берутся из сохранённых
настроек. Статусы: `ok` — подключение работает; `unauthorized` — ключ отклонён (`401`/`403`);
`not_found` — проект не найден (`404`); `invalid_url` — некорректная ссылка; `unavailable` —
сервис недоступен (сетевая ошибка или `5xx`); `timeout` — истёк таймаут; `not_configured` —
не хватает настроек для проверки; `error` — прочий HTTP-статус или неожиданный сбой
(реальный клиент сам возвращает `error` с сообщением «Не удалось проверить подключение»).
Если исключение выброшено наружу другой реализацией клиента, сервис отвечает `200` с
`ok = false`, `status = unavailable` и тем же сообщением. Редактор может читать настройки и
проверять подключение, но не изменять их; чужой ассистент — `404 not_found`.

Сервис rag-search (базовый URL вида `https://rag.w1do.ru/api/v1`) проверяется запросом
`GET {base}/projects/{project_id}` с заголовком `X-Api-Key`. Поиск идёт через
`POST {base}/search` с заголовком `X-Api-Key` и телом `{"project_id", "query", "limit"}`
(клиент обрезает `query` до 2000 символов и ограничивает `limit` диапазоном 1–50); ответ —
`hits` (`source_id`, `title`, `version`, `text`, `score`, `locator`) и `warning` (`null` или
строка). Ошибки сервиса приходят как
`{"detail": {"code", "message"}}`, `401` — `unauthorized`. Используется `/search` (хиты с
источниками), а не `/context`. Таймаут запроса — `RAG_SEARCH_TIMEOUT_SECONDS` (по умолчанию
15 секунд). Как источники попадают в ответ ассистента — в [architecture.md](architecture.md)
(раздел 6, шаг 9).

## 11. Telegram

Префикс: `/api/v1/telegram`.

| Метод | Путь | Назначение | Роль | Тело запроса | Ответ |
|---|---|---|---|---|---|
| POST | `/webhook/{assistant_id}` | Приём обновлений Telegram | заголовок `X-Telegram-Bot-Api-Secret-Token` | объект Update из Bot API | `{"ok": true}` |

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
- `{"ok": true}` — обновление принято, уже обработано ранее (идемпотентность по
  `update_id`) или ассистент выключен.

Обработка выполняется в воркере: маршрут только проверяет секрет и ставит задачу
`handle_update` в очередь. Подробный маршрут сообщения — в [architecture.md](architecture.md).

## 12. Вовлечение пользователей

Префикс: `/api/v1/workspaces`.

| Метод | Путь | Назначение | Роль | Тело запроса | Ответ |
|---|---|---|---|---|---|
| GET | `/{workspace_id}/assistants/{assistant_id}/users` | Пользователи бота, фильтры `tag` и `search` | админ | — | `{items[], total}` |
| GET | `/{workspace_id}/assistants/{assistant_id}/users/tags` | Теги и количество пользователей | админ | — | массив `tag`, `count` |
| GET | `/{workspace_id}/assistants/{assistant_id}/users/{bot_user_id}` | Карточка пользователя бота | админ | — | пользователь бота |
| GET | `/{workspace_id}/assistants/{assistant_id}/users/{bot_user_id}/messages` | История сообщений, `limit` 1–200 (по умолчанию 50) | админ | — | массив `id`, `role`, `content`, `sources`, `is_fallback`, `is_escalation`, `created_at` |
| PATCH | `/{workspace_id}/assistants/{assistant_id}/users/{bot_user_id}` | Заменить ручные теги | админ | `tags_manual` (до 20 тегов по 32 символа) | пользователь бота |
| POST | `/{workspace_id}/assistants/{assistant_id}/broadcasts` | Создать рассылку | админ | `tag` (пусто — все пользователи), `text` до 4096 | 201, рассылка |
| GET | `/{workspace_id}/assistants/{assistant_id}/broadcasts` | История рассылок ассистента | админ | — | массив рассылок |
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
| GET | `/{workspace_id}/scenarios/{scenario_id}/versions` | История версий | участник | — | массив версий |
| POST | `/{workspace_id}/scenarios/{scenario_id}/versions/{version_number}/rollback` | Переключить активную версию | админ | — | сценарий с деталями |

Версия (`ScenarioVersionRead`): `id`, `scenario_id`, `version_number`, `graph`,
`created_by_id`, `created_at`. Номера растут от 1; откат не создаёт новую версию, а
переключает `current_version` и оставляет историю без изменений. Несуществующий номер —
`404 not_found`.

### Активация у ассистента и порядок

| Метод | Путь | Назначение | Роль | Тело запроса | Ответ |
|---|---|---|---|---|---|
| GET | `/{workspace_id}/assistants/{assistant_id}/scenarios` | Сценарии бота с порядком приоритета | участник | — | массив активаций |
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

## 15. Служебный маршрут

| Метод | Путь | Назначение | Роль | Ответ |
|---|---|---|---|---|
| GET | `/api/v1/health` | Проверка живости и доступности базы | без токена | `{"status": "ok", "db": "ok"}` или `503` `{"status": "degraded", "db": "error"}` |

Маршрут объявлен в `backend/app/main.py`, а не в модуле, поэтому в счёт 68
маршрутов `@router.*` не входит. Его используют healthcheck'и backend, а подробности
диагностики — в [operations.md](operations.md).

## 16. Сводка

| Модуль | Файл | Маршрутов |
|---|---|---|
| Аутентификация | `backend/app/modules/auth/router.py` | 7 |
| Workspace | `backend/app/modules/workspaces/router.py` (`router`) | 9 |
| Приглашения | `backend/app/modules/workspaces/router.py` (`invites_router`) | 2 |
| Ассистенты | `backend/app/modules/assistants/router.py` | 11 |
| Чат и проверка доставки | `backend/app/modules/chat/router.py` | 4 |
| База знаний | `backend/app/modules/knowledge/router.py` | 8 |
| Telegram | `backend/app/modules/telegram/router.py` | 1 |
| Вовлечение | `backend/app/modules/engagement/router.py` | 9 |
| Конструктор сценариев | `backend/app/modules/scenarios/router.py` | 15 |
| Заявки | `backend/app/modules/leads/router.py` | 4 |
| **Итого** | | **70** |

Из 70 маршрутов 68 объявлены декоратором `@router.*`, 2 — через `invites_router`.
Маршруты модулей `billing` и `public_api` в эту таблицу не входят — см. раздел 1. Плюс
служебный `GET /api/v1/health` в `backend/app/main.py`.
