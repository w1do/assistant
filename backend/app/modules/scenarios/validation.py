"""Серверный валидатор графа сценария.

Коды проблем стабильны — по ним UI подсвечивает ноду и ведёт оператора к ошибке.
Черновик сохраняется с предупреждениями, а публикация при любой проблеме блокируется.
"""

from collections import deque

from app.core.modules.registry import MESSAGE_NODE_TYPE
from app.modules.scenarios.schemas import ScenarioGraph, ValidationIssue


def validate_graph(graph: ScenarioGraph | None) -> list[ValidationIssue]:
    """Возвращает все проблемы графа; пустой список — граф готов к публикации."""
    if graph is None or not graph.nodes:
        return [
            ValidationIssue(
                code="missing_start_node",
                message="В сценарии нет ни одной ноды: добавьте стартовую ноду",
            )
        ]

    issues: list[ValidationIssue] = []
    node_ids = [node.id for node in graph.nodes]
    known = set(node_ids)

    seen_nodes: set[str] = set()
    for node_id in node_ids:
        if node_id in seen_nodes:
            issues.append(
                ValidationIssue(
                    code="duplicate_node_id",
                    message=f"Идентификатор ноды «{node_id}» повторяется",
                    node_id=node_id,
                )
            )
        seen_nodes.add(node_id)

    seen_edges: set[str] = set()
    for edge in graph.edges:
        if edge.id in seen_edges:
            issues.append(
                ValidationIssue(
                    code="duplicate_edge_id",
                    message=f"Идентификатор связи «{edge.id}» повторяется",
                    edge_id=edge.id,
                )
            )
        seen_edges.add(edge.id)
        if edge.source not in known or edge.target not in known:
            issues.append(
                ValidationIssue(
                    code="broken_edge",
                    message=(
                        f"Связь «{edge.id}» ведёт в несуществующую ноду: "
                        f"{edge.source} → {edge.target}"
                    ),
                    edge_id=edge.id,
                )
            )

    for node in graph.nodes:
        # Текст ноды модуля не обязателен: его формирует хук исполнения модуля.
        if node.type == MESSAGE_NODE_TYPE and not node.text.strip():
            issues.append(
                ValidationIssue(
                    code="empty_text",
                    message=f"У ноды «{node.id}» пустой текст ответа",
                    node_id=node.id,
                )
            )

        seen_buttons: set[str] = set()
        for button in node.buttons:
            if button.id in seen_buttons:
                issues.append(
                    ValidationIssue(
                        code="duplicate_button_id",
                        message=(
                            f"Идентификатор кнопки «{button.id}» повторяется в ноде «{node.id}»"
                        ),
                        node_id=node.id,
                    )
                )
            seen_buttons.add(button.id)

        for button in node.buttons:
            has_branch = any(
                edge.source == node.id
                and edge.condition is not None
                and edge.condition.button_id == button.id
                for edge in graph.edges
            )
            if not has_branch:
                issues.append(
                    ValidationIssue(
                        code="button_without_branch",
                        message=(f"У кнопки «{button.label}» ноды «{node.id}» нет исходящей ветки"),
                        node_id=node.id,
                    )
                )

    start_id = graph.meta.start_node_id
    if start_id is None:
        issues.append(
            ValidationIssue(
                code="missing_start_node",
                message="Не выбрана стартовая нода сценария",
            )
        )
    elif start_id not in known:
        issues.append(
            ValidationIssue(
                code="start_node_not_found",
                message=f"Стартовая нода «{start_id}» отсутствует в графе",
                node_id=start_id,
            )
        )

    fallback_id = graph.meta.fallback_node_id
    if fallback_id is not None and fallback_id not in known:
        issues.append(
            ValidationIssue(
                code="invalid_fallback_node",
                message=f"Fallback-нода «{fallback_id}» отсутствует в графе",
                node_id=fallback_id,
            )
        )

    if start_id is not None and start_id in known:
        adjacency: dict[str, set[str]] = {node_id: set() for node_id in known}
        for edge in graph.edges:
            if edge.source in known and edge.target in known:
                adjacency[edge.source].add(edge.target)
        reachable = {start_id}
        queue = deque([start_id])
        while queue:
            current = queue.popleft()
            for target in adjacency[current]:
                if target not in reachable:
                    reachable.add(target)
                    queue.append(target)
        for node_id in node_ids:
            if node_id not in reachable:
                issues.append(
                    ValidationIssue(
                        code="unreachable_node",
                        message=f"Нода «{node_id}» недостижима из стартовой",
                        node_id=node_id,
                    )
                )

    return issues
