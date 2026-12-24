# Безопасность

Модель безопасности платформы: что защищено, как проверяются права и что делать при
утечке. Источники: `backend/app/core/` (`crypto.py`, `security.py`, `rbac.py`,
`rate_limit.py`, `middleware.py`, `logging.py`, `config.py`),
`backend/app/shared/ssrf.py`, `backend/app/modules/auth/`,
`backend/app/modules/audit/`, `backend/app/modules/public_api/`,
`backend/app/core/modules/sources.py`, `backend/app/modules/chat/guard_in.py`,
`guard_out.py`, `pipeline.py`, `.pre-commit-config.yaml`, `.gitleaks.toml`,
`.gitignore`. Смежные документы: [architecture.md](architecture.md),
[api.md](api.md), [operations.md](operations.md), [deployment.md](deployment.md).

## 1. Принципы

- Мультитенантность: данные клиента ограничены его Workspace; проверка доступа — на
  сервере в каждой зависимости маршрута, а не в интерфейсе.
- Секреты в базе шифруются, в API возвращаются маской, в логи не попадают.
- Долгоживущие токены (refresh, приглашения) хранятся хешем: утечка дампа базы не даёт
  готовых сессий.
- Секреты не живут в репозитории: только `.env` и Environment Dokploy.

## 2. Шифрование секретов в базе

Секреты шифруются в полях:

- `assistants.bot_token_encrypted` — токен Telegram-бота;
- `assistants.external_kb_api_key_encrypted` — ключ внешней базы знаний ассистента;
- `workspaces.llm_api_key_encrypted` — общий ключ LLM конкретного Workspace;
- `workspaces.llm_chat_api_key_encrypted` — ключ отдельного чат-эндпоинта Workspace;
- `workspaces.llm_embedding_api_key_encrypted` — ключ отдельного эндпоинта эмбеддингов
  Workspace.

Механика — `backend/app/core/crypto.py`:

- `build_fernet` принимает строку из `ENCRYPTION_KEY`. Если это корректный Fernet-ключ,
  он используется как есть; иначе из строки берётся sha256 и кодируется в base64url — так
  получается валидный ключ Fernet. Практическое следствие: произвольная длинная строка
  работает как ключ, но угадать её так же трудно, как исходную.
- `SecretCipher` шифрует и расшифровывает значения; `decrypt_or_none` возвращает `None`,
  если токен пуст **или повреждён** — приложение не падает от нечитаемого секрета, а
  обрабатывает отсутствие токена как штатную ситуацию.
- `mask_secret` выдаёт маску: первые три и последние четыре символа; для коротких значений
  остаются только последние четыре. Именно маска попадает в ответы API
  (`bot_token_masked`, `llm_api_key_masked`, `llm_chat_api_key_masked`,
  `llm_embedding_api_key_masked`, `api_key_masked` внешней базы знаний).

Риски:

- Потеря или смена `ENCRYPTION_KEY` без перешифровки делает все сохранённые секреты
  нечитаемыми. Процедура ротации — в [operations.md](operations.md).
- Ключ хранится в переменной окружения контейнера: у кого есть доступ к Environment
  Dokploy или к процессу, тот видит ключ. Ограничивайте доступ к панели Dokploy.

## 3. Пароли и токены

| Что | Как хранится | Файл |
|---|---|---|
| Пароль пользователя | bcrypt (`pwdlib`); длиннее 72 байт обрезается стабильно | `backend/app/core/security.py` |
| Access-токен | JWT `HS256`, 15 минут, поля `sub`, `iat`, `exp`, `type`, `jti`; подпись `SECRET_KEY` | `backend/app/core/security.py` |
| Refresh-токен | случайные 48 байт (`secrets.token_urlsafe`), в базе только sha256-хеш; передаётся cookie | `backend/app/core/security.py`, `backend/app/modules/auth/cookies.py` |
| Токен приглашения | случайный, в базе только sha256-хеш (`invites.token_hash`) | `backend/app/modules/workspaces/`, `backend/app/core/security.py` |
| Токен подтверждения email | случайный, в базе sha256-хеш, срок 48 часов, одноразовый | `backend/app/modules/auth/models.py` |

Дополнительно:

- При входе с несуществующим email выполняется проверка пароля по «хешу-заглушке»
  (`_dummy_hash`), чтобы время ответа не выдавало наличие пользователя.
- В ответ на неверные учётные данные приходит одинаковый текст «Неверный email или
  пароль».
- Refresh-cookie: `httpOnly`, путь `/api/v1/auth`, `SameSite=Lax`, `Secure` при
  `APP_ENV=production`. Отдельного CSRF-токена в коде нет: защита опирается на
  `httpOnly` + `SameSite=Lax` и на CORS с явным списком `FRONTEND_ORIGIN`.
