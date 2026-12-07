"""Промпт AI-генерации сценария и каталог заготовок конструктора ответов.

Модель обязана отвечать одним JSON-объектом по схеме v1 (`SCHEMA_VERSION`) без
пояснений и markdown. Заготовки — одновременно few-shot примеры для промпта и
каталог для UI: оператор берёт готовый промпт и получает черновик сценария.
"""

import json
from dataclasses import dataclass
from typing import Any

MAX_NODES_PLACEHOLDER = "__MAX_NODES__"

SYSTEM_PROMPT = (
    "Ты — конструктор сценариев ответов Telegram-бота. По описанию оператора собери "
    "готовый сценарий диалога. Отвечай строго одним JSON-объектом без пояснений, без "
    "markdown и без текста до или после JSON. Тексты нод пиши по-русски, коротко и "
    "дружелюбно, от лица бота."
)

SCHEMA_RULES = """JSON-схема v1:
{
  "nodes": [
    {
      "id": "start",
      "type": "message",
      "text": "Текст ответа бота",
      "buttons": [{"id": "price", "label": "Цена"}],
      "action": {"kind": "none"},
      "position": {"x": 0, "y": 0}
    }
  ],
  "edges": [
    {
      "id": "e-price",
      "source": "start",
      "target": "price-node",
      "mode": "await_input",
      "condition": {"button_id": "price"}
    }
  ],
  "meta": {"schema_version": "1", "start_node_id": "start", "fallback_node_id": null}
}

Правила:
- id ноды, кнопки и связи — только латиница, цифры, «_» и «-», до 64 символов.
- type ноды всегда "message"; текст непустой и не длиннее 1024 символов.
- buttons — до 6 кнопок; у каждой кнопки есть исходящая связь с condition.button_id.
- action.kind: "none", "handoff", "collect_contact" или "collect_lead".
- mode связи: "await_input" (ждём ответ) или "continue" (идём дальше сразу).
- condition связи: {"button_id": "<id кнопки>"}, {"intent": "<смысл>"} или null.
- все ноды достижимы из стартовой по связям; meta.start_node_id — существующая нода.
- schema_version всегда "1", лишних полей нет, всего до __MAX_NODES__ нод."""

RETRY_PROMPT = (
    "Предыдущий ответ не прошёл проверку: {errors}. Верни исправленный сценарий строго "
    "одним JSON-объектом по схеме v1, без пояснений и markdown."
)


@dataclass(frozen=True)
class ScenarioTemplate:
    """Заготовка сценария: промпт для оператора и эталонный граф для few-shot."""

    id: str
    title: str
    description: str
    prompt: str
    graph: dict[str, Any]


