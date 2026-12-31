# FinAnalyzer：投資金融商品分析平台

這個 Web 應用用來追蹤股票、ETF、加密貨幣等金融商品。主要功能：

- 個人帳號，每位使用者的資料分開保存
- 技術分析與風險分析
- 投資組合管理
- 自動爬取新聞與市場公開資訊
- 每一筆使用者輸入都會寫進資料庫保存

| 層級 | 技術 |
|---|---|
| 前端 | React 19 + TypeScript + Vite + Recharts |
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
  - **登入鎖定**：同一個帳號連續輸錯 5 次密碼，鎖定 15 分鐘（回 429，附 `Retry-After`）；成功登入後歸零。
  - **變更密碼**（「設定」頁）：需輸入目前的密碼。改完後之前簽發的 token 全部失效，其他裝置需要重新登入，目前的裝置換新 token 維持登入。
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
- **行情更新**：打開個股頁時，超過 12 小時的行情會重新抓取。觀察清單與投資組合頁只讀資料庫，所以爬蟲每輪也會更新觀察清單與持倉中超過 12 小時的商品（每輪最多 15 檔，最久沒更新的優先）。來源缺少台股最新一天的收盤價時，用證交所、櫃買中心的官方收盤價補上。
- **台股分割還原**：台股收盤價單日變成 3 倍以上或三分之一以下（漲跌限制 10%，槓桿與海外 ETF 實測最大約 ±20%），視為資料來源沒還原的分割或反分割，之前的價格換算成同一基準（例：00632R 2024-12 反分割）。
- **台股 ETF 名稱以交易所的交易簡稱為準**（例如 `0050` 顯示「元大台灣50」，而不是 Yahoo 的 `YUANTA SECURITIES INV TRUST CO`）。
  - 名稱來源優先順序：TWSE／TPEx 每日行情的交易簡稱 → TWSE `t187ap47_L` 簡稱 → MIS 名稱。
  - 會還原 HTML 跳脫字元（`S&amp;P` → `S&P`），並去掉「(原名：…)」與配息警語。法定全名另存一欄。

### 市場概況與爬蟲
由獨立的 `crawler` 容器定時執行，預設每 30 分鐘一次，也可以在頁面上手動觸發。

| 類別 | 內容 | 來源 |
|---|---|---|
| 主要指數 | S&P 500、那斯達克、道瓊、費半、台灣加權、日經、恆生 | yfinance |
| 利率與市場預期 | 美國國債 14 個天期（1 個月到 30 年）的殖利率，自動計算 10Y−3M 利差並判斷殖利率曲線是否倒掛 | 美國財政部 |
| 情緒 | VIX 恐慌指數、新聞情緒平均值 | yfinance、爬蟲 |
| 原物料、匯率、加密貨幣 | 黃金、原油、銅、美元指數、美元/台幣、美元/日圓、BTC、ETH | yfinance |
| 產業趨勢 | 12 檔美股類股 ETF 在 1 週、1 月、3 月、今年的報酬（產業輪動圖）；7 個產業主題新聞 | yfinance、Google News |
| 新聞 | 台股、美股、日股（日文）、總經、國際市場新聞；觀察清單中每檔個股的新聞（東證個股抓日文新聞） | Google News RSS、Yahoo Finance RSS |
| 分析師預期 | 目標價（平均、最高、最低）、評等、預估 EPS、本益比、下次財報日與 EPS 和營收預估 | yfinance |

- **美國國債殖利率**（[app/crawler/treasury.py](backend/app/crawler/treasury.py)）：財政部每個交易日公布一次的收盤值，爬蟲每 3 小時檢查。總覽列出 3 個月、2、5、10、30 年，全部天期在「美國市場」分頁；變動以基點（bp）表示。
- **新聞情緒**（[app/crawler/sentiment.py](backend/app/crawler/sentiment.py)）：以中、英、日文關鍵字規則計算，範圍 −1 到 1。
  - 長詞優先、不重複計分（「創新高」不會再算一次「新高」）；否定只作用在緊接的詞（「不看好」偏空、「未見衰退」偏多），「不如預期」「不斷上漲」不會被誤判。
  - 英文以字首邊界比對（gain 不會比對到 again）；「大幅」「sharply」等程度副詞加權。
  - 日文另有字典：否定在詞後面（「回復せず」「上昇しない」）；與中文字典不重複，同一個詞不會計分兩次。
  - 人工標註的 38 則標題測試集（中英 29 則、日文 9 則，[tests/test_sentiment.py](backend/tests/test_sentiment.py)）方向全部正確；中英 29 則在舊版規則只對 23 則（79%）。測試集是依規則撰寫者自行標註，實際準確率會較低；仍是規則式方法，只適合當參考。
- **新聞來源節流**：同一主機的請求至少間隔 3 秒。Google News 回應 429 時，依 `Retry-After`（沒有時從 10 分鐘起倍增、最長 2 小時）暫停，暫停期間不再送出請求。
  - 產業新聞與市場新聞抓到一半被限流時，紀錄標為「部分完成」並列出漏掉的主題，下一輪先補抓；產業新聞下一輪只補漏掉的主題。
  - 產業新聞每 2 小時更新；個股新聞每檔每 6 小時更新一次，每輪最多 10 檔，最久沒更新的優先。
  - 個股新聞的搜尋詞：台股用證交所的中文簡稱（例如「台積電」，yfinance 的英文法定名稱搜中文新聞會混入不相關的結果）、東證個股用「代號 株価」、其他用商品名稱。