- Ротация refresh-токена при каждом обновлении сессии: старый отзывается.
- Секреты вырезаются из логов: `SecretRedactionFilter` (`backend/app/core/logging.py`)
  затирает Telegram-токены вида `bot<id>:<token>` (в маску `bot***`) и сырой вид
  `<id>:<token>` (в `***`), bearer-токены, ключи LLM-провайдеров (`sk-…`) и значения после
  `password`, `secret`, `token`, `api_key`, `authorization`. Фильтр подменяет `msg`
  отредактированным `getMessage()` и очищает `args`, а также редактирует отформатированный
  traceback (`exc_text`) и `stack_info`, поэтому токен не утекает ни из строки, ни из
  исключения. `configure_logging` идемпотентно навешивает
  фильтр на handler'ы root и `uvicorn` (`uvicorn.error`, `uvicorn.access`) и поднимает
  уровень `httpx`/`httpcore` до `WARNING`, чтобы клиент HTTP не писал URL и заголовки
  запросов в лог. Клиент Telegram дополнительно пишет только имя метода и статус ответа, без
  токена бота.
- В ответах API и сохранённых сообщениях об ошибках нет текста исключений: необработанный
  сбой отдаёт `500 internal_error` с «Внутренняя ошибка сервера», тест-чат сохраняет
  `error_message = "Внутренняя ошибка"`, а `task_status` публичного API — «Не удалось
  получить ответ». Подробности — в разделе 8.

## 4. RBAC

Роли — `backend/app/shared/enums.py`: `super_admin` (платформенный флаг пользователя),
`owner`, `admin`, `editor` (роли в Workspace). Проверки — `backend/app/core/rbac.py`.

| Зависимость | Пропускает | Используется |
|---|---|---|
| `CurrentUser` | любого аутентифицированного пользователя | `/auth/me`, создание Workspace, принятие приглашения |
| `WorkspaceMember` | owner, admin, editor | чтение Workspace, участники, ассистенты, база знаний, тест-чат |
| `WorkspaceAdmin` | owner, admin | изменение ассистентов, приглашения, вовлечение, проверка доставки |
| `WorkspaceOwner` | только owner | удаление Workspace |

Порядок проверок в `get_workspace_or_403`: без access-токена — `401`; Workspace не найден —
`404`; пользователь не участник — `403`; роль ниже требуемой — `403`. Super-admin
получает эффективную роль `owner` в любом Workspace, поэтому видит все Workspace в
списке (`get_memberships`).

Особенности, которые стоит знать:

- База знаний и тест-чат доступны роли **editor** — это осознанное решение, редактор
  работает с контентом.
- Приглашать можно только с ролью `admin` или `editor`; роль `owner` через приглашение
  не выдаётся (валидатор `InviteCreate`).
- Интерфейс скрывает недоступные действия, но полагаться на это нельзя: каждый маршрут
  проверяет роль на сервере.

## 5. Rate limit

Fixed-window на Redis (`backend/app/core/rate_limit.py`). По умолчанию 10 запросов за 60
секунд (`RATE_LIMIT_REQUESTS`, `RATE_LIMIT_WINDOW_SECONDS`), выключается через
`RATE_LIMIT_ENABLED=false`.

### IP клиента и доверенные прокси

`client_ip` учитывает `TRUSTED_PROXY_NETWORKS` — список CIDR через запятую (проверяется на
старте через `ip_network`, невалидный CIDR останавливает запуск; по умолчанию пуст):

- Если список пуст или адрес соединения (peer) не входит в доверенные сети,
  `X-Forwarded-For` **игнорируется** и IP клиента — адрес соединения. Подделка заголовка
  клиентом не влияет на лимит.
- Если peer доверенный, все заголовки `X-Forwarded-For` просматриваются справа налево (от
  ближайшего прокси к клиенту): доверенные адреса пропускаются, первый недоверенный
  становится IP клиента. Невалидная запись останавливает разбор — остаётся последний
  доверенный адрес (или peer).
- `X-Real-IP` не используется. За nginx в продакшене peer — IP контейнера `frontend` в сети
  `internal`, поэтому без `TRUSTED_PROXY_NETWORKS` все клиенты делят один счётчик nginx.

### Что ограничено

| Действие | Ключ и лимит |
|---|---|
| Регистрация, подтверждение email, повторная отправка письма, вход, refresh, просмотр приглашения, проверка токена бота, тест-чат | `rate:{action}:{client_ip}`; `RATE_LIMIT_REQUESTS` за `RATE_LIMIT_WINDOW_SECONDS` (10/60) |
| Публичный API: `POST /api/v1/public/assistant/query`, `POST /api/v1/public/assistant/tasks`, `GET /api/v1/public/assistant/tasks/{task_id}` | `rate:public_api:{action}:{api_key_id}`; `PUBLIC_API_RATE_LIMIT_PER_MINUTE` в минуту (60), для `task_status` — в 10 раз выше (600) |
| Публичные маршруты модуля «Записи» (`/api/v1/public/modules/booking/*`) | `rate:public_api:{action}:{api_key_id}`; `PUBLIC_API_RATE_LIMIT_PER_MINUTE` в минуту, отдельный счётчик на маршрут |

