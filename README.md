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

### 觀察清單與商品類型
- **只需輸入代號**：類型由資料來源判斷（yfinance 行情 metadata 的 `instrumentType`，不需額外請求），再輔以代號規則：`^` 指數、`-USD` 加密貨幣、`=X` 匯率、`=F` 期貨、台股 `00` 開頭為 ETF。
  - 類型：股票、ETF、加密貨幣、基金、指數、匯率、期貨。台股 ETF 另有子類型（槓桿 L、反向 R、債券 B、主動式 A、期貨／商品 U）。
  - 下拉選單的類型只在判斷不出來時採用（例如 demo 模式）；選錯不會影響結果，畫面會提示實際判定的類型。
- **台股代號自動補全**：只輸入 `2330`、`00679B` 時，依序嘗試上市 `.TW` 與上櫃 `.TWO`。
- **查無代號直接拒絕**，並附上建議代號（例如 `APPL` → `AAPL`），不會再用模擬資料建立假商品。
- **類型會自動修正**：每次更新行情都會依資料來源重新判斷；爬蟲每輪也會處理類型尚未確認的商品。
- **資料來源暫時無法連線時沿用快取**：已快取的行情與 ETF 成分股不會被模擬資料覆蓋。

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
- **七個面向**：趨勢、動能、相對強弱（對台股加權或 S&P 500 的超額報酬）、風險、估值（分析師目標價與評等）、基本面品質（ROE、淨利率、成長率、負債、自由現金流）、新聞情緒。
  - 每個面向換算成 0–100 分後加權。缺資料的面向自動排除並重新分配權重，不會用模擬資料填補。
- **評價信心**：依資料完整度與各面向的一致程度，分為高、中、低。
- **依投資期間的建議**：短線、中期、長期各自使用不同權重。
- **投資屬性適合度**：依使用者設定的保守、穩健、積極型，比對商品的 RR 等級，並給出建議部位上限。
- **情境分析**：1 月、3 月、1 年的 ±1σ 價格區間，以及全部歷史中同長度期間的上漲機率與報酬中位數。
- **進出場檢查清單**：6 項進場條件、4 項出場或減碼警訊。
- **評分走勢**：近一年每週重算的技術面分數，搭配股價走勢。
- **交易計畫參考**：ATR 停損價、1% 風險法則下的部位上限、支撐與壓力、分析師目標價。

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

### ETF 成分股與比較（「ETF 比較」頁）
- **自動抓取**：前十大持股、產業配置、資產類別、內扣費用、規模、周轉率（yfinance）。觀察清單中的 ETF 每天由爬蟲更新。
- **比較 2–5 檔 ETF**：持股重疊度矩陣、成分股對照表、產業配置圖、累積績效與風險報酬，並自動給出結論（重疊過高、費用差異、集中度）。
- **持股查詢**：查一檔股票被哪些 ETF 持有，以及權重。
- **穿透分析**（投資組合頁）：把 ETF 拆成成分股，與直接持股合併，算出實際曝險與重複持有。
- **台股 ETF 官方資料**（臺灣證券交易所，上市與上櫃皆有，爬蟲每 6 小時更新）：

  | 來源 | 內容 |
  |---|---|
  | TWSE OpenAPI `t187ap47_L` | 基金類型、追蹤指數、成立與上市日、經理人、是否含國外成分 |
  | ETF e添富 | 發行投信、受益人數 |
  | MIS `all_etf.txt` | 已發行單位數、淨值、預估淨值、折溢價（規模 = 單位數 × 淨值） |
  | ETF 分配收益 | 近 12 次配息的除息日、發放日、金額；計算近 12 個月殖利率 |

  - 台股 ETF 的名稱、發行投信、規模以官方資料為準；觀察清單的子類型也會以官方「基金類型」補上。
  - 債券 ETF 等 Yahoo 沒有成分股的台股 ETF，仍可查詢與比較（重疊度以 0 計並提示）。
  - 只輸入代號（例如 `00679B`）即可，會自動對應到上市 `.TW` 或上櫃 `.TWO`。
- **資料限制**：Yahoo 只提供前十大持股，重疊度與穿透分析都以此為準，畫面上有標示；TWSE / TPEx 不公布 ETF 成分股。

### 外觀
- **主題**：跟隨系統、淺色、深色三種模式，可選 5 種強調色。切換時顏色平滑過渡，載入前就套用，不會閃白。
- **漲跌色**：紅漲綠跌（台股）或綠漲紅跌（美股）。
- **版面**：左側導覽列可收合；手機上改成側滑選單。
- **新版本提示**：部署新版本後，頁面會提示重新整理。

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

