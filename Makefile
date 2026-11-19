.PHONY: up stop logs ps pull db backend-dev frontend-dev crawler-dev migrate migration reset-db test lint

up:            ## 建置並啟動全部服務
	docker compose up -d --build
stop:          ## 停止並移除容器（保留資料庫 volume）
	docker compose down
logs:
	docker compose logs -f --tail=100
crawler-logs:
	docker compose logs -f --tail=100 crawler
ps:
	docker compose ps
pull:          ## 從 GHCR 拉取 CD 產出的映像並啟動（不在本機建置）
	docker compose pull && docker compose up -d --no-build

db:            ## 只啟動 PostgreSQL（本機開發用）
	docker compose up -d db
backend-dev: db
	cd backend && uv sync && uv run alembic upgrade head && uv run uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
crawler-dev:   ## 本機執行爬蟲排程
	cd backend && uv run python -m app.worker

migrate:       ## 套用資料庫遷移
	cd backend && uv run alembic upgrade head
migration:     ## 修改 models.py 後產生新遷移：make migration m="add xxx"
	cd backend && uv run alembic revision --autogenerate -m "$(m)"
reset-db:      ## 刪除資料庫 volume 重新開始（資料會全部清空！）
	docker compose down -v
frontend-dev:
	cd frontend && npm install && npm run dev

test:
	cd backend && uv run pytest -q
lint:
	cd backend && uv run ruff check . && uv run ruff format --check .
	cd frontend && npm run lint