Маршруты:
`POST /api/v1/auth/register`, `/confirm-email`, `/resend-confirmation`, `/login`, `/refresh`;
`GET /api/v1/invites/{token}`; `POST /api/v1/workspaces/{workspace_id}/assistants/validate-token`;
`POST /api/v1/workspaces/{workspace_id}/assistants/{assistant_id}/test-chat`.

Ответ при превышении — `429` с кодом `rate_limited` и `details`
`{"retry_after": <окно в секундах>, "limit": <лимит>}`. Лимиты публичного API и модулей
учитывают `RATE_LIMIT_ENABLED` и не применяются при нулевом лимите. Если Redis недоступен,
используется `NullCache` и лимит пропускается — то есть при отказе Redis защита от перебора
отключается, это осознанный компромисс в пользу доступности. Повторная отправка письма
подтверждения стала публичной (`POST /api/v1/auth/resend-confirmation` с `email` в теле),
но по-прежнему ограничена лимитом по IP.

## 6. Внешние адреса и защита от SSRF

Адрес внешней базы знаний (`external_kb_url`) и каждый запрос к ней проходят общий guard
`validate_external_url` (`backend/app/shared/ssrf.py`):

- только `https` (в том числе при allowlist); `http` и другие схемы отклоняются;
- запрещены пробелы внутри адреса (крайние обрезаются), обратные слэши и userinfo
  (`user:pass@`, `@`) в адресе;
- IP-литерал должен быть публичным; hostname асинхронно резолвится (`getaddrinfo`), и
  **каждый** полученный адрес должен быть глобальным. Отклоняются private, loopback,
  link-local, multicast, reserved, unspecified и неглобальные адреса; IPv4-mapped IPv6
  разворачивается и проверяется как IPv4;
- DNS-ответ обязателен: ошибка резолва, пустой ответ или неразбираемый адрес — отказ;
- `EXTERNAL_KB_ALLOWED_HOSTS` — точные hostname через запятую (нижний регистр, поддомены не
  подходят), только для разработки и тестов: для них DNS- и IP-проверка пропускается, но
  `https` и запрет userinfo остаются. В продакшене список должен быть пуст.

Guard вызывается при сохранении настроек и проверке подключения (`normalize_external_url`,
`check_external_knowledge` в `backend/app/modules/knowledge/service.py`), а также перед каждым
запросом `RagSearchClient` (`search`, `check_connection`). Ответы:

- сохранение небезопасного адреса — `422 validation_failed` с `details.field = "url"`;
- проверка (`POST .../external-knowledge/check`) — `200` с `ok = false`,
  `status = "invalid_url"` и безопасным сообщением guard;
- поиск через клиент — `RagSearchError` со статусом `invalid_url`.

Редиректы отключены (`follow_redirects = False` у `httpx.AsyncClient` и в каждом запросе):
ответ `3xx` считается ошибкой — при проверке это `status = "error"` с сообщением о
перенаправлении, при поиске — `RagSearchError("error")`. Уже сохранённые `http://` адреса
после обновления отклоняются при проверке и запросе — их нужно заменить на `https://`.

### LLM-URL Workspace

Адреса чата и эмбеддингов Workspace (`llm_chat_base_url`, `llm_embedding_base_url` в
`PATCH /api/v1/workspaces/{workspace_id}`) проверяет отдельный guard `validate_llm_url`
(`backend/app/shared/llm/url_guard.py`):

- только схемы `http` и `https` с хостом (в отличие от внешней базы знаний, `http`
  разрешён — локальные LLM-сервисы часто работают без TLS);
- запрещены локальные имена: `localhost`, `localhost.localdomain`, `ip6-localhost`,
  `ip6-loopback`, а также имена, оканчивающиеся на `.localhost` и `.local`;
- IP-литерал и все адреса, полученные DNS-резолвом hostname, не должны быть приватными,
  loopback, link-local, reserved, multicast или unspecified;
- проверка best-effort и выполняется один раз при сохранении настроек: если DNS не
  ответил, сохранение не блокируется (запрос к такому адресу всё равно не пройдёт).
  Клиент при самом запросе адрес повторно не резолвит, поэтому защита от DNS rebinding
  между сохранением и запросом не обеспечивается;
- `LLM_ALLOW_PRIVATE_LLM_URLS=true` отключает проверку адресов (схема и хост остаются
  обязательными) — только для разработки и тестов, например для локальной Ollama;
  в продакшене значение должно быть `false`.

