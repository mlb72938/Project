# FinAnalyzer：投資金融商品分析平台

這個 Web 應用用來追蹤股票、ETF、加密貨幣等金融商品，並做技術分析、風險分析與投資組合管理。

| 層級 | 技術 |
|---|---|
| 前端 | React 18 + TypeScript + Vite + Recharts |
| 後端 API | FastAPI + SQLAlchemy 2 + pandas/numpy |
| 資料庫 | PostgreSQL 16（行情快取、觀察清單、持倉） |
| 行情來源 | yfinance（Yahoo Finance），可切換為離線 `demo` 模擬資料 |
| Python 環境 | uv |
| 容器化 | Docker / Docker Compose（Podman 亦相容） |
| DevOps | GitHub Actions CI/CD → GHCR，可選擇自動部署到 VM（self-hosted runner） |

## 功能

- **觀察清單**：新增、刪除商品並更新行情，例如 `AAPL`、`2330.TW`、`0050.TW`、`BTC-USD`。
- **個股分析**
  - 指標：區間報酬、年化報酬、年化波動、夏普值、最大回撤、單日 95% VaR、Beta（可指定基準，例如 SPY）。
  - 技術指標：SMA20/60、布林通道、RSI(14)、MACD(12,26,9)。
  - 系統會依指標自動給出文字訊號，例如黃金交叉、超買或超賣。
- **比較分析**：最多 8 檔商品的累積績效（起點為 100）、日報酬相關係數矩陣，以及風險報酬指標對照。
- **投資組合**：持倉 CRUD、市值與未實現損益、權重圓餅圖、組合年化波動與夏普值。

> 平台上的數據與訊號只供學習參考，不構成投資建議。

## 系統架構

```mermaid
flowchart LR
  U[瀏覽器] -->|:8080| N[nginx<br/>React 靜態檔]
  N -->|/api 反向代理| B[FastAPI<br/>:8000]
  B --> P[(PostgreSQL)]
  B -->|行情| Y[Yahoo Finance]
```

```mermaid
flowchart LR
  D[git push / PR] --> CI[CI：ruff + pytest on PostgreSQL<br/>前端 tsc + build<br/>docker compose smoke test]
  CI -->|main 成功| CD[CD：建置映像 → GHCR]
  CD -->|選用| VM[Ubuntu VM<br/>self-hosted runner<br/>docker compose pull && up]
```

## 目錄結構

```
backend/            FastAPI 服務
  app/
    main.py         進入點、/api/health
    models.py       SQLAlchemy 模型（Asset, PriceBar, Holding）
    schemas.py      Pydantic schema
    routers/        assets / analysis / portfolio
    services/       market_data（資料來源）、prices（DB 快取）、analytics（指標計算）
  tests/            pytest（單元測試與 API 測試）
  Dockerfile
frontend/           React SPA
  src/pages/        Watchlist / AssetDetail / Compare / Portfolio
  nginx.conf        正式環境：提供靜態檔並代理 /api
  Dockerfile
docker-compose.yml
.github/workflows/  ci.yml、cd.yml
```

## 快速開始（在 Ubuntu VM 上）

### 1. 安裝 Docker

```bash
sudo apt update && sudo apt install -y docker.io docker-compose-v2 make
sudo usermod -aG docker $USER   # 重新登入後生效
```

### 2. 一鍵啟動整個系統

```bash
git clone https://github.com/mlb72938/Project.git && cd Project
cp .env.example .env            # 視需要修改密碼
make up                         # 等同 docker compose up -d --build
```

- 前端：http://<VM-IP>:8080
- API 文件（Swagger）：http://<VM-IP>:8000/docs

VM 無法連外網時，在 `.env` 設定 `MARKET_DATA_PROVIDER=demo` 改用模擬資料。

### 3. 本機開發模式（支援熱重載）

```bash
# 安裝 uv 與 Node.js 20
curl -LsSf https://astral.sh/uv/install.sh | sh
curl -fsSL https://deb.nodesource.com/setup_20.x | sudo -E bash - && sudo apt install -y nodejs

make backend-dev     # 只用 Docker 啟動 PostgreSQL，後端由 uv 執行（:8000）
make frontend-dev    # 另開終端機啟動 Vite dev server（:5173，/api 自動代理到 :8000）
```

在 VS Code Remote-SSH 中開啟 5173 或 8000 埠時，VS Code 會自動做 port forwarding，可以直接用本機瀏覽器開啟。

### 4. 測試與程式碼檢查

```bash
make test   # pytest（預設使用 SQLite 與 demo 行情，不需要網路）
make lint   # ruff check / ruff format --check / tsc
```

## API 一覽

| Method | Path | 說明 |
|---|---|---|
| GET | `/api/health` | 健康檢查（含 DB 連線） |
| GET / POST | `/api/assets` | 列出或新增觀察清單商品 |
| GET / DELETE | `/api/assets/{symbol}` | 查詢或刪除商品 |
| POST | `/api/assets/{symbol}/refresh` | 重新抓取行情 |
| GET | `/api/assets/{symbol}/prices?period=1y` | 日 K 資料 |
| GET | `/api/analysis/{symbol}?period=1y&benchmark=SPY` | 指標、技術指標與訊號 |
| POST | `/api/analysis/compare` | 多商品比較，body：`{"symbols":[...],"period":"1y"}` |
| GET | `/api/portfolio` | 投資組合總覽 |
| POST | `/api/portfolio/holdings` | 新增持倉 |
| PATCH / DELETE | `/api/portfolio/holdings/{id}` | 修改或刪除持倉 |

`period` 可選 `3mo`、`6mo`、`1y`、`2y`、`5y`。

## DevOps 流程

1. **CI**（[.github/workflows/ci.yml](.github/workflows/ci.yml)）：每次 push 或 PR 都會執行。
   - 後端：用 uv 安裝套件，接著跑 `ruff check`、`ruff format --check`，再對 **PostgreSQL service container** 跑 pytest。
   - 前端：TypeScript 型別檢查與正式 build。
   - 整合：用 `docker compose up --wait` 啟動整個系統，再透過 nginx 打 API 做 smoke test。
2. **CD**（[.github/workflows/cd.yml](.github/workflows/cd.yml)）
   - main 分支的 CI 成功後，建置 backend 與 frontend 映像並推送到 `ghcr.io/mlb72938/fin-analyzer-*`，標籤為 `latest` 與 commit SHA。
   - 推送 `v1.0.0` 這類 tag 時，會發佈對應的版本號映像。
3. **自動部署到 VM（選用）**
   1. 在 GitHub repo 的 Settings → Actions → Runners 新增 self-hosted runner，並依指示安裝到 Ubuntu VM。
   2. 在 Settings → Secrets and variables → Actions → Variables 新增 `ENABLE_VM_DEPLOY=true`。
   3. 之後每次合併到 main，VM 會自動執行 `docker compose pull && up`。
   - 也可以手動部署：在 VM 上執行 `make pull`。
4. **Dependabot**：每週檢查 Python、npm、Docker 與 Actions 的相依套件更新。

## Podman

```bash
sudo apt install -y podman podman-compose
podman-compose up -d --build
```
