.PHONY: up down logs migrate revision seed test lint fmt mypy

up: ## поднять инфраструктуру и сервисы
	docker compose up -d --build

down: ## остановить и удалить контейнеры
	docker compose down

logs: ## смотреть логи
	docker compose logs -f

migrate: ## применить миграции Alembic
	cd backend && uv run alembic upgrade head
	cd backend && uv run python -m app.core.modules.migrate

revision: ## создать миграцию: make revision m="add table"
	cd backend && uv run alembic revision --autogenerate -m "$(m)"

seed: ## создать super-admin из SUPERADMIN_EMAIL/SUPERADMIN_PASSWORD (идемпотентно)
	cd backend && uv run python -m app.cli seed-superadmin

test: ## прогнать тесты backend
	cd backend && uv run pytest -q

lint: ## проверить линтером и форматирование
	cd backend && uv run ruff check . && uv run ruff format --check .

mypy: ## проверить типы mypy
	cd backend && uv run mypy app

fmt: ## отформатировать код
	cd backend && uv run ruff format . && uv run ruff check --fix .