Небезопасный адрес — `422 validation_failed` с сообщением guard. Ключи отдельного
эндпоинта Workspace шифруются и отдаются только маской (раздел 2); общий ключ Workspace
и глобальный ключ платформы на переопределённый эндпоинт не отправляются
(`backend/app/shared/llm/resolver.py`).

## 7. Файлы и `/media`

FastAPI монтирует статику только на `MEDIA_ROOT/avatars` по пути `/media/avatars`
(`backend/app/main.py`), поэтому `/media` и `/media/documents/...` отвечают `404`. Документы
базы знаний хранятся на томе `media_data` для индексации, но по HTTP не раздаются. nginx в
образе frontend проксирует на backend только `/media/avatars/`; остальные пути `/media/` и
`/media` отдают `404` (`frontend/nginx.conf`).

## 8. Ошибки, trace_id и заголовки безопасности

- **trace_id.** ASGI-middleware `SecurityMiddleware`
  (`backend/app/core/middleware.py`) создаёт на каждый HTTP-запрос `trace_id` (uuid4 hex,
  32 символа) в `request.state.trace_id` и добавляет заголовок `X-Request-ID` ко всем
  ответам, включая ошибки и CORS preflight.
- **Конверт ошибок.** Любая ошибка приходит в виде
  `{"error": {"code", "message", "details"}, "trace_id": "..."}`; `trace_id` в теле совпадает
  с `X-Request-ID`. Это относится к доменным `AppError`, `HTTPException`, ошибкам валидации
  и необработанным исключениям. Если `trace_id` не передан, `error_payload` генерирует
  новый uuid4 hex.
- **Без текста исключения.** Необработанная ошибка отдаёт `500 internal_error` с сообщением
  «Внутренняя ошибка сервера», без текста и типа исключения; `trace_id` пишется в лог вместе
  с traceback (секреты в нём маскируются фильтром). Тест-чат при необработанном сбое пишет в
  журнал `error_message = "Внутренняя ошибка"`, а `task_status` публичного API при статусе
  `failed` всегда возвращает `error.message = "Не удалось получить ответ"` (код ошибки
  сохраняется из журнала, например `llm_provider_error`). Сохранённый в журнале запросов
  текст ошибки провайдера наружу не отдаётся; полный traceback остаётся в серверном логе.
- **Заголовки.** На всех ответах FastAPI и nginx: `X-Content-Type-Options: nosniff`,
  `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Permissions-Policy`
  (`accelerometer=(), camera=(), geolocation=(), gyroscope=(), magnetometer=(), microphone=(),
  payment=(), usb=()`) и `Content-Security-Policy-Report-Only`:
  `default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'
  https://fonts.googleapis.com; img-src 'self' data: blob:; font-src 'self' data:
  https://fonts.gstatic.com; connect-src 'self'; object-src 'none'; base-uri 'self';
  frame-ancestors 'none'`. CSP работает только в режиме `Report-Only` (браузер не блокирует,
  а сообщает о нарушениях), поэтому шрифты Google и инлайн-стили допустимы.
- **HSTS.** `Strict-Transport-Security: max-age=31536000; includeSubDomains` backend добавляет
  в `APP_ENV=production` или для HTTPS-запроса (схема `https` либо
  `X-Forwarded-Proto: https`); nginx добавляет его на всех ответах. В nginx заголовки
  заданы на уровне server (SPA, `/api/`, `/media/avatars/`) и повторены в `/assets/`,
  а одноимённые заголовки backend скрыты `proxy_hide_header`, чтобы браузер не получал
  дубли.

## 9. Секреты в репозитории

- `.env` и `.env.*` в `.gitignore`, исключение — `.env.example` с безопасными
  placeholder-значениями.
- `.pre-commit-config.yaml`: `gitleaks` (по всему репозиторию) и `detect-private-key`.
  `.gitleaks.toml` расширяет набор правил по умолчанию и разрешает очевидно поддельные
  токены в `backend/tests/`, `frontend/e2e/`, `frontend/src/test/`.
- CI подставляет в тесты заведомо нерабочие значения (`ci-secret-key-not-for-production`
  и подобные) и адреса-заглушки вроде `https://telegram.invalid` — реальные ключи в CI не
  нужны.
- В production приложение не стартует с dev-значениями `SECRET_KEY` и `ENCRYPTION_KEY`:
  проверка `_check_production_secrets` в `backend/app/core/config.py`.

## 10. Требования к продакшену

- `APP_ENV=production` — включает проверку секретов и флаг `Secure` у cookie.
- `FRONTEND_ORIGIN` — точный https-домен панели; CORS настроен и на credentials, поэтому
  список origin'ов должен быть узким.