- **產業新聞的篩選**：Google News 依相關性排序、不是依時間，所以處理來源回傳的全部文章（最多 100 筆）。同主題 7 天內的相同標題只留一則（不同媒體轉載、同一篇有多個網址）；不到 6 個字或只有網站名稱的標題不存。
- 每次爬蟲執行都會寫一筆 `crawl_runs` 紀錄（成功、部分完成或失敗、筆數、錯誤訊息），方便觀察。保留 30 天，但每個工作最後一筆與最後一次成功的紀錄一律保留，排程與「多久沒成功」的判斷不受影響。
- 爬蟲使用公開 RSS，不直接解析網頁 HTML，並帶有可識別的 User-Agent。抓取或發布超過 30 天的新聞會自動清除（RSS 偶爾回傳幾個月前的文章，也不會存）。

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
- **九個面向**：趨勢、動能、相對強弱（對台股加權或 S&P 500 的超額報酬）、風險、估值（分析師目標價與評等）、基本面品質（ROE、淨利率、成長率、負債、自由現金流）、新聞情緒、產業趨勢、籌碼（台股個股）。
  - **籌碼**：近 20 日三大法人淨買超占成交量（70%）與融資餘額變化（30%，融資大增偏負面）；ETF 的法人買賣多為造市與申贖避險，不納入。
  - 每個面向換算成 0–100 分後加權。缺資料的面向自動排除並重新分配權重，不會用模擬資料填補。
- **依產業調整**（[app/services/sector.py](backend/app/services/sector.py)）：
  - **產業判斷**：台股用 TWSE／TPEx 官方產業別，美股用 yfinance 的 sector／industry。
  - **基本面與估值門檻依產業不同**。例如：
    - 金融業不採用負債權益比與流動比率，ROE 以 15% 為滿分。
    - 公用事業與不動產的負債門檻較寬。
    - 科技業的淨利率、ROE、本益比門檻較高。
    - 零售業的淨利率門檻較低。
  - **產業趨勢**：比較產業近 1 個月與 3 個月相對大盤的強弱，分數會隨產業輪動變化。
    - 台股用 TWSE 產業類股指數，美股用 SPDR 類股 ETF。
    - ETF 依持股的產業曝險加權。

- **評價信心**：依資料完整度與各面向的一致程度，分為高、中、低。
- **依投資期間的建議**：短線、中期、長期各自使用不同權重。
- **投資屬性適合度**：依使用者設定的保守、穩健、積極型，比對商品的 RR 等級，並給出建議部位上限。
- **情境分析**：1 月、3 月、1 年的 ±1σ 價格區間，以及全部歷史中同長度期間的上漲機率與報酬中位數。
- **進出場檢查清單**：6 項進場條件、4 項出場或減碼警訊。
- **評分走勢**：近一年每週重算的技術面分數，搭配股價走勢。結果依最後一根 K 棒快取，同一天不重算。
- **回測校準**（[app/services/calibration.py](backend/app/services/calibration.py)，爬蟲每週一次）：
  - 用快取的真實行情，計算過去 2 年每週的趨勢、動能、相對強弱、風險、技術面合計與產業趨勢分數，與未來 21、63 日報酬的跨商品排序相關（IC）與 t 值。
  - 某面向在兩個期間都顯著（|t| ≥ 2、至少 26 週、方向一致）才調整權重：1 + 4 × 平均 IC，限制在 0.5～1.5 倍；否則維持原權重。
  - 技術面合計分數沒有顯著正向預測力時（包括樣本不足、還沒回測），評分頁標示「預測力未經驗證・僅供參考」，並顯示 IC、t 值、樣本數。
  - 基本面、估值、情緒、籌碼沒有足夠的歷史快照，無法回測，權重不變。
- **交易計畫參考**：ATR 停損價、1% 風險法則下的部位上限、支撐與壓力、分析師目標價。

### 依時間長短區分的風險係數（個股頁「風險分析」分頁）
- **分期間計算**：1 月、3 月、6 月、1 年、3 年、5 年。
- **指標**：累積與年化報酬、年化波動、下檔波動、夏普、Sortino、Calmar、最大回撤、VaR 95%、CVaR 95%、Beta、與基準的相關係數、上漲日比例、最佳和最差單日。
  - 夏普值 =（日報酬平均 × 252 − 無風險利率）/ 年化波動，全站用同一個定義；Sortino 把分母換成下檔波動（下跌日報酬的平方和除以全部天數）。
  - 「年化報酬」是實際複利的結果（幾何），夏普值用的是算術平均。波動很大的商品（例如三倍槓桿 ETF）可能年化報酬為負、夏普值為正。
- **風險等級**：用近一年波動概略換算成 RR1–RR5。
- **基準**：台股自動對 ^TWII，其他對 ^GSPC；可在「風險分析」分頁的「Beta 基準」改成其他商品。
- **滾動圖表**：滾動年化波動、滾動夏普、滾動 Beta、回撤水下圖；顯示的期間跟著頁面上方的期間按鈕。
- **Beta 與相關係數**：只比較商品與基準都有交易的日子。只有一邊交易時（例如美股休市的原油期貨、週末的加密貨幣），漲跌併入下一個共同交易日。

### 效率前緣與資產配置（「資產配置」頁）
- **計算條件**：只能做多，可設單一資產權重上限。估計期間可選 1、2、3、5 年。
- **效率前緣**：用 scipy SLSQP 求解，並畫出 1,500 組隨機組合作為對照。
- **比較的策略**：目前配置、最小變異（保守）、最大夏普（穩健）、風險平價、等權重、前緣高報酬端（積極）。
- **分析內容**：
  - 每個策略的權重與風險貢獻。
  - 調整到目標配置所需的權重與金額。
  - 所選商品兩兩之間的報酬相關係數。
  - 歷史回測（每日再平衡）。
