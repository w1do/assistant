"""Триггерные слова сценария: нормализация, три уровня матчинга, API и миграция."""

import importlib.util
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient

from app.core.config import get_settings
from app.modules.scenarios.schemas import (
    MAX_TRIGGER_LENGTH,
    MAX_TRIGGERS_PER_SCENARIO,
    MIN_TRIGGER_LENGTH,
    normalize_triggers,
    validate_triggers,
)
from app.modules.scenarios.triggers import (
    EXACT_WEIGHT,
    SUBSTRING_WEIGHT,
    WORDS_WEIGHT,
    match_triggers,
    normalize_text,
)
from tests.conftest import (
    add_member,
    auth_headers,
    create_workspace,
    register_and_login,
)


@dataclass(frozen=True)
class FakeScenario:
    scenario_id: UUID
    triggers: tuple[str, ...]


def scenario(triggers: tuple[str, ...], scenario_id: UUID | None = None) -> FakeScenario:
    return FakeScenario(scenario_id=scenario_id or uuid4(), triggers=triggers)


# --- нормализация текста и списка триггеров ---


def test_normalize_text_lowercases_replaces_yo_and_drops_punctuation() -> None:
    assert normalize_text("  Ёжик, ПРИВЕТ!!!  Как   дела? ") == "ежик привет как дела"


def test_normalize_triggers_trims_lowercases_collapses_and_dedupes() -> None:
    raw = ["  Доставка  ", "ПРИВЕТ", "", "   ", "привет", "Оплата  заказа"]
    assert normalize_triggers(raw) == ["доставка", "привет", "оплата заказа"]


def test_validate_triggers_enforces_limits() -> None:
    assert len(validate_triggers([f"фраза {index}" for index in range(MAX_TRIGGERS_PER_SCENARIO)]))
    with pytest.raises(ValueError):
        validate_triggers([f"фраза {index}" for index in range(MAX_TRIGGERS_PER_SCENARIO + 1)])
    with pytest.raises(ValueError):
        validate_triggers(["а" * (MIN_TRIGGER_LENGTH - 1)])
    with pytest.raises(ValueError):
        validate_triggers(["а" * (MAX_TRIGGER_LENGTH + 1)])


# --- уровни матчинга ---


def test_exact_phrase_has_full_weight() -> None:
    candidate = scenario(("привет",))
    [match] = match_triggers("Привет!", [candidate])
    assert match.scenario_id == candidate.scenario_id
    assert match.weight == EXACT_WEIGHT
    assert match.phrase == "привет"


def test_whole_words_match_with_lower_weight() -> None:
    candidate = scenario(("узнать цену",))
    [match] = match_triggers("Подскажите, хочу узнать цену на курс", [candidate])
    assert match.weight == WORDS_WEIGHT
    assert match.phrase == "узнать цену"


def test_substring_match_has_lowest_weight() -> None:
    candidate = scenario(("доставк",))
    [match] = match_triggers("Как работает доставка?", [candidate])
    assert match.weight == SUBSTRING_WEIGHT
    assert match.phrase == "доставк"


def test_substring_does_not_match_inside_word() -> None:
    assert match_triggers("сценарий запуска", [scenario(("цена",))]) == []
    assert match_triggers("стартовать заново", [scenario(("start",))]) == []
    assert match_triggers("restart the bot", [scenario(("start",))]) == []


def test_substring_matches_word_forms_from_word_start() -> None:
    [order] = match_triggers("хочу заказать", [scenario(("заказ",))])
    assert order.weight == SUBSTRING_WEIGHT
    assert order.phrase == "заказ"

    [discount] = match_triggers("Есть скидка?", [scenario(("скидк",))])
    assert discount.weight == SUBSTRING_WEIGHT
    assert discount.phrase == "скидк"


def test_substring_finds_later_occurrence_at_word_start() -> None:
    [match] = match_triggers("сценарий ценам", [scenario(("цена",))])
    assert match.weight == SUBSTRING_WEIGHT


def test_yo_is_normalized_on_both_sides() -> None:
    candidate = scenario(("елка",))
    [match] = match_triggers("ЁЛКА", [candidate])
    assert match.weight == EXACT_WEIGHT


def test_short_phrase_does_not_match_by_substring() -> None:
    assert match_triggers("удаленный заказ", [scenario(("да",))]) == []
    assert match_triggers("попробуйте ещё раз", [scenario(("поп",))]) == []


def test_best_phrase_of_scenario_is_returned() -> None:
    candidate = scenario(("привет", "привет мир"))
    [match] = match_triggers("привет мир", [candidate])
    assert match.weight == EXACT_WEIGHT
    assert match.phrase == "привет мир"


def test_each_scenario_gets_its_own_best_match() -> None:
    exact = scenario(("скидка",))
    partial = scenario(("скидк",))
    matches = match_triggers("скидка", [partial, exact])
    assert [(match.scenario_id, match.weight) for match in matches] == [
        (partial.scenario_id, SUBSTRING_WEIGHT),
        (exact.scenario_id, EXACT_WEIGHT),
    ]


def test_empty_text_and_empty_triggers_give_no_matches() -> None:
    assert match_triggers("   ", [scenario(("привет",))]) == []
    assert match_triggers("привет", [scenario(())]) == []


# --- API сохранения и нормализации ---