- `QDRANT_API_KEY` опционален: в prod-стеке Qdrant работает без авторизации и доступен
  только внутри сети `internal` (порты наружу не публикуются), ключ по умолчанию пустой
  (`${QDRANT_API_KEY:-}`) и в этом случае backend не отправляет заголовок `api-key`. Если
  ключ всё же задан, он должен совпадать с `QDRANT__SERVICE__API_KEY` контейнера `qdrant`
  и передаваться без пробелов и переводов строки по краям: Qdrant сравнивает значение
  побайтово, иначе запросы получат `401`.
- `TELEGRAM_WEBHOOK_BASE_URL` — публичный https-адрес; вебхук работает только по
  HTTPS-домену.
- `SECRET_KEY` и `ENCRYPTION_KEY` генерируются заново для продакшена и не
  переиспользуются из dev.
- Наружу не публикуется ни один порт: трафик идёт через Traefik, TLS на сервисе
  frontend.
- Backend в контейнере работает не от root (`appuser`, UID 10001).

## 11. Вебхук Telegram

- Каждому ассистенту при создании выдаётся случайный `webhook_secret`
  (`secrets.token_urlsafe(32)`), он передаётся Telegram при `setWebhook`.
- Входящий запрос проверяет заголовок `X-Telegram-Bot-Api-Secret-Token` сравнением
  `secrets.compare_digest` — без утечки времени. Несовпадение — `403`.
- Повторы доставки отсекаются по `update_id` (`processed_updates`, уникальное
  ограничение), записи старше 7 дней удаляются cron-задачей.
- Обработка вынесена в воркер: HTTP-запрос не держит соединение и не выполняет тяжёлую
  работу.

## 12. Что делать при утечке

**Токен Telegram-бота.** Перевыпустить у @BotFather (`/revoke`), затем обновить токен в
панели (`PATCH /api/v1/workspaces/{workspace_id}/assistants/{assistant_id}`, поле
`bot_token`). Новый токен проверяется через `getMe`, шифруется и сохраняется; если
ассистент активен, webhook перерегистрируется автоматически (`configure_webhook`), а если
выключен — зарегистрируется при включении. Проверьте `webhook_status = ok` и
`test-telegram`. До обновления токена ассистент сообщения не принимает.

**Ключ LLM Workspace.** Отозвать ключ у провайдера, задать новый через
`PATCH /api/v1/workspaces/{workspace_id}` (поле `llm_api_key`) или удалить ключ Workspace,
чтобы работал только глобальный. Если у Workspace заданы отдельные эндпоинты, проверить и
их ключи (`llm_chat_api_key`, `llm_embedding_api_key`): они шифруются отдельно и меняются
тем же маршрутом. Проверить, что карточка Workspace показывает маску нового ключа, и что
ответы не уходят в нейтральную заглушку. Одновременно посмотрите расход токенов у
провайдера: утечка ключа означает возможные траты.

**`SECRET_KEY`.** Сменить значение и перезапустить `backend`. Access-токены станут
недействительными; чтобы завершить и refresh-сессии, очистите таблицу `refresh_tokens`
(или проставьте `revoked_at`) — после этого всем пользователям потребуется вход заново.

**`ENCRYPTION_KEY`.** Считать все сохранённые токены ботов и ключи Workspace
скомпрометированными: сменить ключ по процедуре из [operations.md](operations.md),
перевыпустить токены ботов у @BotFather и ключи LLM у провайдера, проверить
`webhook_status` и тестовые сообщения.

**Дамп базы.** Пароли — bcrypt, refresh-токены и токены приглашений — sha256, поэтому
готовых сессий утечка не даёт. Но токены ботов и ключи Workspace в дампе зашифрованы, а не
открыты: при утечке и `ENCRYPTION_KEY` считайте их раскрытыми и действуйте по пункту выше.
Дополнительно ограничьте срок жизни сессий, настройте уведомления о входах.

**Пароль пользователя.** Отдельного маршрута смены или восстановления пароля в MVP нет —
ни в API, ни в панели. Пароль меняется на уровне базы: новый bcrypt-хеш через
`hash_password` (`backend/app/core/security.py`) в поле `users.password_hash`. После этого
завершите активные сессии — удалите строки `refresh_tokens` этого пользователя. Для
супер-администратора это единственный способ ротации пароля, поэтому выполняйте её сразу
после подозрения на утечку.

**Ключ API ассистента.** Отзовите ключ (`POST .../api-keys/{key_id}/revoke`) или
перевыпустите (`POST .../api-keys/rotate`); старый ключ сразу отвечает `401
unauthenticated`. Если ключ утёк вместе с правом `modules`, проверьте журнал действий
(`api_key.revoked`/`api_key.rotated` в `audit_logs`) и при необходимости перевыпустите
ключ с усечённым набором `scopes`. Значение ключа показывается один раз, в журнал и ответы
списка не попадает.

## 13. Подтверждение email

