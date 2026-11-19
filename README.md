# FinAnalyzer：投資金融商品分析平台

這個 Web 應用用來追蹤股票、ETF、加密貨幣等金融商品。主要功能：

- 個人帳號，每位使用者的資料分開保存
- 技術分析與風險分析
- 投資組合管理
- 自動爬取新聞與市場公開資訊
- 每一筆使用者輸入都會寫進資料庫保存

| 層級 | 技術 |
|---|---|
| 前端 | React 18 + TypeScript + Vite + Recharts |
| 後端 API | FastAPI + SQLAlchemy 2 + pandas/numpy |
| 認證 | JWT（PyJWT）+ bcrypt 密碼雜湊 |
| 資料庫 | PostgreSQL 16，資料表結構由 Alembic 遷移管理 |
| 爬蟲 | httpx + feedparser（Google News / Yahoo Finance RSS）、yfinance |
| 最佳化 | scipy（SLSQP） |
| Python 環境 | uv |
| 容器化 | Docker / Docker Compose（Podman 亦相容） |
| DevOps | GitHub Actions CI/CD → GHCR，可選擇自動部署到 VM（self-hosted runner） |

## 功能

### 帳號與活動紀錄
- **註冊與登入**：密碼以 bcrypt 雜湊保存。登入後取得 JWT，有效期 12 小時。
- **資料隔離**：每位使用者有自己的觀察清單和投資組合。行情快取則所有人共用，避免重複抓取。
- **輸入紀錄**：所有 `/api` 請求都會寫入 `audit_logs` 表，由 ASGI 中介層 [app/audit.py](backend/app/audit.py) 負責。
  - 記錄欄位：使用者、方法、路徑、查詢參數、JSON 內容、狀態碼、IP、User-Agent、耗時。
  - 名稱含 `password`、`token`、`secret` 的欄位一律遮蔽成 `***`。
  - 登入失敗也會記錄，可用來追查異常嘗試。
  - 使用者可在「活動紀錄」頁查看自己的紀錄。

### 市場概況與爬蟲
由獨立的 `crawler` 容器定時執行，預設每 30 分鐘一次，也可以在頁面上手動觸發。

| 類別 | 內容 | 來源 |
|---|---|---|
| 主要指數 | S&P 500、那斯達克、道瓊、費半、台灣加權、日經、恆生 | yfinance |
| 利率與市場預期 | 美債 3M / 5Y / 10Y / 30Y 殖利率，自動計算 10Y−3M 利差並判斷殖利率曲線是否倒掛 | yfinance |
| 情緒 | VIX 恐慌指數、新聞情緒平均值 | yfinance、爬蟲 |
| 原物料、匯率、加密貨幣 | 黃金、原油、銅、美元指數、美元/台幣、美元/日圓、BTC、ETH | yfinance |
| 產業趨勢 | 12 檔美股類股 ETF 在 1 週、1 月、3 月、今年的報酬（產業輪動圖）；7 個產業主題新聞 | yfinance、Google News |
| 新聞 | 台股、美股、總經、國際市場新聞；觀察清單中每檔個股的新聞 | Google News RSS、Yahoo Finance RSS |
| 分析師預期 | 目標價（平均、最高、最低）、評等、預估 EPS、本益比、下次財報日與 EPS 和營收預估 | yfinance |

- 每篇新聞會以中英文關鍵字字典計算情緒分數，範圍 −1 到 1。這個方法很粗略，只適合當參考，日後可換成 FinBERT 等模型。
- 每次爬蟲執行都會寫一筆 `crawl_runs` 紀錄（成功或失敗、筆數、錯誤訊息），方便觀察。
- 爬蟲使用公開 RSS，不直接解析網頁 HTML，並帶有可識別的 User-Agent。新聞超過 30 天會自動清除。

### 技術分析（個股頁）

| 類型 | 指標 |
|---|---|
| 主圖疊加 | SMA 20/60、EMA 12/26、布林通道 |
| 動能 | RSI(14)、KD(9,3,3)（台股算法）、MACD(12,26,9)、威廉 %R(14)、CCI(20)、ROC(12) |
| 趨勢強度與波動 | ADX / +DI / −DI(14)、ATR(14)、乖離率(20) |
| 量能 | 成交量、OBV、MFI(14) |
| 風險報酬 | 區間與年化報酬、年化波動、夏普值、Sortino、Calmar、最大回撤、日 VaR 95%、Beta |

- 副圖指標可以自由勾選，你的選擇會記在瀏覽器裡。所有圖表的游標會同步移動。
- 指標用完整歷史資料計算後再截取區間，所以長天期均線在區間第一天就有值。
- 系統會自動產生文字訊號，例如均線、MACD、KD 的黃金或死亡交叉，ADX 判斷的趨勢強弱，以及 RSI、威廉、CCI、MFI 的超買超賣。

### 綜合評價（個股頁「綜合評價」分頁）
- **五大面向評分**：趨勢、動能、風險、估值（分析師）、新聞情緒，各自換算成 0–100 分後加權。
  - 缺少資料的面向會自動排除，例如 ETF 沒有分析師資料；排除後權重重新分配，不會用模擬資料填補。