主要資料表：`users`、`watchlist_items`、`assets`、`price_bars`、`holdings`、`audit_logs`、`news_articles`、`market_indicators`、`analyst_snapshots`、`etf_profiles`、`tw_etf_info`、`crawl_runs`。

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

## 部署與維運（Ubuntu VM）

### 服務組成

| 服務 | 作用 | 對外 |
|---|---|---|
| caddy | HTTPS 入口，自動簽發與續期憑證，HTTP 轉 HTTPS，加上安全標頭 | 80 / 443 |
| frontend | nginx：React 靜態檔與 `/api` 代理 | 僅 127.0.0.1:8080 |
| backend | FastAPI，啟動時自動套用 Alembic 遷移；提供 `/metrics` | 僅 127.0.0.1:8000 |
| crawler | 爬蟲排程（新聞、市場概況、ETF 成分股） | — |
| db | PostgreSQL 16 | 僅 127.0.0.1:5432 |
| prometheus / alertmanager / grafana / node-exporter / postgres-exporter | 監控與告警（`monitoring` profile） | Grafana 經 Caddy 的 `/grafana/` |

### 1. 初次設定（一次）

```bash
git clone https://github.com/mlb72938/Project.git ~/Project && cd ~/Project
./scripts/setup-vm.sh        # 安裝 Docker、開防火牆 22/80/443，建立 /opt/finanalyzer，產生含隨機密碼的 .env
# 重新登入讓 docker 群組生效
cd /opt/finanalyzer && make up
```

- 正式環境在 `/opt/finanalyzer`；平常開發在 `~/Project`，用 `make backend-dev` 和 `make frontend-dev`。開發用的 DB 是獨立的 compose 專案，埠號 5433，不會和正式環境衝突。
- 瀏覽 `.env` 中的 `PUBLIC_URL`，例如 `https://192.168.56.10`。
- Grafana 在 `PUBLIC_URL/grafana/`，帳號 `admin`，密碼在 `.env` 的 `GRAFANA_ADMIN_PASSWORD`。

### 2. HTTPS

| 情境 | `.env` 設定 | 憑證 |
|---|---|---|
| 區網或 VM IP（預設） | `PUBLIC_URL=https://<VM IP>`，`TLS_MODE=internal` | Caddy 內建 CA 簽發。執行 `make trust-ca` 取得 `caddy-root.crt`，匯入電腦的「受信任的根憑證」後，瀏覽器就不會警告 |
| 公開網域 | `PUBLIC_URL=https://fin.example.com`，`TLS_MODE=you@example.com` | 自動向 Let's Encrypt 申請並續期（需要 80 與 443 對外可達） |

### 3. 自動部署到 VM

1. GitHub repo → Settings → Actions → Runners → **New self-hosted runner**，複製 token。
2. 在 VM 上安裝 runner：`./scripts/install-runner.sh <token>`。它會以系統服務執行，並帶有 `finanalyzer` 標籤。
3. repo → Settings → Secrets and variables → Actions → **Variables** 新增：
   - `ENABLE_VM_DEPLOY=true`
   - `PUBLIC_URL=https://<VM IP>`
   - 選填 `DEPLOY_DIR`，預設 `/opt/finanalyzer`
   - 選填 `DEPLOY_MODE=release`：只部署正式版。預設是每次 main 成功都部署。
4. 之後每次推送到 main：CI 通過 → 建置映像 → runner 在 VM 執行 `scripts/deploy.sh`。
   - 部署流程：拉新映像 → 啟動並等健康檢查 → 經 HTTPS 做冒煙測試。
   - **任何一步失敗都會自動回滾到上一個版本**。
   - 部署紀錄在 GitHub 的 Environments → production。
5. 手動回滾：Actions → CD → Run workflow，填入要部署的映像標籤（例如 `1.1.0`）；或在 VM 執行 `make rollback`。

### 4. 監控與告警

- **指標來源**：
  - 後端 `/metrics`：每條路由的請求數、延遲分布、5xx，以及爬蟲距上次成功的時間、失敗次數、使用者數、DB 狀態。
  - Caddy、主機（CPU、記憶體、磁碟）、PostgreSQL。
- **Grafana**：自動載入「FinAnalyzer 服務監控」儀表板，共 23 個面板。
- **10 條告警規則**（[deploy/prometheus/alerts.yml](deploy/prometheus/alerts.yml)）：
  - 可用性：後端停止、其他監控目標斷線、資料庫斷線
  - API：5xx 比例 > 5%、p95 延遲 > 2 秒
  - 爬蟲：超過 3 小時沒有成功、24 小時內失敗 ≥ 6 次
  - 主機：CPU > 90%、記憶體 < 10%、磁碟 < 10%
