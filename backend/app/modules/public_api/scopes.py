"""Права ключа API: какие действия доступны ключу ассистента."""

from collections.abc import Iterable

SCOPE_QUERY = "query"
SCOPE_TASKS = "tasks"
SCOPE_TASK_STATUS = "task_status"
SCOPE_MODULES = "modules"

API_KEY_SCOPES = (SCOPE_QUERY, SCOPE_TASKS, SCOPE_TASK_STATUS, SCOPE_MODULES)
DEFAULT_API_KEY_SCOPES = API_KEY_SCOPES


def normalize_scopes(scopes: Iterable[str] | None) -> list[str]:
    """Уникальные известные права ключа; без явного списка — полный набор."""
    if scopes is None:
        return list(DEFAULT_API_KEY_SCOPES)
    normalized = list(dict.fromkeys(scope.strip() for scope in scopes))
    if not normalized:
        raise ValueError("Нужно выбрать хотя бы одно право для ключа API")
    unknown = [scope for scope in normalized if scope not in API_KEY_SCOPES]
    if unknown:
        raise ValueError("Неизвестные права ключа API: " + ", ".join(unknown))
    return normalized