- **依投資期間給建議**：短線、中期、長期使用不同權重。短線偏重動能，長期偏重風險與估值。
- **優勢與風險提醒**：例如 RSI 過熱、乖離過大、波動劇烈。
- **交易計畫參考**：
  - 停損價：收盤價減 2 倍 ATR。
  - 建議部位上限：依 1% 風險法則計算。
  - 20 日與 60 日支撐和壓力、分析師目標價。

### 依時間長短區分的風險係數（個股頁「風險分析」分頁）
- **分期間計算**：1 月、3 月、6 月、1 年、3 年、5 年。
- **指標**：累積與年化報酬、年化波動、下檔波動、夏普、Sortino、Calmar、最大回撤、VaR 95%、CVaR 95%、Beta、與基準的相關係數、上漲日比例、最佳和最差單日。
- **風險等級**：用近一年波動概略換算成 RR1–RR5。
- **基準**：台股自動對 ^TWII，其他對 ^GSPC。
- **滾動圖表**：滾動年化波動、滾動夏普、滾動 Beta、回撤水下圖。

### 效率前緣與資產配置（「資產配置」頁）
- **計算條件**：只能做多，可設單一資產權重上限。估計期間可選 1、2、3、5 年。
- **效率前緣**：用 scipy SLSQP 求解，並畫出 1,500 組隨機組合作為對照。
- **比較的策略**：目前配置、最小變異（保守）、最大夏普（穩健）、風險平價、等權重、前緣高報酬端（積極）。
- **分析內容**：
  - 每個策略的權重與風險貢獻。
  - 調整到目標配置所需的權重與金額。
  - 歷史回測（每日再平衡）。
- **組合診斷**：集中度（HHI）、主要風險來源、相關性，以及是否位於效率前緣下方。

### 轉場與動畫
- 換頁時淡入加上滑動，卡片和表格列依序浮現。
- 數字從 0 跑到目標值，評分儀表和長條會逐漸展開。
- 分頁有滑動指示條；載入中顯示骨架閃爍和頂端進度條。
- 作業系統設定「減少動態效果」時，所有動畫自動關閉。

### 其他功能
- **比較分析**：最多 8 檔商品的累積績效、相關係數矩陣、風險指標對照。
- **投資組合**：持倉 CRUD、市值與損益、權重圓餅圖、組合的波動與夏普值。

> 平台上的數據與訊號只供學習參考，不構成投資建議。

## 系統架構

```mermaid
flowchart LR
  U[瀏覽器] -->|:8080| N[nginx<br/>React 靜態檔]
  N -->|/api 反向代理| B[FastAPI<br/>JWT 認證 + Audit 中介層]
  B --> P[(PostgreSQL)]
  C[crawler 排程容器] --> P
  C -->|RSS| G[Google News / Yahoo RSS]
  C -->|行情| Y[Yahoo Finance]
  B -->|行情 / 分析師預期| Y
```

主要資料表：`users`、`watchlist_items`、`assets`、`price_bars`、`holdings`、`audit_logs`、`news_articles`、`market_indicators`、`analyst_snapshots`、`crawl_runs`。

```mermaid
flowchart LR
  D[git push / PR] --> CI[CI：ruff + Alembic 遷移檢查 + pytest on PostgreSQL<br/>前端 tsc + build<br/>docker compose smoke test]
  CI -->|main 成功| CD[CD：建置映像 → GHCR]
  CD -->|選用| VM[Ubuntu VM<br/>self-hosted runner<br/>docker compose pull && up]
```

## 目錄結構

```
backend/
  app/
    main.py          進入點、/api/health
    security.py      bcrypt、JWT、get_current_user
    audit.py         記錄所有 API 輸入的 ASGI 中介層
    models.py        SQLAlchemy 模型
    routers/         auth / assets / analysis / portfolio / market / audit
    services/        market_data（行情來源）、prices（DB 快取）、analytics（指標計算）
    crawler/         feeds（RSS）、sentiment（情緒分數）、market（市場概況、分析師預期）、jobs（爬蟲工作）
    worker.py        爬蟲排程主程式
  migrations/        Alembic 遷移
  tests/             pytest（認證、資料隔離、輸入紀錄、爬蟲、指標、API）
frontend/
  src/auth.tsx       登入狀態（AuthContext）
  src/pages/         Login / Market / Watchlist / AssetDetail / Compare / Portfolio / Activity
docker-compose.yml   db / backend / crawler / frontend
.github/workflows/   ci.yml、cd.yml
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
cp .env.example .env
# 編輯 .env：至少把 SECRET_KEY 換成隨機字串（可用 openssl rand -hex 32 產生）
make up
```

- 前端：http://<VM-IP>:8080。先註冊帳號再登入。
- API 文件（Swagger）：http://<VM-IP>:8000/docs。用 `/api/auth/login` 取得 token 後，按 Authorize 貼上即可測試其他 API。
- 爬蟲啟動約 1 分鐘後，「市場概況」頁就會有資料。查看爬蟲日誌：`make crawler-logs`。

