# 正式環境（建議在 /opt/finanalyzer）：make up / make status / make deploy TAG=...
# 開發環境（~/Project）：make dev 一鍵啟動（示範資料），make dev-down 停止
# 設定過 GitHub 備份（make setup-github-backup）才包含 backup-github 服務
COMPOSE      := docker compose --profile monitoring $(if $(wildcard .backup-github/repo),--profile backup-github)
# 開發機可能就是正式 VM：開發用資料庫是獨立的 compose 專案（fin-analyzer-local，5434），
# 後端 8001、前端 5174，不碰正式環境的 5432／8000／8080。帳密固定為開發用，不讀 .env
DEV_COMPOSE  := DB_PORT=5434 POSTGRES_USER=finapp POSTGRES_PASSWORD=finapp-dev POSTGRES_DB=finapp \
                docker compose -p fin-analyzer-local
DEV_DB_URL   := postgresql+psycopg://finapp:finapp-dev@127.0.0.1:5434/finapp
DEV_ENV      := DATABASE_URL=$(DEV_DB_URL) MARKET_DATA_PROVIDER=$${MARKET_DATA_PROVIDER:-demo} \
                SECRET_KEY=dev-only-secret-key-not-for-production-0123456789
DEV_DIR      := .dev
# 本機 Node 18 跑不了 Vite 8：前端一律在容器裡執行，映像與 frontend/Dockerfile 的建置階段相同
NODE_VOLUMES := -v $(CURDIR)/frontend:/app -v fin-dev-node-modules:/app/node_modules -w /app
NODE_IMAGE   := $(shell sed -n 's/^FROM \(node:[^ ]*\).*/\1/p' frontend/Dockerfile)
NODE_DEPS    := [ -x node_modules/.bin/vite ] || npm ci --no-audit --no-fund
# 檢查設定用的映像與正式環境相同：版本只寫在 docker-compose.yml 與 caddy/Dockerfile
PROM_IMAGE   := $(shell sed -n 's/^ *image: \(prom\/prometheus:[^ ]*\).*/\1/p' docker-compose.yml)
AM_IMAGE     := $(shell sed -n 's/^ *image: \(prom\/alertmanager:[^ ]*\).*/\1/p' docker-compose.yml)
CADDY_IMAGE  := $(shell sed -n 's/^FROM \(caddy:[0-9.]*-alpine\).*/\1/p' caddy/Dockerfile)
VERSION      := $(shell cat version.txt 2>/dev/null || echo dev)
GIT_SHA      := $(shell git rev-parse --short HEAD 2>/dev/null || echo local)

.PHONY: help up up-core stop logs crawler-logs ps status pull deploy rollback smoke trust-ca \
        backup restore setup-github-backup fetch-backup setup-vm install-runner dev dev-down dev-reset db backend-dev frontend-dev \
        crawler-dev seed migrate migration reset-db test test-live loadtest lint check-infra version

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
setup-github-backup: ## 設定每日備份加密後上傳到私人 GitHub 倉庫（會要求輸入加密密碼）
	./scripts/setup-github-backup.sh $(REPO)
fetch-backup:  ## 從 GitHub 下載並解密備份到 backups/：make fetch-backup [FILE=檔名｜list] [REPO=倉庫網址]
	REPO="$(REPO)" ./scripts/fetch-backup.sh $(FILE)
trust-ca:      ## 匯出 Caddy 內建 CA 根憑證（給瀏覽器信任）
	./scripts/trust-ca.sh
setup-vm:      ## VM 初次設定：Docker、防火牆、/opt/finanalyzer 與 .env
	./scripts/setup-vm.sh
install-runner: ## 安裝 GitHub self-hosted runner：make install-runner TOKEN=xxx
	./scripts/install-runner.sh $(TOKEN)
reset-db:      ## 刪除這個部署的所有資料 volume 重新開始（資料會全部清空！會要求確認）
	@printf '會刪除 compose 專案 fin-analyzer（正式環境）的資料庫與所有資料，輸入 reset 確認：'; \
	  read ans; [ "$$ans" = reset ] || { echo "已取消"; exit 1; }
	$(COMPOSE) down -v