- **組合診斷**：集中度（HHI）、主要風險來源、相關性，以及是否位於效率前緣下方。
- **相關性的計算方式**：比較分析頁與投資組合的波動也用同樣的算法。各檔自己的波動一律用日報酬。
  - 全部是台股，或全部是美股（都含 ETF 與指數）：用日報酬。
  - 其他組合，例如台股加美股、含加密貨幣或期貨：用 5 個交易日的報酬。台股收盤比美股早十幾個小時，用日報酬會低估跨市場的相關性、高估分散效果。
- **幣別換算**：價格先換成使用者的基準幣別再計算，報酬與波動包含匯率變化。

### 投資組合的幣別與除權息
- **基準幣別**（「設定」頁，可選 TWD、USD、JPY、EUR、HKD，預設 TWD）：總成本、總市值、損益、權重、組合波動與夏普值、穿透分析、資產配置都先換算再加總。
  - 匯率用 yfinance 貨幣對（例如 `USDTWD=X`），和行情一樣快取；找不到時改用反向貨幣對。以輔幣報價的商品（倫敦 `GBp`）會先換成主幣。
  - 以前台幣和美元持倉的數字會直接相加，總值與權重都會失真。
  - 限制：持倉沒有記錄買進日與當時匯率，成本以目前匯率換算，損益不含匯率變化。查不到匯率的持倉不計入總值，畫面會提示。
- **除權息行事曆**：持倉與觀察清單中的台股（含 ETF 收益分配），過去 30 天到未來 90 天，附持有股數與預估可領現金（現金股利 × 股數）。市場概況頁另有全市場近兩週的除權息。
  - 來源：TWSE `TWT48U_ALL`、TPEx `tpex_exright_prepost` 除權息預告表。海外商品沒有官方的預告資料來源，未列入。

### 台股籌碼（個股頁「籌碼」分頁、市場概況頁排行）
- **三大法人買賣超**（外資含陸資與外資自營商、投信、自營商）與**融資融券餘額**，單位一律為張。
  - 個股頁：近 20 日合計、外資／投信連買連賣天數、融資 20 日變化、券資比，以及 60 日的每日買賣超與融資餘額圖。
  - 市場概況頁：當日或近 5 日的法人買超、賣超排行（可切換外資、投信、自營商、合計）。
- **來源**：上市為 TWSE `fund/T86`、`marginTrading/MI_MARGN`（可指定日期，依交易日曆回補約 3 個月，每輪最多 8 次查詢、間隔 3 秒）；上櫃為 TPEx OpenAPI（只有最新一天，從開始抓取起累積）。
  - 法人約 16:30、資券約 21:00 公布，同一天的資料可能分兩輪補齊。保留 400 天。
  - 上市資料少於 500 檔時視為不完整，不寫入並記錄資料驗證錯誤。

### 轉場與動畫
- 換頁時淡入加上滑動，卡片和表格列依序浮現。
- 數字從 0 跑到目標值，評分儀表和長條會逐漸展開。
- 分頁分兩層：第一層是主題（網址 `?tab=`），同一主題的不同資料用第二層按鈕切換（`&view=`）。例如市場概況是總覽／美國市場／台股市場／新聞，「美國市場」裡再切換國債殖利率與類股表現。
- 分頁有滑動指示條；載入中顯示骨架閃爍和頂端進度條。
- 作業系統設定「減少動態效果」時，所有動畫自動關閉。

### ETF 成分股與比較（「ETF 比較」頁）
- **自動抓取**：前十大持股、產業配置、資產類別、內扣費用、規模、周轉率（yfinance）。觀察清單中的 ETF 每天由爬蟲更新。
- **台股 ETF 持股張數**：向投信抓取全基金持股的股數，不抓比例。觀察清單與投資組合中的台股 ETF 在每個交易日收盤後更新。

  | 投信 | 來源 |
  |---|---|
  | 元大 | 官方 PCF API（全基金股數；沒有時由申購基數推算） |
  | 統一 | 基金頁內嵌的持股資料 |
  | 群益 | 官方 ETF API |
  | 富邦 | 持股明細頁 |
  | 凱基 | 基金頁持股表 |
  | 永豐 | 現金申購買回清單頁（全基金股數與流通單位數） |

  - **張數變化拆成兩部分**：
    - 被動：申購買回造成的增減，等於前期張數 × 單位數變化率。
    - 主動：總增減扣掉被動部分，代表經理人實際的買賣。
    - 可與前 1、5、20 期比較。
  - **權重**：以「張數 × 收盤價 ÷ 基金規模」換算，所以槓桿 ETF 的現金與期貨部位不會被算成股票。
  - **完整持股的用途**：重疊度、穿透分析、持股查詢都改用完整持股，不再只看前十大。
  - **能完整抓就完整比較**：不在觀察清單的 ETF，只要投信支援，比較或查詢時也會當場抓完整持股。
    - 首次約需數秒，之後讀快照；快照超過 20 小時會更新，抓取失敗則一小時內不重試。
    - 「成分股對照」列出所有成分股，以及每檔 ETF 的權重與張數，可切換「只看共同持有」。
    - 重疊度矩陣同時顯示共同持有的檔數。
  - **產業配置變化**：兩期都用同一個最新收盤價計算，排除股價漲跌的影響。
  - **尚未支援**：我們不偽裝成瀏覽器、也不繞過機器人防護。這些 ETF 仍使用 Yahoo 前十大比例。
    - 國泰：網站拒絕自動化存取（HTTP 403）。
    - 中信：網站有 Imperva（Incapsula）機器人防護。
    - 證交所「ETF 申贖資訊及即時淨值揭露專區」只有單位數與淨值，ETF e添富也沒有持股，沒有可替代的官方彙整來源。
  - **主動式 ETF 經理人動向**（ETF 比較頁）：所有投信支援的主動式 ETF 每天抓完整持股，比較最新兩期的「主動」加減碼（已扣除申贖的被動增減），彙整成「幾檔主動式 ETF 同時加碼／減碼同一檔股票」的排行。