async def create_scenario(
    client: AsyncClient, token: str, workspace_id: str, payload: dict
) -> dict:
    response = await client.post(
        f"/api/v1/workspaces/{workspace_id}/scenarios",
        json=payload,
        headers=auth_headers(token),
    )
    assert response.status_code == 201, response.text
    return response.json()


async def patch_scenario(
    client: AsyncClient, token: str, workspace_id: str, scenario_id: str, payload: dict
):
    return await client.patch(
        f"/api/v1/workspaces/{workspace_id}/scenarios/{scenario_id}",
        json=payload,
        headers=auth_headers(token),
    )


async def test_create_normalizes_triggers(client: AsyncClient, superadmin: dict) -> None:
    workspace = await create_workspace(client, superadmin["token"], "Триггеры")
    created = await create_scenario(
        client,
        superadmin["token"],
        workspace["id"],
        {"name": "Доставка", "triggers": ["  Доставка  ", "ПРИВЕТ", "привет", ""]},
    )
    assert created["triggers"] == ["доставка", "привет"]

    listed = await client.get(
        f"/api/v1/workspaces/{workspace['id']}/scenarios",
        headers=auth_headers(superadmin["token"]),
    )
    assert listed.json()[0]["triggers"] == ["доставка", "привет"]


async def test_patch_replaces_and_clears_triggers(client: AsyncClient, superadmin: dict) -> None:
    workspace = await create_workspace(client, superadmin["token"], "Триггеры PATCH")
    created = await create_scenario(
        client,
        superadmin["token"],
        workspace["id"],
        {"name": "Доставка", "triggers": ["доставка"]},
    )

    renamed = await patch_scenario(
        client, superadmin["token"], workspace["id"], created["id"], {"name": "Новое имя"}
    )
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["triggers"] == ["доставка"]

    replaced = await patch_scenario(
        client,
        superadmin["token"],
        workspace["id"],
        created["id"],
        {"triggers": ["Оплата  заказа", "возврат"]},
    )
    assert replaced.status_code == 200, replaced.text
    assert replaced.json()["triggers"] == ["оплата заказа", "возврат"]

    cleared = await patch_scenario(
        client, superadmin["token"], workspace["id"], created["id"], {"triggers": []}
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["triggers"] == []


@pytest.mark.parametrize(
    "triggers",
    [
        [f"фраза {index}" for index in range(MAX_TRIGGERS_PER_SCENARIO + 1)],
        ["а"],
        ["а" * (MAX_TRIGGER_LENGTH + 1)],
    ],
)
async def test_triggers_limits_are_validated(
    client: AsyncClient, superadmin: dict, triggers: list[str]
) -> None:
    workspace = await create_workspace(client, superadmin["token"], "Лимиты триггеров")
    response = await client.post(
        f"/api/v1/workspaces/{workspace['id']}/scenarios",
        json={"name": "Доставка", "triggers": triggers},
        headers=auth_headers(superadmin["token"]),
    )
    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "validation_failed"


async def test_editor_cannot_change_triggers(client: AsyncClient, superadmin: dict) -> None:
    editor = await register_and_login(client, email="triggers-editor@example.com")
    workspace = await create_workspace(client, superadmin["token"], "Триггеры и права")
    await add_member(
        client,
        owner_token=superadmin["token"],
        workspace_id=workspace["id"],
        user=editor,
        role="editor",
    )
    created = await create_scenario(
        client,
        superadmin["token"],
        workspace["id"],
        {"name": "Доставка", "triggers": ["доставка"]},
    )

    denied = await patch_scenario(
        client, editor["token"], workspace["id"], created["id"], {"triggers": ["нельзя"]}
    )
    assert denied.status_code == 403

    detail = await client.get(
        f"/api/v1/workspaces/{workspace['id']}/scenarios/{created['id']}",
        headers=auth_headers(editor["token"]),
    )
    assert detail.json()["triggers"] == ["доставка"]


async def test_read_only_scenario_keeps_triggers(
    client: AsyncClient, superadmin: dict, monkeypatch
) -> None:
    monkeypatch.setenv("SCENARIO_LIMIT", "2")
    get_settings.cache_clear()
    workspace = await create_workspace(client, superadmin["token"], "Триггеры и лимит")
    first = await create_scenario(
        client, superadmin["token"], workspace["id"], {"name": "Первый", "priority": 10}
    )
    second = await create_scenario(
        client,
        superadmin["token"],
        workspace["id"],
        {"name": "Второй", "triggers": ["второй"]},
    )
    assert second["triggers"] == ["второй"]

    monkeypatch.setenv("SCENARIO_LIMIT", "1")
    get_settings.cache_clear()
    blocked = await patch_scenario(
        client, superadmin["token"], workspace["id"], second["id"], {"triggers": ["нельзя"]}
    )
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "scenario_read_only"

    allowed = await patch_scenario(
        client, superadmin["token"], workspace["id"], first["id"], {"triggers": ["первый"]}
    )
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["triggers"] == ["первый"]


# --- миграция ---


def test_migration_0006_imports_after_0005() -> None:
    path = (
        Path(__file__).resolve().parents[1] / "alembic" / "versions" / "0006_scenario_triggers.py"
    )
    spec = importlib.util.spec_from_file_location("scenario_triggers_migration", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.revision == "0006_scenario_triggers"
    assert module.down_revision == "0005_scenario_limits"
    assert callable(module.upgrade)
    assert callable(module.downgrade)
