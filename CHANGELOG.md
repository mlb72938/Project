# Changelog

本檔由 [release-please](https://github.com/googleapis/release-please) 依 Conventional Commits 自動產生，新版本加在最上面，不會覆蓋舊內容。

- 每版標題下的說明段落是發版時手寫補上的：這版對使用者有什麼不同、升級時要注意什麼。
- 說明下方的分類條列取自 commit 訊息，請勿手動修改。
- 背後的設計決策與事故經過見 [docs/DEVLOG.md](docs/DEVLOG.md)。

## [1.12.2](https://github.com/mlb72938/Project/compare/v1.12.1...v1.12.2) (2026-12-31)

這一版讓綜合評價算錯時會被發現，並定期清除舊的爬蟲執行紀錄，畫面與功能沒有變化。

- **綜合評價的自動檢查**：每次算完都確認總分與各面向分數在 0～100、權重合計為 1。不通過代表程式有錯，會記在「系統狀態」頁的資料品質紀錄並觸發 `DataQualityErrors` 告警；評價照常顯示。
- **爬蟲執行紀錄保留 30 天**：以前不會清除。現在每輪爬蟲結束時刪掉 30 天前的紀錄，但每個工作最後一筆與最後一次成功的紀錄一律保留，排程與「多久沒成功」的告警不受影響。

**升級注意**：沒有資料庫遷移，也不需要修改 `.env`。升級後第一輪爬蟲會一次刪掉較多舊紀錄（正式環境是 6,005 筆），之後每天刪掉的量約等於新增的量。


### 錯誤修正

* validate ratings in the API and purge old crawl runs ([#117](https://github.com/mlb72938/Project/issues/117)) ([736b53c](https://github.com/mlb72938/Project/commit/736b53c2d97a7c477ba9ba844000d3578e1a7095))

## [1.12.1](https://github.com/mlb72938/Project/compare/v1.12.0...v1.12.1) (2026-12-29)

這一版把前後端的相依套件更新到最新版，介面與功能沒有變化。

- **相依套件更新**：
  - 後端：fastapi 0.170、uvicorn 0.58、numpy 2.6、psycopg 3.3.11、yfinance 1.9、prometheus-client 0.27，以及其他間接相依的套件。
  - 前端：vite 8.4.6、TypeScript 7.1、react-router-dom 7.18.8。
  - 換成 yfinance 1.9 之後，行情與市場概況照常更新。
- **修正會過期的測試**：一個爬蟲測試把新聞日期寫死，超過 30 天的保留期限後就失敗，讓所有套件更新的 PR 都卡住。已改成相對日期，只影響開發流程。

**升級注意**：沒有資料庫遷移，也不需要修改 `.env`。後端與前端映像會重新建置，部署方式不變。


### 建置

* **deps-dev:** Bump @types/react from 19.3.3 to 19.3.4 in /frontend ([#106](https://github.com/mlb72938/Project/issues/106)) ([aebab90](https://github.com/mlb72938/Project/commit/aebab9043ddc25fc64010d482bd3f090a68f3bbb))
* **deps-dev:** Bump ruff from 0.17.7 to 0.17.8 in /backend ([#113](https://github.com/mlb72938/Project/issues/113)) ([4c14a86](https://github.com/mlb72938/Project/commit/4c14a861465ae30d0b1fbdfba867d9bd0df6b49c))
* **deps-dev:** Bump typescript from 7.0.2 to 7.1.2 in /frontend ([#109](https://github.com/mlb72938/Project/issues/109)) ([45772a9](https://github.com/mlb72938/Project/commit/45772a9ac3bef8b875ec54815ffcfe1b95ca6640))
* **deps-dev:** Bump vite from 8.4.2 to 8.4.6 in /frontend ([#107](https://github.com/mlb72938/Project/issues/107)) ([763395b](https://github.com/mlb72938/Project/commit/763395b014869dc065a5a5291c6b97b36d75468e))
* **deps:** Bump fastapi from 0.167.0 to 0.168.5 in /backend ([#112](https://github.com/mlb72938/Project/issues/112)) ([e8d9db5](https://github.com/mlb72938/Project/commit/e8d9db560f82a827d90b5a100722c6c74f819280))
* **deps:** Bump prometheus-client from 0.26.0 to 0.27.0 in /backend ([#110](https://github.com/mlb72938/Project/issues/110)) ([127309c](https://github.com/mlb72938/Project/commit/127309c4a88994a38e9af910fcfc49be780b5534))
* **deps:** Bump react-router-dom from 7.18.7 to 7.18.8 in /frontend ([#111](https://github.com/mlb72938/Project/issues/111)) ([acd2947](https://github.com/mlb72938/Project/commit/acd2947e3aec8671d2218323c7aa4231a2490234))
* **deps:** Bump yfinance from 1.8.0 to 1.9.0 in /backend ([#108](https://github.com/mlb72938/Project/issues/108)) ([b276af5](https://github.com/mlb72938/Project/commit/b276af568500c3e09ec0a57ef684cb7a4c0cea4f))
* **deps:** update all locked backend packages and the Vite React plugin ([#116](https://github.com/mlb72938/Project/issues/116)) ([fcf49fa](https://github.com/mlb72938/Project/commit/fcf49facafac275fa6e6e507bb6bbf22ddb9b7fa))

## [1.12.0](https://github.com/mlb72938/Project/compare/v1.11.0...v1.12.0) (2026-12-15)

這一版讓每日資料庫備份可以另外加密保存到 GitHub 私人倉庫，VM 整台壞掉時也能抓回來還原。

- **資料庫備份可另存到 GitHub 私人倉庫（選用）**：設定後每天自動上傳，只保留最近 7 份。
  - 上傳前用你設定的密碼加密（AES-256），沒有密碼的人看不到內容；也會先解密比對一次，確認檔案能用。
  - 只能用私人倉庫，設定時會檢查。上傳用的金鑰只能存取這一個倉庫。
  - 需要時執行 `make fetch-backup` 下載並解密，再用 `make restore` 還原；在新機器上也可以這樣做。
  - GitHub 上的備份超過 30 小時沒有更新時，會發出告警。
- **新增 CLAUDE.md**：給 Claude Code 的專案說明，包括安全規則、常用指令與慣例。不影響任何功能。

**升級注意**：沒有資料庫遷移，也不需要修改 `.env`。

- GitHub 備份預設不啟用。要啟用時，先建立私人倉庫，再在部署目錄執行 `make setup-github-backup`，並輸入加密密碼（至少 16 個字元）。步驟見 README 的「資料庫備份與還原」。
- **加密密碼請另外保存在 VM 以外的地方**，例如密碼管理器。密碼遺失後備份無法解開，系統也無法找回。
- 告警規則增加 1 條，共 14 條。


### 新功能

* optional encrypted database backups on a private GitHub repository ([#101](https://github.com/mlb72938/Project/issues/101)) ([c29041e](https://github.com/mlb72938/Project/commit/c29041ea36d54d5e3dd437555211267ed35cca29))


### 文件

* add CLAUDE.md with safety rules, commands and conventions ([#103](https://github.com/mlb72938/Project/issues/103)) ([303231b](https://github.com/mlb72938/Project/commit/303231bc55d47fb5b091005013f1628897c86634))

## [1.11.0](https://github.com/mlb72938/Project/compare/v1.10.1...v1.11.0) (2026-12-14)

這一版讓同一個市場的商品改用每日報酬計算相關性，並升級 HTTPS 伺服器與監控元件。

- **相關性依市場選擇算法**：比較分析與資產配置的標題會標示目前用的是「日報酬」或「週報酬」。
  - 所選商品全部是台股，或全部是美股（都含 ETF 與指數）：改用每日報酬。
  - 其他組合，例如台股加美股、含加密貨幣或期貨：維持 5 個交易日的報酬，因為收盤時間不同，用每日報酬會低估相關性。
  - 數字會小幅改變：近 1 年的相關係數平均差 0.05，變化最大的是 00679B 與 2412（0.29 → 0.10）。
  - 投資組合的波動、夏普值與最佳化權重用同一個算法，只持有單一市場時也會小幅改變。
- **HTTPS 伺服器 Caddy 2.8 → 2.11**：DuckDNS 外掛同時升級到 0.5.0。內建 CA 的根憑證不變，已信任的裝置不必重新匯入。
- **監控元件升級**：Prometheus 3.17、Grafana 13.4、Alertmanager 0.35、node-exporter 1.13、postgres-exporter 0.21。原有的監控資料、告警規則與儀表板都沿用。

**升級注意**：沒有資料庫遷移，也不需要修改 `.env`。

- 升級後第一次部署會重新建置 Caddy 映像，約需 3～5 分鐘。
- Grafana 13 會轉換既有的資料庫，之後無法直接退回 11。升級前請先備份 `grafana_data` 磁碟區。
- 部署失敗時的自動退回只包含前後端，不包含 Caddy 與監控元件。
- 使用 DuckDNS 正式憑證（`TLS_MODE=duckdns`）時請留意：新版只用模擬的 DuckDNS 與測試用憑證伺服器驗證過，尚未用真的帳號測試。


### 新功能

* daily-return correlation when all assets trade in one market ([#100](https://github.com/mlb72938/Project/issues/100)) ([5d5282f](https://github.com/mlb72938/Project/commit/5d5282f81a798b67afebf456e7071daf995b549c))


### 建置

* Caddy 2.11.9 with the DuckDNS module v0.5.0 ([#99](https://github.com/mlb72938/Project/issues/99)) ([ada79fd](https://github.com/mlb72938/Project/commit/ada79fd3285d69097e31122c4b008d673cec80bb))
* **deps:** Bump actions/checkout from 4 to 7 ([#91](https://github.com/mlb72938/Project/issues/91)) ([8388671](https://github.com/mlb72938/Project/commit/83886710650b1d5ad31b9a42d395c54e14f99316))
* **deps:** Bump grafana/grafana from 11.3.0 to 13.4.0 ([#93](https://github.com/mlb72938/Project/issues/93)) ([489dc35](https://github.com/mlb72938/Project/commit/489dc3533a7627d6651a029eadf4da4fab75e677))
* **deps:** Bump prom/prometheus from v2.55.1 to v3.17.0 ([#95](https://github.com/mlb72938/Project/issues/95)) ([a98c516](https://github.com/mlb72938/Project/commit/a98c516e4eb043fcbfcaa653f57a0f5e93919da1))
* **deps:** Bump the monitoring group with 3 updates ([#92](https://github.com/mlb72938/Project/issues/92)) ([1d5991e](https://github.com/mlb72938/Project/commit/1d5991e2a178c2339e0ffc3202475ae60230c0ea))

## [1.10.1](https://github.com/mlb72938/Project/compare/v1.10.0...v1.10.1) (2026-12-14)

這一版修正 ETF 申贖盤中顯示前一天數字的問題，減少重複的資料警告，並更新相依套件。

- **ETF 申贖不再把前一天的數字當成今天的**：盤中官方資料的日期已經換成今天，部分 ETF 的單位數與增減卻還是前一個交易日的內容，申贖排行與 ETF 卡片會照樣顯示。例如 0050 在 12-14 中午顯示淨申購 10.9 萬張，收盤後的正確數字是 3.05 萬張。
  - 現在 17:30 前內容和前一天完全相同時先不記錄，收盤後再更新。
- **資料警告變少**：系統狀態頁的「官方增減與單位數差額不符」以前每天有 15～20 檔，大多是正常情形。
  - 海外、債券與槓桿 ETF 的增減晚一天公布，不再警告。
  - 內容相同的警告，24 小時內只記一次。
- **資產配置的錯誤說明**：選到價格完全沒有變動的商品時，會列出是哪幾檔並請你移除。以前只顯示英文的「Singular matrix」。
- **活動紀錄頁**：快速切換篩選或換頁時，不再顯示較晚回來的舊結果。
- **自動檢查更新**：Dependabot 的範圍加入 Caddy 與監控元件的映像。PostgreSQL 除外，因為主要版本升級要先搬移資料。
- **相依套件**：後端 FastAPI 0.167.0、ruff 0.17.7，前端 Vite 8.4.2。

**升級注意**：沒有資料庫遷移，也不需要修改 `.env`。Caddy 映像改了名稱，升級後第一次部署會重新建置，約多 3 分鐘；Caddy 的版本沒有改變（2.8.4）。


### 錯誤修正

* noisy ETF flow warnings, stale intraday flows, optimizer error, image updates ([#88](https://github.com/mlb72938/Project/issues/88)) ([8c2271b](https://github.com/mlb72938/Project/commit/8c2271bd00834bd8b4d8dcc196d0b3086ddc4d09))


### 建置

* **deps-dev:** Bump ruff from 0.17.6 to 0.17.7 in /backend ([#97](https://github.com/mlb72938/Project/issues/97)) ([8215b47](https://github.com/mlb72938/Project/commit/8215b471485853156208ed02a394a30c8d5e514a))
* **deps-dev:** Bump vite from 8.4.1 to 8.4.2 in /frontend ([#94](https://github.com/mlb72938/Project/issues/94)) ([2fcc3e3](https://github.com/mlb72938/Project/commit/2fcc3e3371b29da1955efcce08fd462fb77bd832))
* **deps:** Bump fastapi from 0.165.2 to 0.167.0 in /backend ([#96](https://github.com/mlb72938/Project/issues/96)) ([d81d685](https://github.com/mlb72938/Project/commit/d81d685f11159d622e99e2f7274187266dfa8db0))

## [1.10.0](https://github.com/mlb72938/Project/compare/v1.9.0...v1.10.0) (2026-12-14)

這一版重新整理各頁的分頁、補齊美國國債的天期，並修正產業新聞漏抓與警告不會消失的問題。

- **分頁依內容重新分組**：上方分頁是主題，同一主題的不同資料用下面一排按鈕切換。
  - 市場概況從 6 個分頁減為 4 個：總覽、美國市場、台股市場、新聞。
  - 個股頁上方的指標從 10 張減為 6 張，Sortino、Calmar、日 VaR、Beta 與「Beta 基準」輸入框移到「風險分析」。
  - ETF 比較改為費用與績效、持股比較、申贖與張數、持股動向；資產配置的診斷移到「權重與建議」。
  - 市場總覽、ETF 與資產配置的表格，右側欄位不再被切掉。
- **美國國債補齊 14 個天期**：從 1 個月到 30 年，在「美國市場」分頁。以前只有 3 個月、5、10、30 年。
  - 資料改用美國財政部每個交易日公布的收盤殖利率，沒有盤中變化。
  - **3 個月殖利率與 10Y−3M 利差的數字會改變**：以前用的是國庫券貼現率，會偏低。以 12-11 為例，3 個月從 4.25% 變成 4.37%，利差從 0.64 變成 0.51。
  - 利率的變動改用基點表示，例如 4.93 → 4.88 顯示 −5 bp，以前是 −1.01%。
- **產業新聞不再漏抓**：
  - 抓到一半被 Google News 限流時，會標為「部分完成」並列出漏掉的主題，下一輪先補抓。以前會記成成功，2 小時後才再試。
  - 處理來源回傳的全部文章，以前只看前 30 筆，較新的文章可能漏掉。
  - 同主題 7 天內的相同標題只留一則，也不再收錄只有網站名稱的標題。
- **警告恢復後會從系統狀態頁消失**：部署時漏掉「已恢復」通知的警告，以前會一直顯示。

**升級注意**：沒有資料庫遷移，也不需要修改 `.env`。升級後第一次更新產業新聞時，會一次多出約 100 則，這是補上以前漏掉的文章。`/api/market/overview` 的利率項目有兩個改變：代號從 `^TNX` 等改為 `UST10Y` 等，`change_*` 從漲跌幅改為百分點差額；有自行串接 API 時需要調整。市場概況與 ETF 比較的舊網址會自動轉到新位置。


### 新功能

* all 14 US Treasury maturities, with changes in basis points ([#86](https://github.com/mlb72938/Project/issues/86)) ([536eed7](https://github.com/mlb72938/Project/commit/536eed7881d348f2ccfd1b327f2510b22744db81))
* regroup page tabs by topic ([#87](https://github.com/mlb72938/Project/issues/87)) ([01d32a7](https://github.com/mlb72938/Project/commit/01d32a744388c12987de5cc08a4de3b742870ac4))


### 錯誤修正

* industry news skipped topics, missed newer articles and stored repeats ([#83](https://github.com/mlb72938/Project/issues/83)) ([d4bf525](https://github.com/mlb72938/Project/commit/d4bf52576a28a9a0cedeafce1c87471f09a34dbf))
* resolved alerts stayed on the system status page ([#85](https://github.com/mlb72938/Project/issues/85)) ([fe247d1](https://github.com/mlb72938/Project/commit/fe247d109c2bac1074bc8fb6ceb4d38fdfc36f80))

## [1.9.0](https://github.com/mlb72938/Project/compare/v1.8.4...v1.9.0) (2026-12-14)

這一版讓個股頁「風險分析」的圖表和表格跟著頁面上方的設定切換，資產配置頁也能看到相關係數。

- **風險走勢圖跟著期間切換**：個股頁上方的期間按鈕現在也會改變滾動波動、滾動夏普、滾動 Beta 與回撤圖的時間範圍，最長 5 年。以前固定顯示最近 3 年，選什麼期間都一樣。
- **「Beta 基準」也套用到風險分析**：輸入其他代號後，風險表格與滾動 Beta 圖會一起改用該基準。以前只有上方的指標卡會變。
  - 查不到代號時會顯示錯誤，並維持原本的基準。
  - Beta 用單日報酬計算。台股對 SPY 這類交易時間不重疊的組合，數字會偏低，適合參考，不適合和對加權指數的 Beta 直接比較。
- **資產配置頁新增「相關係數」分頁**：列出所選商品兩兩之間的相關係數。越接近 1 代表漲跌越同步，分散效果越小。
  - 以 5 個交易日的報酬計算，和比較頁相同；但價格會先換算成同一種貨幣，所以兩頁的數字可能略有不同。

**升級注意**：沒有資料庫遷移，也不需要修改 `.env`。指標與評分的算法沒有改變。


### 新功能

* correlation table on the allocation page; risk tab follows the page controls ([#81](https://github.com/mlb72938/Project/issues/81)) ([54408bc](https://github.com/mlb72938/Project/commit/54408bc3c474c9d92a5d7c977f793c1496beb5be))

## [1.8.4](https://github.com/mlb72938/Project/compare/v1.8.3...v1.8.4) (2026-12-13)

這一版修正個股頁「風險分析」的 Beta：圖表不再出現大段空白，部分商品的 Beta 數字也會改變。

- **滾動 Beta 圖不再中斷**：商品和基準的休市日不同時，以前只要有一天對不上，之後 63 個交易日都算不出 Beta。例如布蘭特原油（BZ=F）在美股休市日照常交易，圖上 756 天少了 177 天；比特幣、日經、韓股幾乎整段空白，台股則從 10-23 起空白。
  - 現在只用兩邊都有交易的日子計算，只有一邊交易時，漲跌會併入下一個共同交易日。
  - 只有商品交易的那一天不會顯示 Beta，線會直接連過去。
- **風險表格的 Beta 與「與基準相關」更準確**：休市日和基準不同的商品會改變，以近 1 年對 S&P 500 為例，日經 0.47 → 0.59、比特幣 1.05 → 1.23、韓股 0.61 → 0.63。台股與原油幾乎不變。
  - 比特幣週末也有交易，所以圖上「63 個共同交易日」大約是 3 個月，以前是 2 個月。
- **台股休市日的假行情**：2026-10-23 休市，Yahoo 卻提供了沿用前一天收盤價、成交量 0 的行情。現在會依證交所的休市紀錄去掉。

**升級注意**：沒有資料庫遷移，也不需要修改 `.env`。綜合評分沒有用到 Beta，不受影響。已存的假行情會在各檔下次更新行情時自動去掉，不必手動處理。


### 錯誤修正

* rolling beta gaps when the asset or its benchmark has a day off ([#79](https://github.com/mlb72938/Project/issues/79)) ([187e7a4](https://github.com/mlb72938/Project/commit/187e7a450a287ba5681293101615adb5d31a9891))

## [1.8.3](https://github.com/mlb72938/Project/compare/v1.8.2...v1.8.3) (2026-12-12)

這一版修正幾個分析指標的算法。**升級後夏普值、Sortino、評分與組合波動的數字會和以前不同**，這是算法修正，行情資料沒有改變。

- **夏普值全站一致**：同一檔商品在個股、比較、投資組合與資產配置頁原本用不同算法，「1 年」的區間也差一天。現在統一用日報酬的算術平均計算，1 年固定是 252 筆日報酬。
  - 波動大的商品變化較多，可能出現年化報酬為負、夏普值卻為正。例如 SOXL 一年跌 32%，夏普值從 −0.21 變成 0.59。
- **Sortino 修正**：下檔波動以前只除以下跌的天數，現在除以全部天數，Sortino 的絕對值會變大。
- **評分小幅變動**：風險面向會用到夏普值。多數商品的綜合分數變動在 0.5 分以內，三倍槓桿 ETF 較多（SOXL 約 +3.5 分），剛好在門檻邊緣的商品可能換評等。
- **台股與美股的相關性不再低估**：兩地收盤差十幾個小時，用同一天的報酬計算會看起來幾乎無關。現在改用 5 個交易日的報酬，00646（追蹤 S&P 500）與 SPY 的相關係數從 0.13 變成 0.76。
  - 同時持有台股與美股的組合，波動約上升 2～3 個百分點，夏普值下降，資產配置頁的建議權重也會改變。
  - 只看 3 個月時樣本較少，相關係數會比較不穩定；共同交易日少於 30 天時，比較頁顯示「—」。
- **比較頁不再顯示舊結果**：快速點選商品時，較慢回來的舊結果不會再蓋掉新的。

**升級注意**：沒有資料庫遷移，也不需要修改 `.env`。已儲存的評分回測結果會在下次每週回測時用新算法重算。


### 錯誤修正

* correlation between Taiwan and US assets was underestimated ([#77](https://github.com/mlb72938/Project/issues/77)) ([5faf4d5](https://github.com/mlb72938/Project/commit/5faf4d528913b180cd46088681f35549fcbe7ca4))
* one Sharpe definition on every page, correct Sortino, and stale Compare results ([#76](https://github.com/mlb72938/Project/issues/76)) ([2dc4ecb](https://github.com/mlb72938/Project/commit/2dc4ecb3b0ce7cb1cfcae1e0d642879606a1f78a))

## [1.8.2](https://github.com/mlb72938/Project/compare/v1.8.1...v1.8.2) (2026-12-12)

這一版修正頁面偶爾出現的 500 錯誤，並補上台股 ETF 缺少的收盤價。

- **頁面偶爾出現 500 錯誤**：行情過期時，同時送出的幾個請求會重複寫入同一檔商品的行情，其中一個就會失敗。比較、ETF 比較、資產配置與個股評價頁都可能遇到，現在已修正。
- **台股 ETF 缺少最新一天的行情**：Yahoo 有時沒有提供收盤價，那一天就會整天不見。例如 0050 在 12-11 收 86.15，畫面卻停在前一天的 91.10，投資組合市值也跟著偏高。現在改用證交所、櫃買中心的官方收盤價補上。
- **台股收盤後更快更新**：觀察清單與持倉中的台股，官方公布較新的收盤價後，爬蟲不必等滿 12 小時就會更新。
- **監控**：API 指標改回依頁面統計，不再每個股票代號各記一筆。
- **部署**：更換容器前會先保存舊容器的日誌（`.deploy/logs/`，最近 10 份），之後才查得到部署前的錯誤。
- **測試環境**：CI 使用的 Python 與 Node 版本和正式環境一致；每日資料來源檢查遇到單次逾時會先重試，不再直接判定失敗。

**升級注意**：沒有資料庫遷移，也不需要修改 `.env`。若有自訂的 Prometheus 查詢或圖表用 `route` 篩選實際路徑（例如 `/api/assets/AAPL`），要改成路由樣板（例如 `/api/assets/{symbol}`）。


### 錯誤修正

* 500 errors when pages refresh the same prices, and missing ETF closes ([#73](https://github.com/mlb72938/Project/issues/73)) ([e0d9bdd](https://github.com/mlb72938/Project/commit/e0d9bdde344daa7769009b3f6f0d195c71c45c46))
* refresh Taiwan assets that are missing the latest official close ([#75](https://github.com/mlb72938/Project/issues/75)) ([fde0a49](https://github.com/mlb72938/Project/commit/fde0a4921a48cdcd5c7892e9f1d103467eccafbf))

## [1.8.1](https://github.com/mlb72938/Project/compare/v1.8.0...v1.8.1) (2026-12-12)

這一版只調整部署流程與文件，介面與功能沒有變化。

- **每次發版只部署一次**：以前發佈正式版時會先部署一次，等 main 的 CI 通過後再部署同一份程式。現在發佈時只建置映像，CI 通過後才部署，CI 沒過的版本不會上線。
- **`make rollback` 在發版後可以正常使用**：以前重複部署會讓它指向正在執行的同一份程式，回滾後沒有變化；現在會回到前一次部署的版本。

**升級注意**：沒有資料庫遷移，也不需要修改 `.env`。有設定 `DEPLOY_MODE=release` 的環境，合併 release PR 後要等 CI 跑完再合併其他 PR，否則這一版不會自動部署，要到 Actions → CD → Run workflow 手動部署。


### CI/CD

* deploy each release once, after CI passes ([#71](https://github.com/mlb72938/Project/issues/71)) ([2a84d48](https://github.com/mlb72938/Project/commit/2a84d48a88557f993ebd213595bb91112cd80737))

## [1.8.0](https://github.com/mlb72938/Project/compare/v1.7.1...v1.8.0) (2026-12-12)

這一版可以自己更改密碼，也修正一批行情、新聞與監控資料的錯誤。

- **更改密碼**：設定頁可以更改密碼。改完後其他裝置會被登出，目前的裝置維持登入。
- **登入鎖定**：連續輸錯密碼 5 次，帳號會鎖定 15 分鐘。
- **行情會自動更新**：觀察清單與投資組合中的商品，行情超過 12 小時沒更新時由爬蟲補上。以前要打開個股頁才會更新，投資組合可能用到幾天前的價格計算市值。
- **台股分割與反分割**：行情來源沒有標示的分割會自動調整歷史價格。例如 00632R 反分割當天不再顯示成單日上漲 585%（下次更新行情時調整）。
- **台股個股新聞**：改用官方中文名稱搜尋，結果更貼近該公司；發布超過 30 天的舊新聞會清除。
- **ETF 分類**：更新行情時不再洗掉官方的 ETF 分類（例如國內、國外成分）。
- **開啟更快**：各頁面改為用到才下載，登入頁的下載量從約 1,020 KB 降到 390 KB。
- **監控**：爬蟲告警與 Grafana 圖例會顯示實際的爬蟲名稱，不再一律顯示 `backend`；因重新啟動而中斷的爬蟲紀錄會標為失敗，不再一直顯示執行中。
- **開發環境**：`make dev` 一鍵啟動獨立的開發資料庫、後端與前端，並附示範資料。

**升級注意**：
- 有資料庫遷移 `0010`（`users` 新增 3 個欄位），部署時自動執行；不需要修改 `.env`。現有帳號與登入狀態不受影響。
- 爬蟲指標的標籤由 `job` 改為 `crawl_job`。專案內的告警規則與 Grafana 圖表已同步修改，自訂的查詢或圖表要自行更新。
- `make backend-dev`、`make migrate` 等開發指令改用 5434 埠的開發資料庫，不再連到 5432 的正式資料庫。


### 新功能

* password change, login lockout and make dev; fix data problems found in an audit ([#69](https://github.com/mlb72938/Project/issues/69)) ([4ce00a6](https://github.com/mlb72938/Project/commit/4ce00a64a20b2ecd6da76e5398724a5fb3383048))


### 文件

* correct and restructure DEVLOG and README. ([4ce00a6](https://github.com/mlb72938/Project/commit/4ce00a64a20b2ecd6da76e5398724a5fb3383048))

## [1.7.1](https://github.com/mlb72938/Project/compare/v1.7.0...v1.7.1) (2026-12-11)

這一版只更新文件，介面與功能沒有變化：[docs/DEVLOG.md](docs/DEVLOG.md) 的目前狀態更新為 1.7.0，並記錄 1.7.0 的相依套件更新方式，以及短時間內多次部署時新聞來源可能暫時限流（429）、會自動恢復。

**升級注意**：沒有資料庫遷移，也不需要修改 `.env`。


### 文件

* update the DEVLOG status to 1.7.0 ([#67](https://github.com/mlb72938/Project/issues/67)) ([bd0cd3c](https://github.com/mlb72938/Project/commit/bd0cd3c13582b8398faa697ffd8dea30735ac534))

## [1.7.0](https://github.com/mlb72938/Project/compare/v1.6.0...v1.7.0) (2026-12-11)

這一版新增日文新聞，並更新相依套件。

- **日本新聞**：市場新聞新增「日股」標籤，從 Google News 日本版抓日經平均、東證的日文新聞；觀察清單中的東證個股（代號 `.T`）改抓日文新聞。
  - 新聞情緒加上日文關鍵字（例如「反発」偏多、「反落」偏空），日文標題不再一律算成中性。
- **相依套件**：後端 FastAPI、SQLAlchemy、bcrypt、pydantic-settings，前端 Vite、React 外掛與型別定義的小版本更新。

**升級注意**：沒有資料庫遷移，也不需要修改 `.env`。每輪市場新聞多一個 Google News 查詢，仍受同一主機 3 秒間隔與 429 暫停的限制。


### 新功能

* **news:** crawl Japanese market news and score Japanese headlines ([#58](https://github.com/mlb72938/Project/issues/58)) ([e7abbfd](https://github.com/mlb72938/Project/commit/e7abbfd4510f08a9c39ccb72f97f99746b33f5d1))


### 建置

* **deps-dev:** Bump @types/react from 19.3.0 to 19.3.3 in /frontend ([#60](https://github.com/mlb72938/Project/issues/60)) ([d394e7a](https://github.com/mlb72938/Project/commit/d394e7ae7d45946be26529fb6e2a1ee44686468f))
* **deps-dev:** Bump @vitejs/plugin-react in /frontend ([#63](https://github.com/mlb72938/Project/issues/63)) ([7c0f9ef](https://github.com/mlb72938/Project/commit/7c0f9ef10e6f78f117137f0d707ce2be6387eaa0))
* **deps-dev:** Bump vite from 8.4.0 to 8.4.1 in /frontend ([#61](https://github.com/mlb72938/Project/issues/61)) ([78cad5d](https://github.com/mlb72938/Project/commit/78cad5db20ed061ab6aac8cd7d38cbddb0141309))
* **deps:** Bump bcrypt from 5.0.0 to 5.1.0 in /backend ([#65](https://github.com/mlb72938/Project/issues/65)) ([15b9572](https://github.com/mlb72938/Project/commit/15b957214bd1830c3086d912c23bdd64b75ab563))
* **deps:** Bump fastapi from 0.165.0 to 0.165.2 in /backend ([#66](https://github.com/mlb72938/Project/issues/66)) ([2e9f843](https://github.com/mlb72938/Project/commit/2e9f843a545024861967dbacd95202cb69c67a73))
* **deps:** Bump pydantic-settings from 2.16.3 to 2.16.4 in /backend ([#62](https://github.com/mlb72938/Project/issues/62)) ([c30994e](https://github.com/mlb72938/Project/commit/c30994e77964f1c7f5c3fcbf0b00d60cf60dad01))
* **deps:** Bump sqlalchemy from 2.1.9 to 2.1.10 in /backend ([#64](https://github.com/mlb72938/Project/issues/64)) ([71bb892](https://github.com/mlb72938/Project/commit/71bb8928d23f38c0c11aa7e4de0ac4db380ab251))

## [1.6.0](https://github.com/mlb72938/Project/compare/v1.5.2...v1.6.0) (2026-12-09)

這一版的介面可以切換成英文或日文。

- **介面可切換「繁體中文／English／日本語」**：在登入頁或設定頁選擇，選擇會記在瀏覽器；第一次開啟時依瀏覽器的語言自動判斷。
  - 所有頁面、按鈕、表格、圖表與說明文字都有英文、日文翻譯，字型也會依語言切換。
  - 伺服器產生的文字同樣依語言顯示：綜合評價的各面向說明與建議、技術訊號、風險等級、資產配置建議、市場重點摘要、產業名稱，以及錯誤訊息。
  - 系統狀態頁的告警、爬蟲紀錄與資料驗證說明也會翻譯，升級前就存下的紀錄同樣適用。
  - 股票、ETF 名稱與新聞標題是資料本身，維持原文。

**升級注意**：沒有資料庫遷移，也不需要修改 `.env`。新增 Prometheus 告警規則時，要在 `backend/app/alerts.py` 的 `ALERT_TEXTS` 補上同樣的文字（測試會比對）。


### 新功能

* **i18n:** switch the interface between Traditional Chinese, English and Japanese ([#55](https://github.com/mlb72938/Project/issues/55)) ([261c1da](https://github.com/mlb72938/Project/commit/261c1daef6ab8909a078b2062f058e571552369e))
* **i18n:** translate analysis text, signals and stored crawler messages ([#57](https://github.com/mlb72938/Project/issues/57)) ([5c5ae4b](https://github.com/mlb72938/Project/commit/5c5ae4b8f8e34c261e2516091785d2e187381645))

## [1.5.2](https://github.com/mlb72938/Project/compare/v1.5.1...v1.5.2) (2026-12-09)

這一版讓錯誤提示看得懂，並修正太接近的強調色。

- **錯誤訊息都有中文說明**：不再只顯示「502」這類編號或英文例外。
  - 伺服器沒有附說明時，依狀態碼顯示中文說明並附上代碼，例如「伺服器暫時無法回應（可能正在更新），請稍後再試（HTTP 502）」；連不上伺服器時顯示「無法連線到伺服器」。
  - 輸入錯誤會指出欄位與原因，例如「密碼：至少 8 個字元」。
  - 系統狀態頁的爬蟲錯誤改成中文，例如「news.google.com 回應 429 請求太頻繁」「DNS 查詢失敗」，舊紀錄顯示時也會轉換。
  - 活動紀錄的結果欄顯示失敗原因，例如「格式錯誤 422」。
- **強調色「紫羅蘭」換成「洋紅」**：原本和海軍藍太接近，深色模式下尤其難分。已選紫羅蘭的使用者會自動改成洋紅。
- **CHANGELOG 與 GitHub Release**：每個版本補上中文說明與升級注意。

**升級注意**：沒有資料庫遷移，也不需要修改 `.env`。


### 錯誤修正

* explain every error in Chinese instead of showing only a status code ([#54](https://github.com/mlb72938/Project/issues/54)) ([03b69f8](https://github.com/mlb72938/Project/commit/03b69f876003f085f0af301917cbfe95b6226e83))
* **ui:** replace the violet accent with magenta so it no longer looks like blue ([#53](https://github.com/mlb72938/Project/issues/53)) ([9b3cb0f](https://github.com/mlb72938/Project/commit/9b3cb0f0457a1ace781374677389b180a5b75f84))


### 文件

* add a Chinese summary to every CHANGELOG release ([#51](https://github.com/mlb72938/Project/issues/51)) ([c1918e6](https://github.com/mlb72938/Project/commit/c1918e69aaddcb273bd4c3654ef8fbc13e746d95))

## [1.5.1](https://github.com/mlb72938/Project/compare/v1.5.0...v1.5.1) (2026-12-08)

新增開發者日誌 [docs/DEVLOG.md](docs/DEVLOG.md)，記錄每個 PR 背後的設計決策、遇到的事故與修正，以及部署與資料的狀態，並從專案建立（11/17）起補齊歷史。PR 範本加上「已更新開發者日誌」的檢查項。

這一版只有文件，功能與資料沒有變動。


### 文件

* add developer log and PR template ([#49](https://github.com/mlb72938/Project/issues/49)) ([59851a9](https://github.com/mlb72938/Project/commit/59851a976e97720cc13fb9f5f3148584be151256))

## [1.5.0](https://github.com/mlb72938/Project/compare/v1.4.0...v1.5.0) (2026-12-07)

這一版讓頁面更好讀，並讓只有內網 IP 的部署也能使用正式憑證。

- **長頁面拆成分頁**：市場、ETF 比較、資產配置、投資組合、系統狀態與個股頁都改用分頁，每個畫面控制在約兩個桌機畫面內。選取的分頁記在網址（`?tab=`），重新整理或分享連結都會回到同一個分頁。
  - 活動紀錄改為每頁 20 筆的伺服器端分頁，手機版從約 23 個畫面縮短到 2 個以內。
  - 市場新聞一次顯示 20 則，可再載入更多；風險分頁的四張滾動指標圖合併為一張可切換的圖。
  - 修正 ETF 比較第一次比較的商品與畫面上選取的不一致。
- **內網也能用正式憑證**：新增 `TLS_MODE=duckdns`，透過 DuckDNS 的 DNS-01 驗證向 Let's Encrypt 申請憑證，瀏覽器不再出現憑證警告。未設定時維持原本的內部 CA，現有部署不受影響。
- **用語與手機版面**：系統狀態、活動紀錄、新聞情緒改用中文說明，不再直接顯示英文狀態或 HTTP 狀態碼；股票代號在手機上不再逐字斷行；設定頁把帳號與投資設定排在前面。
- **評分回測修正**：回測改以日曆週分組。原本把每個日期當成一週，兩年算出約 283 週（實際約 104 週），讓技術面分數看起來顯著；修正後未達顯著，評分權重回到原設定。

**升級注意**：要改用正式憑證時，在 `.env` 設定 `PUBLIC_URL`、`TLS_MODE=duckdns`、`DUCKDNS_TOKEN`、`ACME_EMAIL` 後重新部署，步驟見 README。


### 新功能

* **https:** trusted Let's Encrypt certificates via DuckDNS DNS-01 for LAN deployments ([#45](https://github.com/mlb72938/Project/issues/45)) ([bc08d79](https://github.com/mlb72938/Project/commit/bc08d7976b28b36c354cf11f6e9e971bc0730d28))
* **ui:** split long pages into tabs and page long lists ([#48](https://github.com/mlb72938/Project/issues/48)) ([7c65413](https://github.com/mlb72938/Project/commit/7c6541333179c292814e78e54155e15b15b87507))


### 錯誤修正

* **ui:** layout and wording pass across pages; count calibration weeks by calendar week ([#46](https://github.com/mlb72938/Project/issues/46)) ([9d7601e](https://github.com/mlb72938/Project/commit/9d7601e7495d280814e09c1b859f312d49d0fa8f))

## [1.4.0](https://github.com/mlb72938/Project/compare/v1.3.0...v1.4.0) (2026-12-07)

這一版讓投資組合能正確處理多幣別，補上台股籌碼與除權息，並加入資料庫備份。

- **投資組合幣別換算**：每位使用者可選基準幣別（預設台幣，另有美元、日圓、歐元、港幣）。總值、損益、權重、風險、穿透分析與最佳化都先換算再加總；先前台幣與美元金額是直接相加的。
- **台股籌碼**：上市與上櫃的三大法人買賣超、融資融券。個股頁新增籌碼分頁，市場頁有買賣超排行，台股的綜合評價加入籌碼面向。上市資料回補約 3 個月；上櫃來源只提供最新一天，上線後逐日累積。
- **除權息行事曆**：列出持股與觀察清單中台股的除權息日期，並估算可領的現金股利。
- **主動式 ETF 動向**：彙整多檔主動式 ETF 在最近一期都買進或賣出的股票，已扣除申購買回造成的張數變化。新增永豐投信的持股資料。
- **評分回測校準**：每週計算各評分面向對未來報酬的預測力，只有在 1 個月與 3 個月兩個期間都顯著時才調整權重；未達顯著時頁面標示「僅供參考」。產業指數回補延長到約 2 年。
- **新聞爬蟲**：遇到流量限制（429）時依 `Retry-After` 或從 10 分鐘倍增退避，最長 2 小時。情緒判斷改為最長詞優先，並處理否定與加強語氣。
- **資料庫備份**：每天自動備份，保留 14 份並驗證可以讀取。部署前也會先備份，備份失敗就中止部署。新增 `make backup`、`make restore`、備份過期告警與 Grafana 面板，CI 會做還原演練。
- **修正**：Prometheus 先前只載入 13 條告警規則中的 10 條，資料品質與備份告警從未生效。設定檔改用目錄掛載，部署後自動重新載入並核對規則數量。

**升級注意**：資料庫遷移 0009 在部署時自動套用。


### 新功能

* portfolio currency conversion, DB backups, TW chips and dividend calendar, active ETF moves, rating calibration ([#42](https://github.com/mlb72938/Project/issues/42)) ([342de90](https://github.com/mlb72938/Project/commit/342de902dd275e9567ed6ba412037ad57c5003a5))


### 錯誤修正

* **deploy:** mount monitoring and Caddy configs as directories and reload them after deploy ([#44](https://github.com/mlb72938/Project/issues/44)) ([76fe1dc](https://github.com/mlb72938/Project/commit/76fe1dc4c559fca825478bb299aff8132a5b7f0d))

## [1.3.0](https://github.com/mlb72938/Project/compare/v1.2.0...v1.3.0) (2026-12-06)

這一版把台股 ETF 的持股從 Yahoo 的「前十大比例」改為投信公布的完整持股張數，並讓評分考慮產業差異。

- **ETF 完整持股**：向元大、統一、群益、富邦、凱基投信抓取全基金的持股股數，張數變化拆成被動（申購買回）與主動（經理人買賣）。
  - 重疊度、穿透分析與持股查詢都改用完整持股。
  - 比較時若沒有持股資料或已超過 20 小時，會當場抓取，不在觀察清單的 ETF 也可以。
  - 成分股對照列出全部成分股的權重與張數，可以只看共同持有的部分。
- **每日申購買回**：由已發行單位數的每日增減累積申贖張數。ETF 頁有申贖圖，市場頁有申購與買回排行。
- **ETF 名稱**：以證交所與櫃買中心的交易簡稱為準，修正 HTML 跳脫字元與更名註記。
- **評分依產業調整**：基本面與估值的門檻依產業不同（例如金融業不看負債比），並新增「產業趨勢」面向：台股看類股指數，美股看 SPDR 類股 ETF，ETF 看產業曝險。
- **資料驗證**：爬到的資料有錯誤時不寫入、保留舊資料，結果顯示在系統狀態頁並觸發告警。新增真實資料來源的契約測試。
- **效能與穩定**：新增壓力測試腳本；修正同時新增同一商品時回傳 500；評分走勢加上快取，綜合評價從約 200 ms 降到 73 ms。
- **自動部署**：修正 CD 設定錯誤，這個錯誤讓自動部署從 11/24 起停擺，正式環境一直停在 1.2.0。部署改為互斥執行，並跳過已過期的排隊部署。
- 相依套件更新：React、react-router、recharts、Vite、pandas、httpx 等。

**升級注意**：資料庫遷移 0005–0008 在部署時自動套用。


### 新功能

* ETF holdings in lots, daily creation/redemption, sector-aware rating, data validation and load test ([41d7da4](https://github.com/mlb72938/Project/commit/41d7da46e1aa09ebd120ff32c9865abc4c593f36))
* **etf:** fetch full holdings on demand and compare every constituent ([#39](https://github.com/mlb72938/Project/issues/39)) ([fe40b44](https://github.com/mlb72938/Project/commit/fe40b442a73654062c3ae4bc0c0ffce89c4dc33f))


### 錯誤修正

* **cd:** isolate runner Docker credentials, skip stale queued deploys, lock deploys ([fb1e9ad](https://github.com/mlb72938/Project/commit/fb1e9adc389794489c4d990bd59379cefbfa0ab7))
* **cd:** set DOCKER_CONFIG in a step so the deploy workflow is valid again ([#40](https://github.com/mlb72938/Project/issues/40)) ([d44cbc0](https://github.com/mlb72938/Project/commit/d44cbc0c62e4759238b2aea94f2b5cd5567cb4e7))


### 建置

* **deps-dev:** Bump ruff from 0.17.5 to 0.17.6 in /backend ([9e7520c](https://github.com/mlb72938/Project/commit/9e7520c947259f11e9e89c49774c994383719da8))
* **deps-dev:** Bump vite from 8.3.8 to 8.4.0 in /frontend ([18ef019](https://github.com/mlb72938/Project/commit/18ef019f159c527072f569c5e85d3c6d799f6992))
* **deps:** Bump actions/checkout from 4 to 7 ([ae239ea](https://github.com/mlb72938/Project/commit/ae239ea9947860cdc4147ed5a68a85f9d223f1e5))
* **deps:** Bump docker/build-push-action from 6 to 7 ([5e1965c](https://github.com/mlb72938/Project/commit/5e1965c5be71fd8fffaffd7d99aa77d94b0f3151))
* **deps:** Bump googleapis/release-please-action from 4 to 5 ([e45732f](https://github.com/mlb72938/Project/commit/e45732f5ed3172aae084625f8149a86f881507a6))
* **deps:** Bump httpx from 0.28.1 to 0.29.0 in /backend ([83e0730](https://github.com/mlb72938/Project/commit/83e0730c42bd91b4d2c8ff326ff7e60c143f7f47))
* **deps:** Bump pandas from 3.1.1 to 3.1.2 in /backend ([a4da6f2](https://github.com/mlb72938/Project/commit/a4da6f2909ffbb9fc83153a397a0e2b0efbbd02c))
* **deps:** Bump react and @types/react in /frontend ([bdcc998](https://github.com/mlb72938/Project/commit/bdcc998f24270c24c7a332c2049c71e6e6585cad))
* **deps:** Bump react-dom and @types/react-dom in /frontend ([504f6ab](https://github.com/mlb72938/Project/commit/504f6ab970e1e5976c4d03b26fb5bb63c5ab00aa))
* **deps:** Bump react-router-dom from 7.18.6 to 7.18.7 in /frontend ([9ac7e90](https://github.com/mlb72938/Project/commit/9ac7e909bbbd3e3e0f67c4aa05087b5f71569ce6))
* **deps:** Bump recharts from 3.11.0 to 3.11.3 in /frontend ([d22fd96](https://github.com/mlb72938/Project/commit/d22fd968a8244d89069f9e3113b1e1386ec2c3dd))

## [1.2.0](https://github.com/mlb72938/Project/compare/v1.1.1...v1.2.0) (2026-11-24)

這一版改用官方資料呈現台股 ETF，並修正商品類型的判斷。

- **台股 ETF 官方資料**：每 6 小時從證交所、櫃買中心與 ETF e添富的公開資料，抓取全部約 400 檔上市櫃 ETF 的追蹤指數、成立日、發行投信、受益人數、淨值、折溢價、規模與近 12 個月殖利率。
  - 台股 ETF 的名稱、發行商與規模以官方資料為準（Yahoo 上 009816 的規模差了約 35 倍）。
  - 沒有 Yahoo 持股資料的 ETF（例如債券 ETF 00679B）也能查看與比較。
- **商品類型自動判斷**：依行情資料與代號規則判斷股票、ETF、指數、加密貨幣、外匯、期貨，並細分台股 ETF（槓桿、反向、債券、主動、期貨）。只輸入代號時自動補上 `.TW` 或 `.TWO`。
  - 查無代號時回報錯誤並提供建議，不再自動建立模擬的假商品。
  - 更新失敗時保留既有資料，不再用模擬資料取代。
- **Actions runner**：安裝腳本改抓最新版本，避免舊版 runner 被 GitHub 拒絕而讓部署一直排隊。

**升級注意**：資料庫遷移 0003、0004 在部署時自動套用。0003 會修正可由代號判斷的商品類型，並刪除沒有被觀察清單或持股使用的模擬商品。


### 新功能

* official TWSE/TPEx data for Taiwan ETFs ([0a7d9b8](https://github.com/mlb72938/Project/commit/0a7d9b86d7a8c17c90cfaf7bcbb1f1f6941cd7cc))


### 錯誤修正

* detect asset types automatically and stop creating fake demo assets ([64fb2e7](https://github.com/mlb72938/Project/commit/64fb2e7a0d01674ddcfefab42d21f8de4abcf373))
* **scripts:** install the latest Actions runner and upgrade stale installs ([c5cfc18](https://github.com/mlb72938/Project/commit/c5cfc18d5caa2da2de15f8a9b5fe2681b02b2ec8))

## [1.1.1](https://github.com/mlb72938/Project/compare/v1.1.0...v1.1.1) (2026-11-23)

相依套件升級：前端的 TypeScript 7、react-router 7、recharts 3，以及 GitHub Actions 的 `docker/setup-buildx-action` 4。功能沒有變動。


### 建置

* **deps-dev:** Bump typescript from 5.6.3 to 7.0.2 in /frontend ([fd89fd2](https://github.com/mlb72938/Project/commit/fd89fd23fe036bcec63bffd5ff483c67b3b6f3ef))
* **deps:** Bump docker/setup-buildx-action from 3 to 4 ([e910b60](https://github.com/mlb72938/Project/commit/e910b60dcbebad00d5ff5f9ea1921dda58a006db))
* **deps:** Bump react-router-dom from 6.28.0 to 7.18.6 in /frontend ([7a0de3b](https://github.com/mlb72938/Project/commit/7a0de3b37dbdf7d84d232548b01b7df64bdd52f0))
* **deps:** Bump recharts from 2.13.3 to 3.11.0 in /frontend ([85eaaea](https://github.com/mlb72938/Project/commit/85eaaea37fcab02924d0b780b5a9f7eb4b01815f))

## [1.1.0](https://github.com/mlb72938/Project/compare/v1.0.0...v1.1.0) (2026-11-23)

這一版讓專案可以部署到 VM 上長期運作。

- **HTTPS**：Caddy 作為對外入口，自動簽發憑證並把 HTTP 轉到 HTTPS。內網部署使用內部 CA（`make trust-ca` 匯出根憑證後匯入電腦），公開網域可自動申請 Let's Encrypt 憑證。
- **監控與告警**：Prometheus、Alertmanager、Grafana，內建儀表板與告警規則，規則有單元測試。新增系統狀態頁，顯示前後端版本、資料庫延遲、爬蟲工作與告警。
- **自動部署**：main 的 CI 通過後，由 VM 上的 self-hosted runner 部署：拉新映像、等健康檢查、經 HTTPS 冒煙測試，任何一步失敗都自動回滾到上一版。
- **ETF 比較**：比較 2–5 檔 ETF 的持股重疊度、成分股、產業配置、績效與風險，並自動給出結論。可以查一檔股票被哪些 ETF 持有；投資組合新增穿透分析。當時持股來自 Yahoo，只有前十大。
- **外觀**：新增設定頁，可選淺色、深色、跟隨系統三種模式與 5 種強調色。漲跌色可選紅漲綠跌或綠漲紅跌。部署新版後，頁面會提示重新整理。
- **版本發佈**：導入 release-please，依 commit 自動產生版本號與本檔。
- **修正**：VM 上的服務因健康檢查失敗而起不來、以 IP 連線時出現 TLS 錯誤、部署腳本在拉映像失敗時仍回報成功、監控冒煙檢查的網址編碼錯誤。


### 新功能

* HTTPS, monitoring, auto deploy, ETF compare, themes, release automation ([fbc8b43](https://github.com/mlb72938/Project/commit/fbc8b437c683f9b2aeefa54a2b3225b65896495c))


### 錯誤修正

* **ci:** URL-encode PromQL in Prometheus scrape check ([15bfa23](https://github.com/mlb72938/Project/commit/15bfa23d427f7585247dcd2a69791faa22cf3b9f))
* deploy.sh no longer reports success when image pull fails ([dddb51f](https://github.com/mlb72938/Project/commit/dddb51f7a0f32e41f801b581ab49b9b67887c170))
* make VM deployment come up healthy over HTTPS ([15c443a](https://github.com/mlb72938/Project/commit/15c443abfe3398ba7b49001f43247c725c5ee5c7))


### 建置

* **deps:** Bump docker/login-action from 3 to 4 ([a820834](https://github.com/mlb72938/Project/commit/a820834c3c3b9c34a9f0399f725df03471974553))

## 1.0.0

第一個版本（2026-11-19）。

- **觀察清單**：加入股票、ETF、指數與加密貨幣，查看行情走勢。
- **分析**：技術分析、多檔比較、多期間風險係數，以及綜合評價。
- **投資組合與配置**：持倉損益、效率前緣與資產配置建議。
- **新聞爬蟲**：市場、產業與個股新聞，附情緒判斷；市場概況定時更新。
- **帳號**：註冊、登入與活動紀錄。
- **部署**：Docker Compose 與 GitHub Actions CI/CD。