- **告警規則測試**：規則附有 promtool 單元測試（[alerts.test.yml](deploy/prometheus/alerts.test.yml)），CI 每次都會跑。
- **告警流向**：Alertmanager → 後端 `/api/ops/alerts`（Bearer token 驗證）→ 存入資料庫，顯示在「系統狀態」頁。
  - 在 `.env` 設定 `ALERT_DISCORD_WEBHOOK`，或 `ALERT_TELEGRAM_TOKEN` 加 `ALERT_TELEGRAM_CHAT_ID`，就會同步推播。

### 5. 版本號

- **唯一來源**：`version.txt`，由 [release-please](https://github.com/googleapis/release-please) 依 commit 訊息自動維護。
  - `fix: ...` → 修訂號 +1（1.0.0 → 1.0.1）
  - `feat: ...` → 次版號 +1（1.0.0 → 1.1.0）
  - `feat!: ...` 或內文有 `BREAKING CHANGE:` → 主版號 +1
- **流程**：main 有新 commit 時，自動開或更新「Release PR」，內含版本號與 CHANGELOG。合併後會建立 `vX.Y.Z` 標籤和 GitHub Release，並建置映像（標籤 `X.Y.Z` 與 `latest`）、部署。
- **開發版號**：還沒正式發佈的 main 版本顯示為 `X.Y.Z+<短 SHA>`。
- **版本查詢**：版本會寫進映像，可從 `/api/version`、頁面右上角和 Grafana 的 `finapp_build_info` 查到。
- **需要的 repo 設定**：Settings → Actions → General → 勾選「Allow GitHub Actions to create and approve pull requests」。

### 常用指令

```bash
make help          # 列出所有指令
make status        # 服務狀態與部署版本
make logs          # 所有服務日誌（make crawler-logs 只看爬蟲）
make deploy TAG=1.2.0
make rollback
make smoke         # 經 HTTPS 冒煙測試
make check-infra   # 用官方映像驗證 compose、Caddy、Prometheus、Alertmanager 設定
make test / make lint
```

> **從舊版本升級**：如果 VM 上已有舊版資料庫，新版容器啟動時會自動執行遷移 0002，新增資料表和欄位，資料保留。

## API 一覽

除了 `/api/health` 和 `/api/auth/register`、`/api/auth/login` 之外，其他 API 都要帶 `Authorization: Bearer <token>`。

| Method | Path | 說明 |
|---|---|---|
| GET | `/api/health` | 健康檢查 |
| POST | `/api/auth/register` | 註冊，回傳 token |
| POST | `/api/auth/login` | 登入，回傳 token |
| GET | `/api/auth/me` | 目前登入的使用者 |
| GET | `/api/audit/me?method=POST` | 我的活動紀錄 |
| GET / POST | `/api/assets` | 我的觀察清單、加入商品（body：`{"symbol":"0050"}`，`asset_type` 選填；查無代號回 404 並附建議代號） |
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
| PATCH | `/api/auth/me` | 更新 Email、投資屬性（`risk_profile`） |
| GET | `/api/etf/{symbol}` | ETF 成分股、產業、費用率 |
| POST | `/api/etf/compare` | 比較 2–5 檔 ETF（重疊度、成分股、產業、績效） |
| GET | `/api/etf/holders/{stock}` | 哪些 ETF 持有某檔股票 |
| GET | `/api/portfolio/lookthrough` | 持倉穿透分析 |
| GET | `/api/version` | 版本（公開） |
| GET | `/api/ops/status` | 系統狀態、爬蟲、觸發中告警 |
| GET / POST | `/api/ops/alerts` | 告警紀錄 / Alertmanager webhook |

## DevOps 流程

| 工作流程 | 觸發 | 內容 |
|---|---|---|
| [ci.yml](.github/workflows/ci.yml) | push、PR | 後端 ruff、Alembic 檢查、pytest on PostgreSQL；前端 tsc 與 build；**infra**：compose、promtool（設定與告警規則測試）、amtool、caddy validate、Grafana JSON、shellcheck；**整套系統冒煙測試**：經 HTTPS 註冊與分析、Prometheus 有抓到後端、送出測試告警並確認後端有收到、Grafana 可用 |
| [cd.yml](.github/workflows/cd.yml) | CI 成功、正式版發佈、手動 | 建置並推送映像到 GHCR（`sha-*`、`main`、`X.Y.Z`、`latest`），再由 self-hosted runner 部署到 VM（含冒煙測試與自動回滾） |
| [release.yml](.github/workflows/release.yml) | push main | release-please 自動維護版本號、CHANGELOG、Release PR；發佈時呼叫 CD |
| Dependabot | 每週 | Python、npm、Docker、Actions 相依套件更新 |

## Podman

```bash
sudo apt install -y podman podman-compose
podman-compose up -d --build
```
