# 開發者日誌

這份日誌記錄**為什麼這樣做**：設計決策、遇到的事故與修正、部署與資料的狀態。
各版新增了哪些功能看 [CHANGELOG.md](../CHANGELOG.md)（release-please 自動產生，每版附中文說明）；怎麼安裝、部署、使用看 [README.md](../README.md)。

- 最新的在最上面，以日期分段；每段列出當天合併的 PR。
- 每個 PR 在同一個 PR 裡補一筆（見文末[範本](#新增一筆的範本)）。Dependabot 與 release PR 不用寫，有影響時（例如升級造成 CI 失敗）再記。
- 不寫密碼、token、真實 IP 或個人資料。

## 目前狀態（2026-12-09）

| 項目 | 狀態 |
|---|---|
| 正式環境 | 1.5.2，VM 上 11 個容器；main 合併後 CI 通過即自動部署，部署前自動備份 |
| HTTPS | 仍是 Caddy 內部 CA。DuckDNS 正式憑證已支援（#45），要等維運者在 `.env` 設定 `TLS_MODE=duckdns` 等變數後重新部署 |
| 產業指數 | 2 年回補完成：2024-12-09 起 484 個交易日 |
| 籌碼 | TWSE 三大法人與融資融券：最近 60 個交易日完整。TPEx 來源只有最新一天，從 2026-12-04 起逐日累積，無法回補 |
| 投信持股張數 | 元大、統一、群益、富邦、凱基、永豐。12 檔主動式 ETF 都已有兩期以上，主動式動向排行可用。國泰（403）與中信（Imperva 防爬）不支援 |
| 評分預測力 | 每週回測。修正週數計算後，技術面分數 IC：1 個月 0.041（t = 1.20）、3 個月 0.053（t = 1.45），未達顯著，權重維持原設定，頁面標示「僅供參考」 |
| 已知缺口 | 登入失敗不會鎖定、沒有改密碼功能；備份只存在同一台 VM；圖表套件約 520 KB，登入頁也會下載 |

## 開發注意事項

這些都實際踩過，動手前先看一遍。

**環境**
- **開發機就是正式 VM。** `127.0.0.1:5432` 是正式資料庫，`DATABASE_URL` 的預設值會連到它。執行 `alembic` 或 `pytest` 前，一律指向拋棄式的 PostgreSQL：
  ```bash
  docker run -d --name fin-mig-test -e POSTGRES_USER=finapp -e POSTGRES_PASSWORD=test -e POSTGRES_DB=finapp -p 127.0.0.1:5440:5432 postgres:16-alpine
  cd backend && DATABASE_URL=postgresql+psycopg://finapp:test@127.0.0.1:5440/finapp uv run alembic upgrade head
  ```
- **Compose 專案名稱和正式環境一樣**（`fin-analyzer`）。本機測試 compose 一律加 `-p <其他名稱>`，否則會動到正式容器。
- **本機 Node 18 跑不了 Vite 8.4**（需要 Node 20）。前端在容器裡執行：
  ```bash
  docker run --rm --network host -e VITE_API_PROXY=http://localhost:8001 \
    -v "$PWD/frontend:/app" -v fin-ui-node-modules:/app/node_modules node:20-alpine \
    sh -c "cd /app && npm ci && npx vite --port 5174 --strictPort"
  ```
  後端用 demo 行情跑在 8001：`MARKET_DATA_PROVIDER=demo uvicorn app.main:app --port 8001`（`DATABASE_URL` 指向拋棄式資料庫）。
- 型別檢查用 `npx tsc --noEmit`（`tsc -b` 會多產生 `tsconfig.tsbuildinfo`，不要提交）。根目錄的 `package-lock.json` 是誤產生的檔案，不要提交。

**外部資料來源**
- User-Agent 用 `FinAnalyzerBot/0.1 (educational project)`，不偽裝瀏覽器，不繞過防爬機制。
- 同一個主機的請求間隔至少 3 秒；TWSE 指定日期查詢對密集請求很敏感。
- 不對正式環境或外部來源做壓力測試。高壓測試只在本機 demo 模式（`make loadtest`）。

**後端**
- `SessionLocal` 是 `autoflush=False`：同一個交易裡新增資料後又要查詢，先 `db.flush()`，否則會寫入重複主鍵。
- PostgreSQL 的 `SUM(bigint)` 回傳 `Decimal`，和 `float` 運算前先轉型。
- 測試預設用 SQLite，CI 用 PostgreSQL；兩邊都要過。

**部署與設定**
- 設定檔用**目錄**掛載（`deploy/caddy`、`deploy/prometheus`、`deploy/alertmanager`）。單檔掛載在 `git checkout` 換檔後仍指向舊檔（#44）。
- Caddyfile 的 `{$VAR}` 在解析時代入、會出現在設定內容中；秘密值一律用 `{env.VAR}`，執行時才讀取（#45）。
- promtool 規則測試用 1 分鐘取樣間隔；間隔太長會被視為過期（staleness），告警不會觸發。
- 兩個 PR 接連合併時，前一個的 main CI 會被取消，CD 會出現一筆 `skipped`，屬正常；後一個 run 會部署兩者的變更。
- **錯誤訊息**：給使用者看的例外一律經過 `app.errors.describe()`（API 的 502、爬蟲紀錄、資料驗證），不要直接用 `str(exc)`；狀態碼要附中文說明（`status_text()`）。
- **發版**：合併 release PR 前，在 release PR 分支的 `CHANGELOG.md` 該版標題下補一段中文說明（這版對使用者有什麼不同、升級注意），合併後再用 `gh release edit` 把同一段放進 GitHub Release。
  - release-please 只在最上面新增版本，不會覆蓋舊的說明；但 main 有新 commit 時會重新產生 release PR 分支，所以說明要在合併前最後一步補。
  - 說明裡不要有以 `## [`、`### [` 或 `## 數字` 開頭的行：release-please 用這個樣式找插入位置。
  - bot 開的 release PR，CI 會顯示 `action_required`（需要核准才會跑）；內容只有版號與 CHANGELOG，合併後 main 會跑完整 CI。

**前端**
- 每個畫面控制在約 2 個桌機畫面（1400×900）、3 個手機畫面（390 px）內。新區塊放進分頁（`Tabs` + `useTabParam`）或次層切換（`Segmented`），長清單分頁或「顯示更多」（#48）。
- React 19：callback ref 不能回傳值（#39）。

## 設計決策

| 決策 | 原因 | PR |
|---|---|---|
| 台股 ETF 以證交所、櫃買中心、投信的官方資料為準，Yahoo 為輔 | Yahoo 的台股資料有誤（例：009816 規模 7.1 兆，官方約 1,940 億），也缺上櫃代號 | #22 #24 |
| 商品類型由行情 metadata 自動判斷，查無代號回 404，不再建立模擬的「假商品」 | 手選類型錯誤會影響爬蟲、ETF 比較與評分 | #21 |
| 投信持股抓**張數**，拆成主動（經理人）與被動（申贖） | 比例會隨股價變動；張數才看得出經理人實際買賣 | #38 |
| 爬蟲資料驗證：error 不寫入並保留舊資料，warning 寫入並記錄 | 來源偶爾回傳殘缺資料，寧可沿用舊資料 | #38 |
| 評分依產業調整門檻（例：金融業不看負債比） | 同一套門檻對不同產業不公平 | #38 |
| 評分權重只在回測顯著時調整（兩個期間 \|t\| ≥ 2、≥ 26 週、同方向，0.5～1.5 倍），以 ISO 週為單位 | 避免用雜訊調權重；以日為單位會高估樣本數 | #42 #46 |
| 投資組合依使用者的基準幣別換算後再加總 | 原本台幣與美元直接相加 | #42 |
| 部署前先備份，備份失敗就中止部署；CI 做還原演練 | 遷移失敗時要能回到部署前 | #42 |
| 區網內的正式憑證用 DuckDNS DNS-01 | VM 只有內網 IP，Let's Encrypt 無法用 HTTP 驗證 | #45 |
| 長頁面拆分頁，分頁狀態放在網址（`?tab=`） | 重新整理、分享連結都回到同一分頁 | #48 |

## 日誌

### 2026-12-09 — 錯誤訊息補上中文說明
- **做了什麼**：錯誤提示不再只有狀態碼或英文例外。
  - 前端：HTTP/2 沒有 `statusText`，原本後端沒附說明時只會看到「502」。現在依狀態碼顯示中文說明並附上代碼，例如「伺服器暫時無法回應（可能正在更新），請稍後再試（HTTP 502）」；連不上伺服器顯示「無法連線到伺服器」，不再是瀏覽器的「Failed to fetch」。活動紀錄的結果欄改顯示原因（例如「格式錯誤 422」）。
  - 後端：新增 `app/errors.py`。輸入驗證錯誤改成「欄位：原因」（例如「密碼：至少 8 個字元」）；路徑不存在、方法不支援、未預期的 500 都回中文 `detail`，500 不外洩例外內容。
  - 爬蟲與 502：外部來源的例外改寫成中文（「news.google.com 回應 429 請求太頻繁」「DNS 查詢失敗」），系統狀態頁顯示舊紀錄時也會轉換。
- **為什麼**：使用者回報錯誤提示只有編號。正式資料庫裡的爬蟲錯誤多數是 httpx 的英文訊息（`Client error '429 Too Many Requests' for url ...`）與 `[Errno -3] Temporary failure in name resolution`。
- **事故：#53 第一次自動部署失敗。** 映像發佈成功，但 VM 上的 deploy job 登入 GHCR 時回 `denied`，同一時間這台主機也連不上 api.github.com。失敗發生在換版前，正式環境維持原版本、服務沒有中斷；GitHub 恢復後重跑失敗的 job 即部署成功。之後遇到同樣情況：確認 main 最新仍是該 commit，再 `gh run rerun <id> --failed`。

### 2026-12-09 — 1.5.1、CHANGELOG 補上各版說明、強調色
- **1.5.1**：只含開發者日誌（#49），部署後功能沒有變動。
- **CHANGELOG 補上各版說明**：1.0.0～1.5.1 每版加一段中文說明與「升級注意」（遷移編號、`.env` 設定），自動產生的條列保留不動。
- **為什麼**：release-please 只取 commit 標題，一行英文看不出這版對使用者有什麼影響；squash commit 的內文不會進 CHANGELOG。之後每次發版照「開發注意事項 → 部署與設定 → 發版」補上說明。
- **強調色「紫羅蘭」換成「洋紅」**：使用者回報海軍藍和紫羅蘭太接近。實測 OKLab 色差：淺色 12.4、深色只有 9.5，是五個強調色中深色模式最接近的一組。換成洋紅（淺色 `#a21caf`／深色 `#e879f9`）後，和海軍藍的色差拉到 22.6／19.3，和胭脂紅也有 19.1／16.9。淡色底上的文字對比 5.2:1，比原本的海軍藍（4.4:1）還高。
  - 已選紫羅蘭的使用者：設定存在瀏覽器的 `fa_appearance`，載入時把 `violet` 改寫成 `magenta`。CSS 仍保留 `violet` 選擇器，讓 React 載入前的舊設定不會先閃回海軍藍。
  - 圖表色盤沒動：第 1 條線用強調色、第 3 條是紫色 `#8b5cf6`，選海軍藍時兩者色差 12.7，之後若反映圖表難分再調整。

### 2026-12-08 — 建立開發者日誌
- **做了什麼**：新增本文件，從 git 紀錄與 PR 整理 11/17 以來的歷史；PR 範本加上「已更新開發者日誌」檢查項。
- **資料**：產業指數 2 年回補完成；12 檔主動式 ETF 都已有兩期持股。

### 2026-12-07 — 1.4.0、1.5.0
- **#42 大型功能**：投資組合幣別換算、資料庫每日備份與還原、三大法人與融資融券、除權息行事曆、主動式 ETF 動向、評分回測校準、新聞 429 退避與情緒規則改寫、永豐投信持股。遷移 0009。
  - 研究過但不做：國泰回 403、中信有 Imperva 防爬，不繞過；證交所的 ETF 揭露只有單位數與淨值，沒有持股。
- **事故：Prometheus 只載入 10 / 13 條告警規則（#44）。** `DataQualityErrors`、`BackupStale`、`BackupMissing` 從上線起就沒有生效。原因是單檔 bind mount 在 `git checkout` 換檔後仍指向舊檔。改成目錄掛載，部署後自動 reload 並比對規則數量。
- **#45**：DuckDNS DNS-01 正式憑證。Caddy 改用自建映像（官方 2.8.4 + `caddy-dns/duckdns` v0.4.0），部署時在 VM 上建置；未設定時維持內部 CA。
- **#46 介面用語與手機版面**；**修正回測週數**：`ic_stats` 把每個日期當成一週，兩年算出約 283 週（實際約 104 週），t 值因此偏高。修正後技術面分數不再顯著（3 個月 t 從 2.86 降到 1.45），權重回到原設定。
- **#48 長頁面拆分頁**：活動紀錄手機版原本約 23 個畫面，改為伺服器端分頁（`/api/audit/me?offset=`）；市場、ETF、配置、組合、系統、綜合評價都拆成分頁。順帶修正 ETF 比較第一次比較的商品與畫面上選取的不一致。

### 2026-12-06 — 1.3.0
- **#38**：投信持股張數（元大、統一、群益、富邦、凱基）、每日申贖張數、產業調整評分、資料驗證、真實來源契約測試（`live-sources.yml`）、Locust 高壓測試。遷移 0005–0008。
  - 高壓測試（單核心、demo）：10 人 p95 280 ms；25 人約 15 req/s 時 CPU 滿載。過程中發現同時新增同一商品會回 500 的競態，已修正。
- **#39**：投信支援的 ETF 在比較時當場抓完整持股（失敗一小時內不重試）。修正 React 19 升級後 main 的前端 CI 一直失敗（callback ref 回傳值）。
- **事故：自動部署從 11/24 停擺到 12/06（#40）。** `cd.yml` 在 job 層級的 `env` 使用了 `runner` context，整個 workflow 被判定無效，連 release 也失敗；正式環境一直停在 1.2.0。改在步驟中設定 `DOCKER_CONFIG`，並在 CI 加上 actionlint。

### 2026-11-24 — 1.2.0
- **#21**：商品類型自動判斷。正式資料庫中 0050、QQQ、BTC-USD 等都被記成股票；查無代號時還會建立模擬的假商品。遷移 0003 刪除未被使用的假商品（41 → 28 檔，先在資料庫副本驗證）。
- **#22 → #24**：台股 ETF 官方資料（TWSE OpenAPI、MIS、ETF e添富）。#22 疊在 #21 的分支上，#21 先合併後 #22 被併進舊分支，變更沒有進 main，改開 #24 重送。教訓：疊加的 PR 要等底下的合併、base 改回 main 後再合併。
- **#25**：Actions runner 舊版本被 GitHub 拒絕註冊，CD 的 deploy job 一直排隊。安裝腳本改抓最新版。
- **事故（#26）**：
  - runner 和手動部署是同一個使用者，`docker/login-action` 結束時登出 GHCR，讓同時進行的手動部署拉不到映像 → runner 改用獨立的 `DOCKER_CONFIG`。
  - runner 上線前排隊的舊 run 部署了舊版映像到已遷移的資料庫，被冒煙測試擋下並回滾 → `workflow_run` 觸發的部署只在 commit 仍是 main 最新時執行。
  - CD 與手動部署沒有互斥 → `deploy.sh` 加 `flock`。

### 2026-11-23 — 1.1.0、1.1.1
- **fbc8b43**：HTTPS（Caddy）、Prometheus／Alertmanager／Grafana 監控、自動部署、ETF 比較、主題、release-please。
- **#14 VM 部署起不來**：
  - Alpine 的 `wget localhost` 解析成 `::1`，nginx 只聽 IPv4，健康檢查永遠失敗，Caddy 因此不啟動。
  - 以 IP 連線時用戶端不送 SNI，Caddy 回 TLS internal error → 由 `SITE_ADDRESS` 推出 `default_sni`。
  - `docker compose up --wait` 遇到沒有健康檢查的服務會失敗，讓每次 CD 都回滾 → crawler 加上資料庫連線檢查。
- **#16**：curl 把網址中的 `{}` 當成 glob，PromQL 要 URL 編碼。
- **#17**：`deploy.sh` 在 `if up ...` 中呼叫時 bash 停用 `set -e`，拉映像失敗卻記錄成功 → 每一步明確 `return`。
- Dependabot 主要升級：TypeScript 7、recharts 3、react-router 7、Node 26、Python 3.15。

### 2026-11-17 ～ 11-19 — 1.0.0
- 11/17 建立專案與 README。
- 11/19 1.0.0：觀察清單、比較分析、技術分析、投資組合、新聞爬蟲、帳號與活動紀錄、Docker Compose 與 CI/CD。同一天加上綜合評價、多期間風險係數、效率前緣與資產配置、轉場動畫。
- 修正合併衝突弄壞的 lock 檔，固定 uv 版本。

## 新增一筆的範本

在「日誌」最上面加一段（同一天有多個 PR 就加在同一段）：

```markdown
### YYYY-MM-DD — 簡短標題
- **#PR 做了什麼**：一兩句話。
- **為什麼**：要解決的問題或背後的決策（換掉了什麼、為什麼不用其他做法）。
- **事故／發現**：出了什麼問題、原因、怎麼修、之後怎麼避免。（沒有就省略）
- **部署與資料**：遷移編號、回補進度、需要手動做的事。（沒有就省略）
```

影響長期做法的決策，同時加到「設計決策」表；踩到的坑加到「開發注意事項」；「目前狀態」有變動就更新日期與內容。