TEMPLATES: tuple[ScenarioTemplate, ...] = (
    ScenarioTemplate(
        id="greeting",
        title="Приветствие",
        description="Первое сообщение бота: здоровается и предлагает цену или оператора.",
        prompt=(
            "Собери сценарий приветствия: бот здоровается и предлагает узнать цену "
            "или связаться с оператором."
        ),
        graph={
            "nodes": [
                {
                    "id": "start",
                    "type": "message",
                    "text": "Здравствуйте! Чем можем помочь?",
                    "buttons": [
                        {"id": "price", "label": "Узнать цену"},
                        {"id": "human", "label": "Связаться с человеком"},
                    ],
                    "action": {"kind": "none"},
                    "position": {"x": 0, "y": 0},
                },
                {
                    "id": "price",
                    "type": "message",
                    "text": (
                        "Стоимость зависит от задачи. Оставьте контакт — рассчитаем "
                        "и вернёмся с ценой."
                    ),
                    "buttons": [],
                    "action": {"kind": "collect_lead"},
                    "position": {"x": 280, "y": 0},
                },
                {
                    "id": "human",
                    "type": "message",
                    "text": "Передаю диалог оператору: он ответит в ближайшее время.",
                    "buttons": [],
                    "action": {"kind": "handoff"},
                    "position": {"x": 280, "y": 160},
                },
            ],
            "edges": [
                {
                    "id": "e-price",
                    "source": "start",
                    "target": "price",
                    "mode": "await_input",
                    "condition": {"button_id": "price"},
                },
                {
                    "id": "e-human",
                    "source": "start",
                    "target": "human",
                    "mode": "await_input",
                    "condition": {"button_id": "human"},
                },
            ],
            "meta": {"schema_version": "1", "start_node_id": "start", "fallback_node_id": None},
        },
    ),
    ScenarioTemplate(
        id="discount",
        title="Скидка",
        description="Сообщение об акции: оформление заказа со скидкой или подробности.",
        prompt=(
            "Собери сценарий про скидку 15% на первый заказ: бот рассказывает об акции, "
            "предлагает оформить заказ или узнать подробности."
        ),
        graph={
            "nodes": [
                {
                    "id": "start",
                    "type": "message",
                    "text": "У нас действует скидка 15% на первый заказ.",
                    "buttons": [
                        {"id": "order", "label": "Оформить заказ"},
                        {"id": "details", "label": "Подробности"},
                    ],
                    "action": {"kind": "none"},
                    "position": {"x": 0, "y": 0},
                },
                {
                    "id": "order",
                    "type": "message",
                    "text": (
                        "Отлично! Напишите, что хотите заказать, — оформим заказ "
                        "со скидкой и свяжемся с вами."
                    ),
                    "buttons": [],
                    "action": {"kind": "collect_lead"},
                    "position": {"x": 280, "y": 0},
                },
                {
                    "id": "details",
                    "type": "message",
                    "text": "Скидка 15% действует на первый заказ до конца месяца.",
                    "buttons": [],
                    "action": {"kind": "none"},
                    "position": {"x": 280, "y": 160},
                },
            ],
            "edges": [
                {
                    "id": "e-order",
                    "source": "start",
                    "target": "order",
                    "mode": "await_input",
                    "condition": {"button_id": "order"},
                },
                {
                    "id": "e-details",
                    "source": "start",
                    "target": "details",
                    "mode": "await_input",
                    "condition": {"button_id": "details"},
                },
            ],
            "meta": {"schema_version": "1", "start_node_id": "start", "fallback_node_id": None},
        },
    ),
    ScenarioTemplate(
        id="rudeness",
        title="Грубость и негатив",
        description=(
            "Ответ раздражённому пользователю: решить вопрос здесь или передать руководителю."
        ),
        prompt=(
            "Собери сценарий ответа на грубость и негатив: бот извиняется, предлагает "
            "решить вопрос на месте или передать обращение руководителю."
        ),
        graph={
            "nodes": [
                {
                    "id": "start",
                    "type": "message",
                    "text": (
                        "Понимаю ваше раздражение и сожалею, что так вышло. Подскажите, "
                        "что случилось, — разберёмся."
                    ),
                    "buttons": [
                        {"id": "solve", "label": "Решить здесь"},
                        {"id": "manager", "label": "Руководителю"},
                    ],
                    "action": {"kind": "none"},
                    "position": {"x": 0, "y": 0},
                },
                {
                    "id": "solve",
                    "type": "message",
                    "text": "Напишите коротко, что произошло, — предложу решение.",
                    "buttons": [],
                    "action": {"kind": "none"},
                    "position": {"x": 280, "y": 0},
                },
                {
                    "id": "manager",
                    "type": "message",
                    "text": "Передаю обращение руководителю: он свяжется с вами лично.",
                    "buttons": [],
                    "action": {"kind": "handoff"},
                    "position": {"x": 280, "y": 160},
                },
            ],
            "edges": [
                {
                    "id": "e-solve",
                    "source": "start",
                    "target": "solve",
                    "mode": "await_input",
                    "condition": {"button_id": "solve"},
                },
                {
                    "id": "e-manager",
                    "source": "start",
                    "target": "manager",
                    "mode": "await_input",
                    "condition": {"button_id": "manager"},
                },
            ],
            "meta": {"schema_version": "1", "start_node_id": "start", "fallback_node_id": None},
        },
    ),
    ScenarioTemplate(
        id="auto_service",
        title="Автосервис: запись на услугу",
        description="Запись в автосервис: диагностика, ремонт или оператор.",
        prompt=(
            "Собери сценарий записи в автосервис: бот спрашивает, на какую услугу нужна "
            "запись, и собирает контакт на диагностику или ремонт."
        ),
        graph={
            "nodes": [
                {
                    "id": "start",
                    "type": "message",
                    "text": "Автосервис на связи. На какую услугу хотите записаться?",
                    "buttons": [
                        {"id": "diagnostics", "label": "Диагностика"},
                        {"id": "repair", "label": "Ремонт"},
                        {"id": "operator", "label": "Оператор"},
                    ],
                    "action": {"kind": "none"},
                    "position": {"x": 0, "y": 0},
                },
                {
                    "id": "diagnostics",
                    "type": "message",
                    "text": (
                        "Диагностика — 1500 ₽, занимает около часа. Напишите удобные дату и время."
                    ),
                    "buttons": [],
                    "action": {"kind": "collect_lead"},
                    "position": {"x": 320, "y": 0},
                },
                {
                    "id": "repair",
                    "type": "message",
                    "text": (
                        "Ремонт рассчитываем после диагностики. Оставьте марку авто, "
                        "телефон и удобное время."
                    ),
                    "buttons": [],
                    "action": {"kind": "collect_lead"},
                    "position": {"x": 320, "y": 160},
                },
                {
                    "id": "operator",
                    "type": "message",
                    "text": "Передаю оператору: он подберёт удобное время записи.",
                    "buttons": [],
                    "action": {"kind": "handoff"},
                    "position": {"x": 320, "y": 320},
                },
            ],
            "edges": [
                {
                    "id": "e-diagnostics",
                    "source": "start",
                    "target": "diagnostics",
                    "mode": "await_input",
                    "condition": {"button_id": "diagnostics"},
                },
                {
                    "id": "e-repair",
                    "source": "start",
                    "target": "repair",
                    "mode": "await_input",
                    "condition": {"button_id": "repair"},
                },
                {
                    "id": "e-operator",
                    "source": "start",
                    "target": "operator",
                    "mode": "await_input",
                    "condition": {"button_id": "operator"},
                },
            ],
            "meta": {"schema_version": "1", "start_node_id": "start", "fallback_node_id": None},
        },
    ),
)


def build_system_prompt(max_nodes: int) -> str:
    """Собирает системный промпт: правила схемы и заготовки как few-shot примеры."""
    examples = "\n\n".join(
        f"Пример «{template.title}»:\n{json.dumps(template.graph, ensure_ascii=False)}"
        for template in TEMPLATES
    )
    rules = SCHEMA_RULES.replace(MAX_NODES_PLACEHOLDER, str(max_nodes))
    return f"{SYSTEM_PROMPT}\n\n{rules}\n\nПримеры готовых сценариев:\n{examples}"


def build_generation_messages(prompt: str, *, max_nodes: int) -> list[dict[str, str]]:
    return [
        {"role": "system", "content": build_system_prompt(max_nodes)},
        {"role": "user", "content": prompt.strip()},
    ]


def build_retry_message(errors: str) -> str:
    return RETRY_PROMPT.format(errors=errors)