# ---------------------------------------------------------------- 開發環境
dev:           ## 一鍵啟動開發環境（示範資料）：前端 http://localhost:5174，帳號 demo／demo-pass-123
	@$(MAKE) --no-print-directory seed
	@mkdir -p $(DEV_DIR)
	@if [ -f $(DEV_DIR)/backend.pid ] && kill -0 $$(cat $(DEV_DIR)/backend.pid) 2>/dev/null; then \
	  echo "後端已在執行（8001）"; \
	else \
	  setsid sh -c 'cd backend && exec env $(DEV_ENV) .venv/bin/uvicorn app.main:app --reload --port 8001' \
	    > $(DEV_DIR)/backend.log 2>&1 < /dev/null & echo $$! > $(DEV_DIR)/backend.pid; \
	fi
	@docker stop fin-dev-ui >/dev/null 2>&1 || true
	@docker run -d --rm --name fin-dev-ui --network host -e VITE_API_PROXY=http://localhost:8001 \
	  $(NODE_VOLUMES) $(NODE_IMAGE) sh -c "$(NODE_DEPS) && npx vite --port 5174 --strictPort --host 127.0.0.1" >/dev/null
	@printf '等待服務啟動'; for i in $$(seq 1 180); do \
	  curl -sf -o /dev/null http://127.0.0.1:8001/api/health && curl -sf -o /dev/null http://127.0.0.1:5174/ && break; \
	  printf '.'; sleep 1; done; echo
	@curl -sf -o /dev/null http://127.0.0.1:5174/ || { echo "前端沒有啟動，查看 docker logs fin-dev-ui"; exit 1; }
	@echo "開發環境已啟動："
	@echo "  前端  http://localhost:5174（帳號 demo，密碼 demo-pass-123）"
	@echo "  後端  http://localhost:8001/docs（日誌 $(DEV_DIR)/backend.log）"
	@echo "  停止  make dev-down；清空開發資料庫 make dev-reset"
dev-down:      ## 停止開發環境（開發資料庫的資料保留）
	-@[ -f $(DEV_DIR)/backend.pid ] && env kill -TERM -- -$$(cat $(DEV_DIR)/backend.pid) 2>/dev/null; true
	-@[ -f $(DEV_DIR)/backend.pid ] && mv $(DEV_DIR)/backend.pid $(DEV_DIR)/backend.pid.stopped; true
	-@docker stop fin-dev-ui >/dev/null 2>&1; true
	$(DEV_COMPOSE) stop db
dev-reset: dev-down ## 清空開發資料庫（只影響 fin-analyzer-local，不影響正式環境）
	$(DEV_COMPOSE) down -v
db:            ## 只啟動開發用 PostgreSQL（127.0.0.1:5434）
	$(DEV_COMPOSE) up -d --wait db
seed: migrate  ## 建立示範資料（帳號、觀察清單、持倉、台股資料、新聞）
	cd backend && $(DEV_ENV) .venv/bin/python -m app.tools.seed_demo
backend-dev: migrate ## 前景執行後端（8001，開發資料庫，預設 demo 行情）
	cd backend && $(DEV_ENV) .venv/bin/uvicorn app.main:app --reload --port 8001
frontend-dev:  ## 前景執行前端（5174，代理到 8001 的後端）
	docker run --rm -it --network host -e VITE_API_PROXY=http://localhost:8001 $(NODE_VOLUMES) $(NODE_IMAGE) \
	  sh -c "$(NODE_DEPS) && npx vite --port 5174 --strictPort --host 127.0.0.1"
crawler-dev:   ## 本機執行爬蟲排程（開發資料庫）
	cd backend && $(DEV_ENV) .venv/bin/python -m app.worker
migrate: db    ## 開發資料庫套用遷移
	cd backend && uv sync -q && $(DEV_ENV) .venv/bin/alembic upgrade head
migration: db  ## 修改 models.py 後產生新遷移：make migration m="add xxx"
	cd backend && $(DEV_ENV) .venv/bin/alembic revision --autogenerate -m "$(m)"

# ---------------------------------------------------------------- 品質檢查
test:          ## 後端測試（SQLite；TEST_DATABASE_URL 可改用拋棄式 PostgreSQL，不要指向 5432）
	cd backend && DATABASE_URL=$${TEST_DATABASE_URL:-sqlite:///./test.db} uv run pytest -q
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
	docker run --rm $(NODE_VOLUMES) $(NODE_IMAGE) sh -c "$(NODE_DEPS) && npm run lint"
check-infra:   ## 用官方映像驗證 compose / Caddy / Prometheus / Alertmanager 設定
	docker compose --profile monitoring config -q
	docker run --rm -v $(CURDIR)/deploy/prometheus:/etc/prometheus --entrypoint promtool $(PROM_IMAGE) check config /etc/prometheus/prometheus.yml
	docker run --rm -v $(CURDIR)/deploy/prometheus:/etc/prometheus -w /etc/prometheus --entrypoint promtool $(PROM_IMAGE) test rules alerts.test.yml
	docker run --rm -v $(CURDIR)/deploy/alertmanager:/cfg --entrypoint amtool $(AM_IMAGE) check-config /cfg/alertmanager.yml
	docker run --rm -v $(CURDIR)/deploy/caddy:/cfg $(CADDY_IMAGE) caddy validate --config /cfg/Caddyfile --adapter caddyfile
version:       ## 顯示目前版本
	@echo $(VERSION)+$(GIT_SHA)
