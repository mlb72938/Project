# 正式環境（建議在 /opt/finanalyzer）：make up / make status / make deploy TAG=...
# 開發環境（~/Project）：make backend-dev / make frontend-dev（使用獨立的 compose 專案與 5433 連接埠）
COMPOSE      := docker compose --profile monitoring
DEV_COMPOSE  := DB_PORT=5433 docker compose -p fin-analyzer-dev
VERSION      := $(shell cat version.txt 2>/dev/null || echo dev)
GIT_SHA      := $(shell git rev-parse --short HEAD 2>/dev/null || echo local)

.PHONY: help up up-core stop logs crawler-logs ps status pull deploy rollback smoke trust-ca \
        backup restore setup-vm install-runner db backend-dev frontend-dev crawler-dev migrate migration \
        reset-db test test-live loadtest lint check-infra version

help:          ## 列出所有指令
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk -F':.*?## ' '{printf "  %-16s %s\n", $$1, $$2}'

# ---------------------------------------------------------------- 正式環境
up:            ## 在本機建置並啟動全部服務（含 HTTPS 與監控）
	@mkdir -p backups/metrics
	APP_VERSION=$(VERSION)+$(GIT_SHA) GIT_SHA=$(GIT_SHA) $(COMPOSE) up -d --build --wait
	@./scripts/smoke.sh || true
up-core:       ## 只啟動應用（不含監控，較省記憶體）
	APP_VERSION=$(VERSION)+$(GIT_SHA) GIT_SHA=$(GIT_SHA) docker compose up -d --build --wait
stop:          ## 停止並移除容器（保留資料 volume）
	$(COMPOSE) down
logs:
	$(COMPOSE) logs -f --tail=100
crawler-logs:
	docker compose logs -f --tail=100 crawler
ps status:     ## 服務狀態與目前部署版本
	@$(COMPOSE) ps --format 'table {{.Service}}\t{{.State}}\t{{.Status}}'
	@echo "部署版本：$$(cat .deploy/current 2>/dev/null || echo 本機建置)"
pull:          ## 從 GHCR 拉 latest 映像並部署（含冒煙測試與失敗回滾）
	./scripts/deploy.sh latest
deploy:        ## 部署指定版本：make deploy TAG=1.2.0 或 TAG=sha-abc1234
	./scripts/deploy.sh $(TAG)
rollback:      ## 回到上一個成功部署的版本
	./scripts/deploy.sh $$(cat .deploy/previous)
smoke:         ## 經 HTTPS 做冒煙測試
	./scripts/smoke.sh
backup:        ## 立即備份資料庫到 backups/（manual-*.dump，保留 10 份）
	@mkdir -p backups/metrics
	BACKUP_UID=$$(id -u) BACKUP_GID=$$(id -g) docker compose run --rm --no-deps -T backup sh /backup/backup.sh manual 10
restore:       ## 從備份還原（會覆蓋目前資料，先自動備份一次）：make restore FILE=backups/daily-xxx.dump
	./scripts/restore.sh $(FILE)
trust-ca:      ## 匯出 Caddy 內建 CA 根憑證（給瀏覽器信任）
	./scripts/trust-ca.sh
setup-vm:      ## VM 初次設定：Docker、防火牆、/opt/finanalyzer 與 .env
	./scripts/setup-vm.sh
install-runner: ## 安裝 GitHub self-hosted runner：make install-runner TOKEN=xxx
	./scripts/install-runner.sh $(TOKEN)
reset-db:      ## 刪除所有資料 volume 重新開始（資料會全部清空！）
	$(COMPOSE) down -v

# ---------------------------------------------------------------- 開發環境
db:            ## 只啟動開發用 PostgreSQL（127.0.0.1:5433）
	$(DEV_COMPOSE) up -d db
backend-dev: db
	cd backend && uv sync && uv run alembic upgrade head && uv run uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
frontend-dev:
	cd frontend && npm install && npm run dev
crawler-dev:   ## 本機執行爬蟲排程
	cd backend && uv run python -m app.worker
migrate:       ## 套用資料庫遷移
	cd backend && uv run alembic upgrade head
migration:     ## 修改 models.py 後產生新遷移：make migration m="add xxx"
	cd backend && uv run alembic revision --autogenerate -m "$(m)"

# ---------------------------------------------------------------- 品質檢查
test:
	cd backend && uv run pytest -q
test-live:     ## 連線到真實資料來源的契約測試（TWSE / TPEx / 各投信）
	cd backend && RUN_LIVE=1 uv run pytest -m live -v
# 高壓測試：對 HOST 施壓（請用 MARKET_DATA_PROVIDER=demo 的獨立環境，不要對正式環境執行）
HOST     ?= http://127.0.0.1:8000
USERS    ?= 50
SPAWN    ?= 5
DURATION ?= 5m
loadtest:      ## 高壓測試：make loadtest HOST=... USERS=100 SPAWN=10 DURATION=10m
	mkdir -p loadtest/reports
	uvx --from locust==2.48.0 locust -f loadtest/locustfile.py --host $(HOST) --headless \
	  -u $(USERS) -r $(SPAWN) -t $(DURATION) --csv loadtest/reports/run --html loadtest/reports/run.html
lint:
	cd backend && uv run ruff check . && uv run ruff format --check .
	cd frontend && npm run lint
check-infra:   ## 用官方映像驗證 compose / Caddy / Prometheus / Alertmanager 設定
	docker compose --profile monitoring config -q
	docker run --rm -v $(CURDIR)/deploy/prometheus:/etc/prometheus --entrypoint promtool prom/prometheus:v2.55.1 check config /etc/prometheus/prometheus.yml
	docker run --rm -v $(CURDIR)/deploy/prometheus:/etc/prometheus -w /etc/prometheus --entrypoint promtool prom/prometheus:v2.55.1 test rules alerts.test.yml
	docker run --rm -v $(CURDIR)/deploy/alertmanager:/cfg --entrypoint amtool prom/alertmanager:v0.27.0 check-config /cfg/alertmanager.yml
	docker run --rm -v $(CURDIR)/deploy/caddy:/cfg caddy:2.8.4-alpine caddy validate --config /cfg/Caddyfile --adapter caddyfile
version:       ## 顯示目前版本
	@echo $(VERSION)+$(GIT_SHA)