- **ETF 申贖張數**：每日已發行單位數的增減（MIS `all_etf.txt` 的 `d` 欄位），1 張 = 1,000 單位。
  - 每檔 ETF 有每日申贖圖與近 5、20 日合計。
  - 市場概況頁有全市場淨申購、淨買回排行。
  - 證交所只提供當天的增減，歷史從開始抓取那天起逐日累積。
- **比較 2–5 檔 ETF**：持股重疊度矩陣、成分股對照表、產業配置圖、累積績效與風險報酬，並自動給出結論（重疊過高、費用差異、集中度）。
- **持股查詢**：查一檔股票被哪些 ETF 持有。台股 ETF 顯示持有張數、最近一期的主動增減，以及所有 ETF 合計持有張數。
- **穿透分析**（投資組合頁）：把 ETF 拆成成分股，與直接持股合併，算出實際曝險與重複持有。
- **台股 ETF 官方資料**（臺灣證券交易所，上市與上櫃皆有，爬蟲每 6 小時更新）：

  | 來源 | 內容 |
  |---|---|
  | TWSE OpenAPI `t187ap47_L` | 基金類型、追蹤指數、成立與上市日、經理人、是否含國外成分 |
  | ETF e添富 | 發行投信、受益人數 |
  | MIS `all_etf.txt` | 已發行單位數與當日增減（申贖）、淨值、預估淨值、折溢價（規模 = 單位數 × 淨值） |
  | TWSE `STOCK_DAY_ALL`、TPEx 每日收盤行情 | 交易簡稱（名稱優先來源）、收盤價（持股市值） |
  | TWSE `t187ap03_L`、TPEx `mopsfin_t187ap03_O` | 上市櫃公司產業別 |
  | TWSE `MI_INDEX` | 產業類股指數（產業趨勢評分與回測；逐步回補約 2 年，每輪 25 天，約 10 小時補齊） |
  | ETF 分配收益 | 近 12 次配息的除息日、發放日、金額；計算近 12 個月殖利率 |

  - 台股 ETF 的名稱、發行投信、規模以官方資料為準；觀察清單的子類型也會以官方「基金類型」補上。
  - 債券 ETF 等 Yahoo 沒有成分股的台股 ETF，仍可查詢與比較（重疊度以 0 計並提示）。
  - 只輸入代號（例如 `00679B`）即可，會自動對應到上市 `.TW` 或上櫃 `.TWO`。
- **資料限制**：TWSE／TPEx 不公布 ETF 成分股。沒有投信持股張數的 ETF（美股 ETF、尚未支援的投信）只有 Yahoo 前十大持股，畫面上有標示。
- **資料驗證**（[app/crawler/validate.py](backend/app/crawler/validate.py)）：每次抓到資料都會先檢查。
  - **錯誤**：不寫入，保留舊資料。例如：
    - 持股數為負
    - 持股家數單日驟減一半以上，通常是網站改版造成解析錯誤
    - 持股市值與基金規模差太多，通常是股數單位錯誤
  - **警告**：照常寫入，但會記錄。例如：
    - 折溢價超過 5%
    - 官方的申贖增減與單位數差額不符
    - 名稱沒有清乾淨
    - 資料超過 7 天沒更新
  - **綜合評價**：每次算完都檢查總分與各面向分數在 0～100、權重合計為 1。不通過代表程式有錯，記為錯誤，畫面照常顯示。
  - 結果顯示在「系統狀態」頁。近 24 小時出現錯誤時會觸發 `DataQualityErrors` 告警。

### 外觀
- **主題**：跟隨系統、淺色、深色三種模式，可選 5 種強調色。切換時顏色平滑過渡，載入前就套用，不會閃白。
- **漲跌色**：紅漲綠跌（台股）或綠漲紅跌（美股）。
- **版面**：左側導覽列可收合；手機上改成側滑選單。
- **新版本提示**：部署新版本後，頁面會提示重新整理。

### 其他功能
- **比較分析**：最多 8 檔商品的累積績效、報酬相關係數矩陣、風險指標對照。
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

主要資料表：`users`（含基準幣別）、`watchlist_items`、`assets`、`price_bars`、`holdings`、`audit_logs`、`news_articles`、`market_indicators`、`analyst_snapshots`、`etf_profiles`、`tw_etf_info`、`tw_etf_flows`（每日申贖）、`tw_securities`（台股簡稱、收盤價、產業別）、`tw_industry_index`、`etf_holding_snapshots`／`etf_holding_lines`（ETF 持股張數）、`tw_chips`（三大法人與融資融券）、`tw_dividend_events`（除權息預告）、`rating_calibration`（評分回測）、`data_quality_issues`、`crawl_runs`、`alerts`（Alertmanager 送來的告警）。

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
    main.py          進入點、/api/health、錯誤處理
    security.py      bcrypt、JWT、get_current_user、登入鎖定
    audit.py         記錄所有 API 輸入的 ASGI 中介層
    i18n.py          依 Accept-Language 翻譯後端文字（locales/en.json、ja.json）
    errors.py        錯誤訊息（狀態碼說明、例外改寫、輸入驗證）
    alerts.py        接收與轉發告警；metrics.py：Prometheus 指標
    models.py        SQLAlchemy 模型
    routers/         auth / assets / analysis / portfolio / market / etf / tw / ops / audit
    services/        market_data（行情來源）、prices（DB 快取）、classify（商品類型）、analytics（指標計算）、
                     rating（綜合評價）、risk（多期間風險）、optimizer（效率前緣）、calibration（評分回測校準）、
                     sector（產業門檻與產業趨勢）、holdings（ETF 持股張數分析）、chips（籌碼）、fx（匯率）
    crawler/         feeds（RSS）、sentiment（情緒分數）、market（市場概況、分析師預期）、jobs（爬蟲工作）、
                     etf（ETF 成分股）、twse（台股 ETF 官方資料與申贖）、tw_market（台股簡稱、收盤價、產業別、類股指數）、
                     tw_chips（法人與資券）、tw_dividends（除權息）、holdings/（各投信持股張數）、
                     validate（資料驗證）、http（請求間隔與 User-Agent）
    tools/           rating_backtest（評分回測）、seed_demo（開發用示範資料）
    worker.py        爬蟲排程主程式
  migrations/        Alembic 遷移
  tests/             pytest（認證、資料隔離、輸入紀錄、爬蟲、指標、API、持股張數、產業評分、資料驗證、多語）；
                     samples/ 為投信回應樣本；test_live_sources.py 連線到真實資料來源（需 RUN_LIVE=1）