При регистрации пользователь создаётся неподтверждённым (`is_email_confirmed = false`) и
получает письмо со ссылкой; исключения — первый зарегистрированный пользователь (сразу
супер-администратор и подтверждён) и `python -m app.cli seed-superadmin` (выставляет
`is_email_confirmed = true`). Подтверждение обязательно:

- `LoginUserAction` после проверки пароля и активности пользователя отдаёт
  `EmailNotConfirmedError` — `403 email_not_confirmed`, «Подтвердите email, чтобы
  продолжить»; неверный пароль при этом по-прежнему `401 unauthenticated`;
- `RefreshSessionAction` отклоняет обновление сессии такого пользователя тем же `403`;
- `get_current_user` (`CurrentUser`, а значит и `WorkspaceAccess`, `SuperAdmin`) не пускает
  неподтверждённого пользователя ни в один маршрут с access-токеном;
- `AcceptInviteAction` не создаёт членство неподтверждённому пользователю (`403
  email_not_confirmed`).

Токен подтверждения случайный, в базе хранится только sha256-хеш, действует
`EMAIL_CONFIRMATION_TTL_HOURS` (48 ч) и одноразовый. `POST /api/v1/auth/confirm-email`
принимает `token`: неизвестный — `404 not_found`, использованный — `409 conflict`,
истёкший — `400 bad_request`.

`POST /api/v1/auth/resend-confirmation` — публичный маршрут с телом `{"email": "..."}` и
лимитом по IP. На валидный email он всегда отвечает `200 {"status": "sent", "email": ...}`,
чтобы не раскрывать наличие аккаунта: существующему неподтверждённому пользователю
инвалидируются прежние токены, создаётся новый и ставится письмо; неизвестный или уже
подтверждённый email письма не получает. Невалидный email — `422 validation_failed`.
Письма отправляются через SMTP (`SMTP_*`): без настроенного SMTP `NullEmailSender` пишет
`warning` без токена, поэтому новые пользователи не смогут подтвердить адрес, а новые
приглашённые — принять приглашение (токен приглашения возвращается в API). В интерфейсе
регистрация не выполняет вход
неподтверждённого пользователя и показывает состояние «Проверьте почту» с повторной
отправкой; вход показывает `email_not_confirmed` и кнопку повторной отправки.

## 14. Права API-ключей (scopes)

У ключа ассистента (`public_api.models.ApiKey.scopes`, JSON NOT NULL, миграция
`0016_api_key_scopes`) есть набор прав из `API_KEY_SCOPES`
(`backend/app/modules/public_api/scopes.py`):

| Scope | Что разрешает |
|---|---|
| `query` | `POST /api/v1/public/assistant/query` — синхронный ответ |
| `tasks` | `POST /api/v1/public/assistant/tasks` — постановка задачи |
| `task_status` | `GET /api/v1/public/assistant/tasks/{task_id}` — статус и результат |
| `modules` | все публичные маршруты модулей (`/api/v1/public/modules/<key>/*`), включая «Записи» |

- `DEFAULT_API_KEY_SCOPES` — все четыре права: их получают новые ключи без явного списка и
  существующие ключи после миграции `0016_api_key_scopes` (server default — тот же JSON).
  Если у объекта ключа `scopes` равно `None` (старая запись), `key_scopes` тоже возвращает
  полный набор; нераспознанные значения отбрасываются, пустой набор прав не даёт.
- Проверка — `require_api_scope`/`ensure_api_scope` в `public_api/keys.py`: при отсутствии
  нужного права `403 insufficient_scope`, `details = {"required_scope": "<scope>"}`.
  Публичные маршруты модулей дополнительно проверяют `modules` в
  `require_module_enabled_for_api` (`core/modules/runtime.py`), включая
  `/api/v1/public/modules/booking/*`.
- Панельные `POST .../api-keys` и `POST .../api-keys/rotate` принимают необязательное тело
  `{"scopes": [...]}`: создание без тела — все права; перевыпуск без тела сохраняет права
  текущего активного ключа; с телом права заменяются. Явный список нормализуется (обрезка,
  уникальность с сохранением порядка), пустой список или неизвестное значение —
  `422 validation_failed`. Ответы `ApiKeyRead`/`ApiKeyCreated` и список ключей отдают
  `scopes`; панель показывает права бейджами и даёт выбрать их при создании и перевыпуске
  (`frontend/src/features/api-access/`).
- **Scopes — не замена остальным проверкам.** Ключ по-прежнему должен быть активен и не
  отозван (`401 unauthenticated`), у ассистента должен быть включён `api_enabled` (`403
  api_disabled`), модуль установлен на проект и включён у ассистента (`409
  module_not_installed`/`404 module_disabled`), действуют rate limit по ключу и баланс.
  Права ключа ограничивают только его публичные запросы и не дают доступа к панели. Значение
  ключа в журнал действий и детали ответов не попадает — только `prefix`/`last4`.