如果 VM 無法連外網，在 `.env` 設定 `MARKET_DATA_PROVIDER=demo` 改用模擬行情。此時新聞爬蟲會失敗，失敗原因會記錄在 crawl_runs。

> **從舊版本升級**：如果你之前執行過舊版的 `make up`，資料庫裡的舊資料表沒有遷移紀錄，Alembic 會因此失敗。請先執行 `make reset-db`（注意：會清空資料庫）再 `make up`。

### 3. 本機開發模式（支援熱重載）

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh && source ~/.bashrc
curl -fsSL https://deb.nodesource.com/setup_20.x | sudo -E bash - && sudo apt install -y nodejs

make backend-dev     # 用 Docker 啟動 PostgreSQL，套用遷移後啟動後端（:8000）
make frontend-dev    # 另開終端機啟動 Vite（:5173）
make crawler-dev     # （選用）另開終端機執行爬蟲
```

### 4. 測試、程式碼檢查與資料庫遷移

```bash
make test                          # pytest（SQLite + demo 行情，網路請求已 mock）
make lint                          # ruff check / ruff format --check / tsc
make migration m="add some field"  # 修改 models.py 後產生新的遷移檔
make migrate                       # 套用遷移
```

## API 一覽

除了 `/api/health` 和 `/api/auth/register`、`/api/auth/login` 之外，其他 API 都要帶 `Authorization: Bearer <token>`。

| Method | Path | 說明 |
|---|---|---|
| GET | `/api/health` | 健康檢查 |
| POST | `/api/auth/register` | 註冊，回傳 token |
| POST | `/api/auth/login` | 登入，回傳 token |
| GET | `/api/auth/me` | 目前登入的使用者 |
| GET | `/api/audit/me?method=POST` | 我的活動紀錄 |
| GET / POST | `/api/assets` | 我的觀察清單、加入商品 |
| GET / DELETE | `/api/assets/{symbol}` | 查詢商品、從觀察清單移除 |
| POST | `/api/assets/{symbol}/refresh` | 重新抓取行情 |
| GET | `/api/assets/{symbol}/prices?period=1y` | 日 K 資料 |
| GET | `/api/analysis/{symbol}?period=1y&benchmark=SPY` | 指標、技術指標與訊號 |
| GET | `/api/analysis/{symbol}/risk?benchmark=&window=63` | 依期間的風險係數與滾動風險 |
| GET | `/api/analysis/{symbol}/rating` | 綜合評價與建議 |
| POST | `/api/portfolio/optimize` | 效率前緣與配置比較，body：`{"symbols":[],"period":"3y","max_weight":0.6}`，symbols 留空則使用目前持倉 |
| POST | `/api/analysis/compare` | 多商品比較 |
| GET | `/api/portfolio` | 投資組合總覽 |
| POST | `/api/portfolio/holdings` | 新增持倉 |
| PATCH / DELETE | `/api/portfolio/holdings/{id}` | 修改或刪除持倉 |
| GET | `/api/market/overview` | 市場概況（指數、利率、產業、重點摘要） |
| GET | `/api/market/news?category=industry&tag=半導體&q=` | 新聞（category 可選 market、industry、symbol） |
| GET | `/api/market/news/tags` | 新聞標籤清單 |
| GET | `/api/market/expectations/{symbol}` | 分析師預期 |
| POST | `/api/market/crawl?symbol=` | 手動觸發爬蟲（背景執行） |
| GET | `/api/market/crawl-runs` | 爬蟲執行紀錄 |

## DevOps 流程

1. **CI**（[.github/workflows/ci.yml](.github/workflows/ci.yml)）：每次 push 或 PR 都會執行。
   - 後端：
     - 程式碼檢查：`ruff check` 與 `ruff format --check`。
     - 遷移檢查：在 PostgreSQL 上執行 `alembic upgrade` 和 `downgrade`，並用 `alembic check` 確認模型和遷移檔一致。
     - 測試：在 PostgreSQL 上跑 pytest。
   - 前端：TypeScript 型別檢查與正式 build。
   - 整合：啟動整個 Compose 系統，再透過 nginx 測試註冊、加入商品、分析、活動紀錄 API，並確認 crawler 容器正在執行。
2. **CD**（[.github/workflows/cd.yml](.github/workflows/cd.yml)）：main 分支 CI 成功後，建置映像並推送到 `ghcr.io/mlb72938/fin-analyzer-*`；推送 `v*` tag 時發佈對應版本。
3. **自動部署到 VM（選用）**
   1. 在 GitHub repo 的 Settings → Actions → Runners 新增 self-hosted runner，並安裝到 VM。
   2. 在 Settings → Variables 新增 `ENABLE_VM_DEPLOY=true`。
   3. 之後每次合併到 main，VM 會自動拉取新映像並重啟。容器啟動時會自動套用資料庫遷移。
4. **Dependabot**：每週檢查相依套件更新。

## Podman

```bash
sudo apt install -y podman podman-compose
podman-compose up -d --build
```