frontend/
  src/auth.tsx       登入狀態（AuthContext）
  src/i18n.tsx       介面多語（src/locales/en.json、ja.json）；scripts/i18n-check.mjs 建置時檢查漏翻
  src/pages/         Login / Market（market/ 各分頁）/ Watchlist / AssetDetail（asset/ 各分頁）/ Compare / Etf / Portfolio /
                     Allocation / Activity / System / Settings（登入後才載入，圖表套件不跟著登入頁下載）
docker-compose.yml   caddy / frontend / backend / crawler / db / backup，監控在 monitoring profile，
                     上傳 GitHub 備份在 backup-github profile
.github/workflows/   ci.yml、cd.yml、live-sources.yml
loadtest/            Locust 高壓測試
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
| backup | 每日 `pg_dump` 備份到 `backups/`（保留 14 份），寫出備份指標 | — |
| backup-github | 選用：把每日備份加密後上傳到私人 GitHub 倉庫（`backup-github` profile，設定後才啟動） | — |
| prometheus / alertmanager / grafana / node-exporter / postgres-exporter | 監控與告警（`monitoring` profile） | Grafana 經 Caddy 的 `/grafana/` |

### 1. 初次設定（一次）

```bash
git clone https://github.com/mlb72938/Project.git ~/Project && cd ~/Project
./scripts/setup-vm.sh        # 安裝 Docker、開防火牆 22/80/443，建立 /opt/finanalyzer，產生含隨機密碼的 .env
# 重新登入讓 docker 群組生效
cd /opt/finanalyzer && make up
```

- 正式環境在 `/opt/finanalyzer`；平常開發在 `~/Project`，用 `make dev` 一鍵啟動（見下方「開發環境」）。
- 瀏覽 `.env` 中的 `PUBLIC_URL`，例如 `https://192.168.56.10`。
- Grafana 在 `PUBLIC_URL/grafana/`，帳號 `admin`，密碼在 `.env` 的 `GRAFANA_ADMIN_PASSWORD`。

#### 開發環境

```bash
make dev        # 開發資料庫（5434）＋遷移＋示範資料＋後端（8001）＋前端（5174）
                # 開啟 http://localhost:5174，帳號 demo，密碼 demo-pass-123
make dev-down   # 停止（開發資料庫的資料保留）；make dev-reset 清空開發資料庫
```

- 開發資料庫是獨立的 compose 專案 `fin-analyzer-local`，帳密固定為開發用、不讀 `.env`；後端預設 demo 行情（`MARKET_DATA_PROVIDER=yfinance make dev` 改用真實行情）。
- 前端在容器裡執行，Node 版本與正式映像相同（取自 `frontend/Dockerfile`）。也可以分開在前景執行：`make backend-dev`、`make frontend-dev`、`make crawler-dev`。
- 開發機與正式環境是同一台 VM 時，**不要在 ~/Project 執行 `make up`、`make stop`、`make reset-db`**：compose 專案名稱和正式環境一樣，會動到正式容器與資料。

### 2. HTTPS

| 情境 | `.env` 設定 | 憑證 |
|---|---|---|
| 區網或 VM IP（預設） | `PUBLIC_URL=https://<VM IP>`，`TLS_MODE=internal` | Caddy 內建 CA 簽發。執行 `make trust-ca` 取得 `caddy-root.crt`，匯入電腦的「受信任的根憑證」後，瀏覽器就不會警告 |
| 內網機器 + DuckDNS 免費網域 | `PUBLIC_URL=https://<名稱>.duckdns.org`，`TLS_MODE=duckdns`，`DUCKDNS_TOKEN`，`ACME_EMAIL` | Let's Encrypt 正式憑證，以 DNS 驗證，不需要對外開放連接埠 |
| 公開網域 | `PUBLIC_URL=https://fin.example.com`，`TLS_MODE=acme`，`ACME_EMAIL` | Let's Encrypt，HTTP 驗證（需要 80 與 443 對外可達）。舊寫法 `TLS_MODE=you@example.com` 仍可使用 |

Caddy 使用官方映像加上 DuckDNS 模組（[caddy/Dockerfile](caddy/Dockerfile)），部署時在 VM 上建置，第一次與升級 Caddy 時約需 3～5 分鐘，建置期間網站照常運作。

#### 改用 DuckDNS 正式憑證

