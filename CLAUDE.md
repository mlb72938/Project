# FinAnalyzer

投資金融商品分析平台。功能、架構、部署細節見 README.md；決策與事故紀錄見 docs/DEVLOG.md，動手前先看其中的「開發注意事項」。

- 後端 `backend/`：FastAPI、SQLAlchemy 2、Alembic、PostgreSQL 16，用 uv 管理；爬蟲排程是 `app/worker.py`
- 前端 `frontend/`：React 19、TypeScript、Vite、Recharts
- 部署：Docker Compose、Caddy（HTTPS）、Prometheus／Alertmanager／Grafana；GitHub Actions 的 CI 通過後，由 VM 上的 self-hosted runner 自動部署

## 安全規則（開發機可能就是正式 VM）

- 正式環境在 `/opt/finanalyzer`，compose 專案名是 `fin-analyzer`，資料庫 127.0.0.1:5432、後端 8000。這個 repo 的 compose 專案名相同，在 repo 裡直接 `docker compose up/down` 會動到正式環境。要另起一套請加 `-p <其他名稱>`。
- `backend/app/config.py` 預設的 DATABASE_URL 就是正式資料庫。沒有明確指定 DATABASE_URL 時，不要執行 alembic、pytest 或 `app.tools.*`。開發用 `make dev` 的資料庫（5434），測試用 SQLite 或拋棄式 PostgreSQL。
- 不讀、不印 `.env` 和 `.backup-github/` 的內容（密鑰、備份密碼）。
- 查正式資料只用唯讀交易（`PGOPTIONS="-c default_transaction_read_only=on"`）。要改資料，先列出變更給使用者確認。
- 部署、重啟、改設定等正式環境操作，都要先經使用者同意。
- 外部資料來源：User-Agent 用 `FinAnalyzerBot/0.1 (educational project)`，不壓測、不繞過反爬機制。高壓測試只對 demo 行情的獨立環境。
- 文件中的 VM IP 一律寫 192.168.56.10。

## 常用指令

主機的 Node 版本太舊，前端指令一律透過 Makefile 的 node 容器執行。

| 指令 | 用途 |
|---|---|
| `make dev` / `make dev-down` / `make dev-reset` | 開發環境：資料庫 5434、後端 8001、前端 5174（compose 專案 `fin-analyzer-local`），帳號 demo／demo-pass-123 |
| `make test` | 後端測試（SQLite；`TEST_DATABASE_URL` 可指向拋棄式 PostgreSQL，不要指向 5432） |
| `make lint` | ruff check + format check、前端 tsc + i18n 檢查 |
| `make check-infra` | 驗證 compose、Prometheus 規則與單元測試、Alertmanager 設定 |
| `make migration m="..."` | 修改 `models.py` 後產生遷移（開發資料庫） |
| `make test-live` | 連真實資料來源的契約測試（會對外連線，不要頻繁執行） |

## 慣例

- 介面文字直接用中文寫在程式碼裡，並包在 `t()`／`tn()`／`tk()` 中；中文原文就是翻譯鍵，英文和日文翻譯放在 `frontend/src/locales/` 與 `backend/app/locales/` 的 en.json、ja.json。新增字串時兩個翻譯檔都要補上，`npm run i18n` 會檢查。
- 頁面不要太長：超過約 2 個桌面螢幕（手機約 3 個）就拆成分頁或子頁。
- Commit 與 PR 標題用英文 Conventional Commits（`feat:`、`fix:`、`build:`、`chore:`），PR 說明用英文。
- 每個 PR 都在 docs/DEVLOG.md 加一則中文紀錄（決策、事故、部署與資料狀態），不記服務中斷。
- 版本由 release-please 管理。release PR 合併前，在 CHANGELOG.md 該版本標題下加中文摘要和「升級注意」，發佈後用同一段更新 GitHub Release。準備 release PR 期間不合併其他 PR。
- 每次部署都會重啟爬蟲，連續部署可能讓 Google News 回 429，通常 10–30 分鐘後自行恢復。自動回滾只涵蓋 backend 和 frontend。