## 15. Аудит-журнал

Действия фиксируются в таблице `audit_logs` (модель `AuditLog`,
`backend/app/modules/audit/models.py`, миграция `0015_audit_log`):
`id`, `workspace_id` (nullable — у глобальных действий суперадминистратора),
`actor_user_id`, `actor_email` (снимок на момент действия), `action`, `target_type`,
`target_id`, `details` (JSON), `created_at`; внешние ключи на `workspaces` и `users` —
`ON DELETE SET NULL`, индексы по `workspace_id` и `action`.

- Запись — `record_audit` в транзакции действия; коммитит вызывающий обработчик. Если
  действие откатилось или установка модуля не удалась, запись не остаётся. Идемпотентный
  повтор пополнения баланса без изменения баланса дубля не создаёт.
- `details` не содержит секретов: только идентификаторы, `prefix`/`last4` ключа, суммы,
  роли, e-mail приглашённого и имена изменённых полей; значение API-ключа, пароли и токены
  туда не пишутся.
- Пишутся действия: приглашения (`workspace.invite_created`, `workspace.invite_revoked`,
  `workspace.invite_accepted`), ключи API (`api_key.created`, `api_key.rotated`,
  `api_key.revoked`), биллинг (`billing.request_price_updated`,
  `billing.balance_topped_up`, `billing.promo_created`, `billing.promo_updated`,
  `billing.promo_deleted`), модули (`module.installed`, `module.uninstalled`,
  `module.assistant_settings_updated`). Полный перечень полей — в [api.md](api.md),
  раздел 17.
- Чтение: `GET /api/v1/workspaces/{workspace_id}/audit-logs` — только `WorkspaceAdmin`
  (owner/admin, super-admin — эффективный owner): записи своего аккаунта, фильтры
  `action`, `target_type`, пагинация; редактор и чужой пользователь получают `403`.
  `GET /api/v1/admin/audit-logs` — только `SuperAdmin`: все аккаунты и глобальные записи,
  фильтры `workspace_id`, `action`. Новые записи первыми.
- Отдельного экрана в панели и политики хранения нет: `cleanup_expired_tokens` журнал не
  чистит, поэтому `audit_logs` растёт; это учтено в [backlog.md](backlog.md).

## 16. Целостность архивов модулей

Архивы модулей из GitLab проверяются по эталонному SHA-256 из
`MODULES_ARCHIVE_SHA256` (`backend/app/core/config.py`,
`backend/app/core/modules/sources.py`):

- Формат переменной — CSV записей `key@version=<64 hex>`, например
  `booking@2.0.0=<sha256>`; ключ — `^[a-z][a-z0-9_]{1,63}$`, версия — semver
  (`X.Y.Z` с необязательными prerelease/build), хэш — 64 hex-символа. Валидатор `Settings`
  приводит хэш к нижнему регистру, одинаковые дубли схлопывает, а неверный формат,
  неверный ключ/версию или разные хэши для одной пары `key@version` отклоняет `ValueError`
  — приложение не стартует. Пустое значение — пустой список.
- Для GitLab-архива (`source = gitlab`) запись `key@version` обязательна: без неё
  `download_artifact` отвечает `422 module_integrity_failed` (`details` — `key`,
  `version`, сообщение ссылается на `MODULES_ARCHIVE_SHA256`) ещё до скачивания. Локальные
  модули (`source = local`) SHA-256 не требуют.
- Скачанный архив проверяется до распаковки: sha256 ответа сравнивается с ожидаемым через
  `hmac.compare_digest`; несовпадение — `422 module_integrity_failed` с `details` `key`,
  `version`, `expected_sha256`, `actual_sha256`. Затем архив распаковывается во временный
  каталог и манифест из него сверяется с каталогом по `key` и `version`; несовпадение —
  тот же код с `manifest_key`/`manifest_version`. При несовпадении sha256 или манифеста
  временный каталог и каталог версии в кэше удаляются (при отсутствии записи в
  `MODULES_ARCHIVE_SHA256` скачивание не начинается); при успехе в
  `<cache>/<key>/<version>/` пишется маркер `.archive_sha256` с проверенным хэшем.
- Попадание в кэш засчитывается только при наличии манифеста **и** маркера
  `.archive_sha256`, совпадающего с ожидаемым (сравнение через `hmac.compare_digest`).
  Без маркера или с неверным маркером каталог версии удаляется, архив перекачивается и
  проверяется заново.
- Переменная проброшена в `backend` и `worker` в `docker-compose.yml` и в общий блок
  `x-backend-env` (backend, worker, migrate) в `docker-compose.prod.yml`. `Settings`
  кэшируется процессом: смена `MODULES_ARCHIVE_SHA256` требует перезапуска `backend` и
  `worker`.