1. 到 [duckdns.org](https://www.duckdns.org) 登入，新增一個子網域（例如 `finapp`），`current ip` 填 VM 的內網 IP（例如 `192.168.56.10`），記下頁面上的 token。
2. 編輯 VM 上的 `/opt/finanalyzer/.env`：
   ```bash
   PUBLIC_URL=https://finapp.duckdns.org
   TLS_MODE=duckdns
   DUCKDNS_TOKEN=<DuckDNS 的 token>
   ACME_EMAIL=<你的 Email>
   ```
3. 重新部署目前版本，讓 Caddy、後端（CORS）、Grafana 套用新網址：`./scripts/deploy.sh $(cat .deploy/current)`。
   - Caddy 會向 DuckDNS 寫入驗證用的 TXT 紀錄並取得憑證（約 1～2 分鐘），之後每 60 天左右自動續期。
   - 查看進度：`docker compose logs -f caddy`，出現 `certificate obtained successfully` 即完成。
4. 改用 `https://finapp.duckdns.org` 開啟網站，瀏覽器不再出現憑證警告。原本的 `https://<VM IP>` 不再提供服務。
5. 選做：GitHub repo 變數 `PUBLIC_URL` 一併改成新網址（CD 部署頁面顯示的連結）。

注意事項：
- 網域解析到內網 IP，只有同一個區網內的裝置能連線；外出時需要 VPN。
- 部分路由器有「DNS rebinding 防護」，會擋掉解析到內網 IP 的公開網域，造成網域連不上。可在路由器將 `duckdns.org` 加入例外，或在電腦的 hosts 檔加入 `192.168.56.10 finapp.duckdns.org`。
- 設定不完整（沒有 token，或 `ACME_EMAIL` 仍是 `admin@localhost`）時 Caddy 不會啟動，部署的冒煙測試會失敗並自動回滾，`docker compose logs caddy` 會顯示缺少的設定。

### 3. 自動部署到 VM

1. GitHub repo → Settings → Actions → Runners → **New self-hosted runner**，複製 token。
2. 在 VM 上安裝 runner：`./scripts/install-runner.sh <token>`。它會以系統服務執行，並帶有 `finanalyzer` 標籤。
3. repo → Settings → Secrets and variables → Actions → **Variables** 新增：
   - `ENABLE_VM_DEPLOY=true`
   - `PUBLIC_URL=https://<VM IP>`
   - 選填 `DEPLOY_DIR`，預設 `/opt/finanalyzer`
   - 選填 `DEPLOY_MODE=release`：只部署正式版（合併 release PR 的 commit）。預設是每次 main 成功都部署。
4. 之後每次推送到 main：CI 通過 → 建置映像 → runner 在 VM 執行 `scripts/deploy.sh`。發佈正式版也走同一條路，CI 沒過就不會部署。
   - 部署流程：拉新映像 → 啟動並等健康檢查 → 經 HTTPS 做冒煙測試。
   - **任何一步失敗都會自動回滾到上一個版本**。
   - 部署紀錄在 GitHub 的 Environments → production。
   - 換新容器前，舊容器的日誌會存到 `/opt/finanalyzer/.deploy/logs/`（最近 10 份，用 `zcat` 查看）。
5. 手動回滾：Actions → CD → Run workflow，填入要部署的映像標籤（例如 `1.1.0`）；或在 VM 執行 `make rollback`。

### 4. 監控與告警

- **指標來源**：
  - 後端 `/metrics`：每條路由的請求數、延遲分布、5xx，以及爬蟲距上次成功的時間、失敗次數、使用者數、DB 狀態。
  - Caddy、主機（CPU、記憶體、磁碟）、PostgreSQL。
- **Grafana**：自動載入「FinAnalyzer 服務監控」儀表板，4 組共 23 個圖表（含資料驗證問題、距上次備份、備份大小與份數）。
- **14 條告警規則**（[deploy/prometheus/alerts.yml](deploy/prometheus/alerts.yml)）：
  - 可用性：後端停止、其他監控目標斷線、資料庫斷線
  - API：5xx 比例 > 5%、p95 延遲 > 2 秒
  - 爬蟲：超過 3 小時沒有成功、24 小時內失敗 ≥ 6 次、資料驗證失敗（`finapp_data_quality_issues_24h`）
  - 美國國債殖利率與台股的每日工作不適用「3 小時沒有成功」告警。台股的每日工作（證券、ETF 官方資料、類股指數、籌碼、除權息、持股張數）在收盤後 17:30 與 20:30 各更新一次；每週的評分回測也不適用這個告警。
  - 主機：CPU > 90%、記憶體 < 10%、磁碟 < 10%
  - 備份：超過 26 小時沒有成功備份（`BackupStale`）、找不到備份指標（`BackupMissing`）、GitHub 上的備份超過 30 小時沒有更新（`BackupGithubStale`，有設定才適用）
- **設定檔更新**：Prometheus、Alertmanager、Caddy 的設定以目錄掛載，`scripts/deploy.sh` 部署成功後重新載入，並檢查 Prometheus 載入的告警規則數與 `alerts.yml` 一致。
  - 以前掛載單一檔案，部署時 `git checkout` 換掉檔案後，容器仍看到舊檔：正式環境的告警規則停在 10 條，`DataQualityErrors` 與備份告警都沒有生效。
  - Caddy 重新載入時透過 [deploy/caddy/env.sh](deploy/caddy/env.sh) 帶入 `DEFAULT_SNI`，與啟動時一致（少了它，用 IP 連線會出現 TLS 錯誤）。
- **告警規則測試**：規則附有 promtool 單元測試（[alerts.test.yml](deploy/prometheus/alerts.test.yml)），CI 每次都會跑。
- **告警流向**：Alertmanager → 後端 `/api/ops/alerts`（Bearer token 驗證）→ 存入資料庫，顯示在「系統狀態」頁。
  - 頁面顯示前會向 Alertmanager（`ALERTMANAGER_URL`，compose 已設定）確認告警還在觸發，因為「已恢復」的通知可能在部署重啟時漏掉。連不上時照資料庫的紀錄顯示。
  - 在 `.env` 設定 `ALERT_DISCORD_WEBHOOK`，或 `ALERT_TELEGRAM_TOKEN` 加 `ALERT_TELEGRAM_CHAT_ID`，就會同步推播。

### 5. 資料庫備份與還原

- **每日備份**：`backup` 服務（與 db 同版本的 `postgres:16-alpine`）每 10 分鐘檢查一次，最新的每日備份超過 24 小時就執行 `pg_dump`。容器重啟或 VM 關機後會自動補上。
  - 檔案在部署目錄的 `backups/daily-<UTC 時間>.dump`（壓縮的 custom 格式），寫入後以 `pg_restore --list` 驗證可讀，保留 14 份。
  - 檔案權限 600，擁有者是部署使用者，可直接複製到其他機器保存。要自動存一份到 VM 以外的地方，見下方「GitHub 備份」。
  - 指標經 node-exporter textfile collector 輸出：`finapp_backup_last_success_timestamp_seconds`、`finapp_backup_size_bytes`、`finapp_backup_files`。
- **部署前備份**：`scripts/deploy.sh` 在部署前先備份一次（`predeploy-*`，保留 5 份），新版本的 migration 出問題時可以還原。備份失敗就不部署；緊急時可用 `SKIP_BACKUP=1` 略過。
- **手動備份**：`make backup`（`manual-*`，保留 10 份）。
- **還原**：`make restore FILE=backups/daily-20261207T000000Z.dump`
  - 會要求輸入 `restore` 確認，接著先另外備份目前的資料（`prerestore-*`），停止 backend 與 crawler，以單一交易執行 `pg_restore --clean`（失敗時資料庫維持原狀），再啟動服務。
  - 舊備份會在 backend 啟動時自動套用 migration，升級到目前的資料表結構。
  - CI 的冒煙測試每次都會演練一次：備份 → 新增帳號 → 還原 → 確認還原前的帳號可登入、之後新增的帳號已消失。
- **GitHub 備份（選用）**：每天自動把最新的每日備份加密（GPG，AES-256），上傳到私人倉庫，只保留最近 7 份。VM 整台壞掉時可以從那裡抓回來。
  1. 建立私人倉庫：`gh repo create finanalyzer-backup --private`。備份含帳號、Email、密碼雜湊與持倉，設定時會檢查，公開倉庫不能用。
  2. 在部署目錄執行 `make setup-github-backup`，輸入加密密碼（至少 16 個字元），會立即上傳第一份。需要 `gh` 已登入。
  3. **把加密密碼另外存在 VM 以外的地方**，例如密碼管理器。遺失後備份無法解開。
  - 下載：`make fetch-backup` 抓最新一份並解密到 `backups/github-*.dump`，再用 `make restore` 還原。`FILE=list` 列出現有檔案，`FILE=<檔名>` 指定其中一份。
  - 新機器：先完成「初次設定」，再執行 `gh auth login && gh auth setup-git`，然後 `make fetch-backup REPO=https://github.com/<帳號>/finanalyzer-backup.git`，依提示輸入加密密碼。
  - 設定存在 `.backup-github/`（只有部署使用者可讀、不進版控）。上傳用的 deploy key 只能存取這個倉庫。換密碼：刪除 `.backup-github/passphrase` 後重新設定，之前上傳的檔案仍要用舊密碼解開。
  - 停用：`docker compose rm -sf backup-github`，再刪除 `.backup-github/` 與 `backups/metrics/backup_github.prom`。
  - `.env` 不在備份內，新機器會產生新的；還原後所有人需要重新登入。
- 環境變數（`.env`，選填）：`BACKUP_DIR`（預設 `./backups`）、`BACKUP_KEEP`（14）、`BACKUP_INTERVAL_HOURS`（24）。

### 6. 版本號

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
make dev           # 一鍵啟動開發環境（示範資料）；make dev-down 停止
make status        # 服務狀態與部署版本
make logs          # 所有服務日誌（make crawler-logs 只看爬蟲）
make deploy TAG=1.2.0
make rollback
make smoke         # 經 HTTPS 冒煙測試
make check-infra   # 用官方映像驗證 compose、Caddy、Prometheus、Alertmanager 設定
make test / make lint
make backup        # 立即備份資料庫；make restore FILE=backups/xxx.dump 還原（會先確認並自動備份）
make setup-github-backup  # 設定每天上傳加密備份到私人 GitHub 倉庫；make fetch-backup 下載並解密
make test-live     # 連線到 TWSE、TPEx、各投信的契約測試（也會在每個交易日晚上由 live-sources.yml 執行）
make loadtest HOST=http://127.0.0.1:8765 USERS=100 SPAWN=10 DURATION=10m   # 高壓測試，見下方
```

### 高壓測試

[loadtest/locustfile.py](loadtest/locustfile.py) 模擬一般使用者。情境比重：瀏覽 40%、分析 30%、ETF 20%、投資組合 10%。通過標準與告警一致：p95 < 2 秒、失敗率 < 1%，未通過時結束碼為 1。

- **在獨立環境執行**：後端設 `MARKET_DATA_PROVIDER=demo`，避免對 Yahoo、TWSE、投信網站送出流量；不要對正式環境施壓。
  - 正式環境與開發共用同一台 2 核 VM 時，完整的加壓測試請改在另一台機器上執行。
- **2026-12 在 1 個 CPU 核心、單一 uvicorn worker 上量到的結果**：
  - 單一請求的服務時間：綜合評價約 75 ms（加快取前約 200 ms）、ETF 比較約 120 ms、資產配置約 120 ms、持股張數與申贖約 20 ms。
  - 10 人同時使用：p95 280 ms，沒有失敗。
  - 25 人同時使用：約 15 req/s 時 CPU 滿載，p95 約 1 秒；註冊（bcrypt）集中發生時延遲最高。
- **測試找到並已修正**：
  - 兩個請求同時新增同一檔商品時，第二個會回 500；現在改用已建立的那一筆。
  - 評分走勢每次都重算，占綜合評價約 90% 的時間；現在依最後一根 K 棒快取。

### 評分回測

```bash
cd backend && uv run python -m app.tools.rating_backtest --weeks 104
```

讀取資料庫已快取的真實行情（排除模擬資料），計算每週技術面分數、各技術面向與產業趨勢分數對未來 21 日、63 日報酬的排序相關（IC），並分成高、中、低分三組比較。計算邏輯與爬蟲每週的自動校準相同（見「綜合評價」的回測校準）。

- **限制**：基本面與估值沒有歷史快照，產業門檻本身無法回測。
- **調整前請先累積樣本**：樣本少時結果只供參考，調整權重或門檻前應累積更多商品與期間。

> **從舊版本升級**：後端容器啟動時會自動套用尚未執行的 Alembic 遷移（目前到 0010），新增資料表和欄位，資料保留。

## API 一覽

除了 `/api/health` 和 `/api/auth/register`、`/api/auth/login` 之外，其他 API 都要帶 `Authorization: Bearer <token>`。

| Method | Path | 說明 |
|---|---|---|
| GET | `/api/health` | 健康檢查 |
| POST | `/api/auth/register` | 註冊，回傳 token |
| POST | `/api/auth/login` | 登入，回傳 token（連續輸錯 5 次鎖定 15 分鐘，回 429） |
| POST | `/api/auth/password` | 變更密碼（body：`current_password`、`new_password`），回傳新 token；舊 token 失效 |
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
| GET | `/api/portfolio` | 投資組合總覽（換算成基準幣別，附使用的匯率） |
| GET | `/api/portfolio/dividends?days=90&past=30` | 持倉與觀察清單中台股的除權息，附預估可領現金 |
| POST | `/api/portfolio/holdings` | 新增持倉 |
| PATCH / DELETE | `/api/portfolio/holdings/{id}` | 修改或刪除持倉 |
| GET | `/api/market/overview` | 市場概況（指數、利率、產業、重點摘要） |
| GET | `/api/market/news?category=industry&tag=半導體&q=` | 新聞（category 可選 market、industry、symbol） |
| GET | `/api/market/news/tags` | 新聞標籤清單 |
| GET | `/api/market/expectations/{symbol}` | 分析師預期 |
| POST | `/api/market/crawl?symbol=` | 手動觸發爬蟲（背景執行） |
| GET | `/api/market/crawl-runs` | 爬蟲執行紀錄 |
| PATCH | `/api/auth/me` | 更新 Email、投資屬性（`risk_profile`）、基準幣別（`base_currency`） |
| GET | `/api/etf/{symbol}` | ETF 成分股、產業、費用率 |
| POST | `/api/etf/compare` | 比較 2–5 檔 ETF（重疊度、成分股、產業、績效） |
| GET | `/api/etf/holders/{stock}` | 哪些 ETF 持有某檔股票（台股 ETF 含持有張數與主動增減） |
| GET | `/api/etf/{symbol}/holdings?compare=1` | 台股 ETF 完整持股張數、與前 N 期比較（主動／被動）、產業配置變化 |
| GET | `/api/etf/{symbol}/flows?days=60` | 台股 ETF 每日申贖張數 |
| GET | `/api/etf/flows/top?side=create&by=lots` | 最新一個交易日的申購（create）或買回（redeem）排行 |
| GET | `/api/etf/active-moves?limit=20` | 主動式 ETF 經理人動向：多檔同時加碼／減碼的股票 |
| GET | `/api/tw/chips/{symbol}?days=60` | 台股三大法人買賣超與融資融券（張） |
| GET | `/api/tw/chips/top?by=foreign&side=buy&days=1` | 法人買賣超排行（by：foreign、trust、dealer、total） |
| GET | `/api/tw/dividends?days=30` | 全市場未來 N 天的除權息預告 |
| GET | `/api/portfolio/lookthrough` | 持倉穿透分析 |
| GET | `/api/version` | 版本（公開） |
| GET | `/api/ops/status` | 系統狀態、爬蟲、觸發中告警、近 24 小時資料驗證問題 |
| GET / POST | `/api/ops/alerts` | 告警紀錄 / Alertmanager webhook |

## DevOps 流程

設計決策、事故與修正、資料回補狀態記錄在 [docs/DEVLOG.md](docs/DEVLOG.md)（開發者日誌），每個 PR 在同一個 PR 裡補一筆。

| 工作流程 | 觸發 | 內容 |
|---|---|---|
| [ci.yml](.github/workflows/ci.yml) | push、PR | 後端 ruff、Alembic 檢查、pytest on PostgreSQL；前端 tsc 與 build；**infra**：compose、promtool（設定與告警規則測試）、amtool、caddy validate、Grafana JSON、shellcheck；**整套系統冒煙測試**：經 HTTPS 註冊與分析、Prometheus 有抓到後端、送出測試告警並確認後端有收到、Grafana 可用 |
| [cd.yml](.github/workflows/cd.yml) | CI 成功、正式版發佈、手動 | 建置並推送映像到 GHCR（`sha-*`、`main`、`X.Y.Z`、`latest`），再由 self-hosted runner 部署到 VM（含冒煙測試與自動回滾）。正式版發佈時只建置映像，等 main 的 CI 通過後才部署 |
| [live-sources.yml](.github/workflows/live-sources.yml) | 每個交易日 20:45（台北）、手動 | 連線到 TWSE、TPEx、各投信的契約測試；來源改版時提早發現 |
| [release.yml](.github/workflows/release.yml) | push main | release-please 自動維護版本號、CHANGELOG、Release PR；發佈時呼叫 CD 建置 `X.Y.Z` 與 `latest` 映像（不部署） |
| Dependabot | 每週（Docker、Actions 每月） | Python、npm、Docker（含 Caddy 與 docker-compose.yml 的監控映像）、Actions 相依套件更新。PostgreSQL 主要版本要搬移資料，不自動開 PR |

## Podman

```bash
sudo apt install -y podman podman-compose
podman-compose up -d --build
```
