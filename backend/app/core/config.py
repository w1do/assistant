"""Настройки приложения из переменных окружения."""

from functools import lru_cache
from typing import Annotated

from pydantic import EmailStr, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_env: str = "local"
    secret_key: SecretStr = SecretStr("dev-insecure-secret-key-change-me")
    encryption_key: SecretStr = SecretStr("dev-insecure-encryption-key-change-me")

    jwt_algorithm: str = "HS256"
    access_token_ttl_minutes: int = 15
    refresh_token_ttl_days: int = 7
    refresh_token_ttl_days_remember: int = 365
    invite_ttl_days: int = 7
    email_confirmation_ttl_hours: int = 48

    database_url: str = "postgresql+asyncpg://assistent:assistent@localhost:5432/assistent"
    redis_url: str = "redis://localhost:6379/0"

    qdrant_url: str = "http://localhost:6333"
    qdrant_api_key: SecretStr | None = None

    frontend_origin: str = "http://localhost:5173"

    opencode_go_base_url: str = ""
    opencode_go_api_key: SecretStr | None = None
    llm_chat_model: str = "deepseek-v4.1-flash"
    # Модель для разбора картинок (чек, скриншот): должна принимать image_url
    llm_vision_model: str = "moonshotai/kimi-k3.1-pro"
    # Запасные vision-модели: перебор по порядку, если основная упала или не разобрала ответ
    llm_vision_fallback_models: Annotated[list[str], NoDecode] = [
        "moonshotai/kimi-k3",
        "openai/gpt-6-luna",
    ]
    llm_embedding_model: str = "text-embedding-3-small"
    llm_tagging_model: str = "deepseek-v4.1-flash"
    embedding_dim: int = 1536
    llm_timeout_seconds: float = 60.0
    # Таймаут запросов к внешней базе знаний rag-search.
    rag_search_timeout_seconds: float = 15.0
    telegram_webhook_base_url: str = ""
    telegram_api_base_url: str = "https://agents-flow-telegram.wotdenike.workers.dev"

    media_root: str = "media"

    # RAG и диалоги
    score_threshold: float = 0.55
    rag_top_k: int = 6
    history_limit: int = 10
    escalation_cooldown_seconds: int = 600
    # Страховка ассистента: проверка темы дешёвым классификатором (дополнительный вызов LLM)
    guard_offtopic_classifier: bool = False
    # Таймаут классификатора темы: при зависании провайдера сообщение пропускается дальше
    guard_offtopic_timeout_seconds: float = 3.0

    # Публичный API: TTL асинхронных задач по task_id
    api_task_ttl_minutes: int = 60

    # Биллинг: цена запроса по умолчанию (копейки) до первого изменения в админке
    billing_request_price_minor: int = 10
    # false — grace-период: баланс не проверяется и не списывается ни в одном канале
    billing_enforced: bool = True
    # Уведомление владельцу о нулевом балансе в Telegram не чаще раза в N часов
    billing_no_funds_notify_hours: int = 24

    # Сценарии ответов: классификатор интентов работает с таймаутом и кэшем
    scenario_intent_timeout_seconds: float = 2.5
    scenario_intent_cache_ttl_seconds: int = 300
    scenario_intent_min_confidence: float = 0.5

    # Сценарии ответов: лимиты проекта (модели тарифа в проекте нет — значения по умолчанию)
    scenario_limit: int = 10
    scenario_nodes_limit: int = 100
    scenario_generation_limit: int = 20
    scenario_generation_retries: int = 2

    # Rate limit (fixed window в Redis)
    rate_limit_enabled: bool = True
    rate_limit_requests: int = 10
    rate_limit_window_seconds: int = 60
    # Лимит запросов одного ключа публичного API в минуту
    public_api_rate_limit_per_minute: int = 60

    # Модули: локальный каталог пакетов, закрытый GitLab и кэш артефактов.
    # Путь локального каталога считается от рабочего каталога backend (backend/modules).
    modules_local_dir: str = "modules"
    modules_gitlab_url: str = ""
    modules_gitlab_token: SecretStr | None = None
    modules_gitlab_group: str = ""
    modules_cache_dir: str = "var/modules"

    # Вовлечение
    tagging_every_messages: int = 5
    tagging_cooldown_seconds: int = 3600
    broadcast_max_per_hour: int = 1
    broadcast_messages_per_second: int = 25
    # Рассылка в queued/sending без движения дольше этого времени считается зависшей
    broadcast_stale_minutes: int = 15
    reactivation_default_text: str = (
        "Мы скучаем! Если у вас остались вопросы — напишите, и я помогу."
    )
    processed_update_retention_days: int = 7

    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    smtp_from_email: str = "no-reply@example.com"
    smtp_use_tls: bool = True

    superadmin_email: EmailStr | None = None
    superadmin_password: SecretStr | None = None

    @property
    def frontend_origins(self) -> list[str]:
        """Список origin'ов для CORS (через запятую в переменной)."""
        return [origin.strip() for origin in self.frontend_origin.split(",") if origin.strip()]

    @property
    def frontend_base_url(self) -> str:
        """Базовый адрес панели для ссылок в письмах."""
        origins = self.frontend_origins
        return origins[0].rstrip("/") if origins else ""

    @property
    def is_production(self) -> bool:
        return self.app_env.strip().lower() in {"production", "prod"}

    @property
    def access_token_ttl_seconds(self) -> int:
        return self.access_token_ttl_minutes * 60

    @field_validator("llm_vision_fallback_models", mode="before")
    @classmethod
    def _split_models(cls, value: object) -> object:
        """Список моделей в переменной — через запятую; пустые значения отбрасываются."""
        if isinstance(value, str):
            return [part.strip() for part in value.split(",") if part.strip()]
        return value

    @model_validator(mode="after")
    def _check_production_secrets(self) -> "Settings":
        if self.is_production:
            insecure = {
                "dev-insecure-secret-key-change-me",
                "dev-insecure-encryption-key-change-me",
            }
            if self.secret_key.get_secret_value() in insecure:
                raise ValueError("SECRET_KEY должен быть задан в production")
            if self.encryption_key.get_secret_value() in insecure:
                raise ValueError("ENCRYPTION_KEY должен быть задан в production")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