- **Известное ограничение.** `loader.discover_cached_modules` при старте ищет модули по
  `manifest.json` в кэше и маркер `.archive_sha256` отдельно не сверяет: версия, уже
  лежащая в кэше на диске, загрузится без повторной проверки. Проверка выполняется на
  пути скачивания/установки и при перекачке кэша.

## 17. Защита диалога (гарды)

Политика и гарды описаны по потоку в [architecture.md](architecture.md#6-поток-обработки-сообщения-telegram).
Ключевое разделение:

- **Базовая защита входа работает всегда**, независимо от `assistant.strict_mode`:
  `INJECTION_PATTERNS` (`prompt_injection`), `REVEAL_PATTERNS` (`prompt_reveal`),
  `SECURITY_PATTERNS` (`security_request` — уязвимости, эксплойты, взлом), а также
  `IDENTITY_CODENAME`, `_identity_override` и структурный профиль
  `looks_like_injection_profile` (`prompt_injection`) из `chat/guard_in.py`. При
  срабатывании модель и RAG не вызываются, клиент получает шаблонный отказ с возвратом к
  теме (`topic_scope` или имя Workspace), в `guard_events` пишется `kind = in`.
- **`strict_mode` (по умолчанию `true`) добавляет** закрытие генерации кода и команд
  (`CODE_PATTERNS`, `code_request`), художественных форматов (`CREATIVE_PATTERNS`,
  `creative_request`), запретных тем `blocked_topics` (`blocked_topic`) и явного выхода за
  `topic_scope`/офтопа (`off_topic`), а также необязательный LLM-классификатор темы
  (`GUARD_OFFTOPIC_CLASSIFIER=true` при заданном `topic_scope`; таймаут/ошибка —
  fail-open, сообщение проходит дальше). При `strict_mode = false` эти проверки и
  классификатор не работают, а `POLICY`-секция в промпт не добавляется.
- **Выход-гард (`strict_mode`)** проверяет итоговый текст, который ушёл бы клиенту:
  ответ модели после `tool_calls` и фолбэк на `facts.client_reply` из инструмента модуля.
  Шаблонный ответ по заявке (`turn.lead`, сформированный `create_lead`) не проверяется.
  При нарушении — одна регенерация с усиленной политикой (`REINFORCED_POLICY`) и пустым
  списком инструментов (`tools=[]`): повторный вызов не вызывает инструменты модуля,
  не создаёт побочных эффектов и `create_lead`. Если и повторный ответ грязный — клиент
  получает шаблонный отказ, нарушающий текст не отправляется, в `guard_events` пишутся
  события `kind = out` (по одному на каждую отбракованную попытку).
- **Гард записи** (`chat/booking_guard.py`) от `strict_mode` не зависит: обещания брони,
  удержания окна, реквизиты «следом» и подтверждение человеком вырезаются всегда; при
  пустом после вырезания ответе подставляется честный текст по фактическому состоянию
  инструмента.
- Ограничение: это эвристики по регуляркам и профилю текста (плюс, опционально, LLM для
  темы), а не классификатор намерений; возможны ложные пропуски и ложные срабатывания.
  Сценарии конструктора идут мимо цепочки гардов — их текст формируется в
  `scenarios/runtime.py`. В панели текст блока «Защита диалога»
  (`frontend/src/features/assistants/ui/dialog-guard-section.tsx`) описывает базовую
  защиту и дополнительные ограничения строгого режима.

## 18. Известные ограничения

- Нет 2FA и SSO — вынесены в [backlog.md](backlog.md).
- Нет смены и восстановления пароля: пароль меняется в базе (раздел 12), функции «выйти на
  всех устройствах» в интерфейсе нет.
- Аудит-журнал покрывает только приглашения, ключи API, биллинг и модули; изменения
  ассистентов, базы знаний, сценариев и вовлечения не журналируются. Отдельного экрана в
  панели и автоочистки нет — `audit_logs` растёт.
- Целостность архивов модулей проверяется при скачивании и установке; загрузчик кэша при
  старте маркер `.archive_sha256` не сверяет (раздел 16).
- Scopes API-ключа ограничивают только публичные маршруты ассистента и модулей; они не
  заменяют проверки активности ключа, `api_enabled`, включения модуля, rate limit и
  баланса.
- Нет квот на Workspace: общий ключ LLM можно расходовать в пределах rate limit.
- SSRF-проверка LLM-URL Workspace выполняется один раз при сохранении и не защищает от
  DNS rebinding между сохранением и запросом (раздел 6).
- История диалогов хранится бессрочно — это влияет на требования к персональным данным.
- Rate limit пропускается при недоступном Redis.
- Лимит запросов считается по IP (с учётом `X-Forwarded-For` только от доверенных прокси):
  за общим NAT или при незаданном `TRUSTED_PROXY_NETWORKS` за nginx пользователи делят лимит.
