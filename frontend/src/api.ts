import { bigNumber, getLang, tk, translated } from "./i18n";
import { errorMessage, networkError } from "./errors";

export type Period = "3mo" | "6mo" | "1y" | "2y" | "5y";

export type AssetType = "stock" | "etf" | "crypto" | "fund" | "index" | "fx" | "futures" | "other";

export const TYPE_LABEL: Record<string, string> = translated({
  stock: tk("股票"),
  etf: "ETF",
  crypto: tk("加密貨幣"),
  fund: tk("基金"),
  index: tk("指數"),
  fx: tk("匯率"),
  futures: tk("期貨"),
  other: tk("其他"),
});

/** 台股 ETF 子類型（後端以中文代碼回傳） */
export const SUBTYPE_LABEL: Record<string, string> = translated({
  主動式: tk("主動式"), // i18n-ignore
  債券: tk("債券"), // i18n-ignore
  槓桿: tk("槓桿"), // i18n-ignore
  反向: tk("反向"), // i18n-ignore
  "期貨/商品": tk("期貨/商品"), // i18n-ignore
  國外: tk("國外"), // i18n-ignore
  國內: tk("國內"), // i18n-ignore
});

export interface Asset {
  id: number;
  symbol: string;
  name: string;
  asset_type: string;
  /** 子類型，例如台股 ETF 的槓桿、反向、債券、主動式 */
  asset_subtype: string;
  exchange: string;
  /** auto = 由資料來源或代號規則判斷；user = 使用者指定；default = 無從判斷 */
  type_source: string;
  currency: string;
  data_source: string;
  updated_at: string | null;
  last_close: number | null;
  change_pct: number | null;
}

export interface Metrics {
  last_close: number;
  period_return: number;
  annualized_return: number;
  annualized_volatility: number;
  sharpe_ratio: number;
  sortino_ratio: number;
  calmar_ratio: number;
  max_drawdown: number;
  var_95: number;
  beta: number | null;
}

export interface IndicatorPoint {
  date: string;
  open: number | null;
  high: number | null;
  low: number | null;
  close: number;
  volume: number | null;
  sma20: number | null;
  sma60: number | null;
  ema12: number | null;
  ema26: number | null;
  bb_upper: number | null;
  bb_lower: number | null;
  rsi14: number | null;
  macd: number | null;
  macd_signal: number | null;
  macd_hist: number | null;
  k: number | null;
  d: number | null;
  willr14: number | null;
  atr14: number | null;
  adx14: number | null;
  plus_di: number | null;
  minus_di: number | null;
  cci20: number | null;
  obv: number | null;
  mfi14: number | null;
  roc12: number | null;
  bias20: number | null;
}

export interface Analysis {
  symbol: string;
  period: Period;
  data_source: string;
  metrics: Metrics;
  signals: string[];
  series: IndicatorPoint[];
}

export interface CompareResult {
  symbols: string[];
  period: Period;
  normalized: Array<Record<string, number | string>>;
  correlation: Record<string, Record<string, number>>;
  metrics: Record<string, Metrics>;
}

export interface Holding {
  id: number;
  symbol: string;
  name: string;
  quantity: number;
  avg_cost: number;
  note: string;
  /** 價格、市值、成本、損益都是這個幣別；*_base 是換算成基準幣別後的金額 */
  currency: string;
  last_price: number | null;
  market_value: number | null;
  cost_basis: number;
  unrealized_pnl: number | null;
  unrealized_pnl_pct: number | null;
  fx_rate: number | null;
  market_value_base: number | null;
  cost_basis_base: number | null;
  unrealized_pnl_base: number | null;
  weight: number | null;
}

export interface PortfolioSummary {
  base_currency: string;
  fx_rates: Record<string, number>;
  missing_fx: string[];
  total_cost: number;
  total_value: number;
  unrealized_pnl: number;
  unrealized_pnl_pct: number;
  annualized_volatility: number | null;
  sharpe_ratio: number | null;
  holdings: Holding[];
}

export type RiskProfile = "conservative" | "balanced" | "aggressive";
export type BaseCurrency = "TWD" | "USD" | "JPY" | "EUR" | "HKD";

export interface User {
  id: number;
  username: string;
  email: string;
  risk_profile: RiskProfile;
  base_currency: BaseCurrency;
  created_at: string;
  last_login_at: string | null;
}

export interface TokenOut {
  access_token: string;
  user: User;
}

export interface AuditEntry {
  id: number;
  method: string;
  path: string;
  query: string;
  body: unknown;
  status_code: number;
  ip: string;
  user_agent: string;
  duration_ms: number;
  created_at: string;
}

export interface News {
  id: number;
  url: string;
  title: string;
  source: string;
  summary: string;
  category: string;
  tag: string;
  sentiment: number;
  published_at: string | null;
}

export interface MarketIndicator {
  symbol: string;
  name: string;
  category: string;
  last: number;
  change_1d: number | null;
  change_1w: number | null;
  change_1m: number | null;
  change_3m: number | null;
  change_ytd: number | null;
  spark: number[] | null;
  data_source: string;
  updated_at: string;
}

export interface MarketOverview {
  updated_at: string | null;
  highlights: string[];
  yield_spread_10y_3m: number | null;
  news_sentiment: number | null;
  indicators: MarketIndicator[];
}

export interface Expectations {
  symbol: string;
  data_source: string;
  fetched_at: string;
  data: Record<string, unknown>;
}

export interface CrawlRun {
  id: number;
  job: string;
  status: string;
  items: number;
  error: string;
  started_at: string;
  finished_at: string | null;
}

const TOKEN_KEY = "fa_token";
export const tokenStore = {
  get: () => {
    try {
      return localStorage.getItem(TOKEN_KEY);
    } catch {
      return null;
    }
  },
  set: (t: string | null) => {
    try {
      if (t) localStorage.setItem(TOKEN_KEY, t);
      else localStorage.removeItem(TOKEN_KEY);
    } catch {
      /* ignore */
    }
  },
};

// 進行中的請求數，用來顯示頂端載入進度條
let pending = 0;
const setPending = (delta: number) => {
  pending = Math.max(0, pending + delta);
  window.dispatchEvent(new CustomEvent("api:pending", { detail: pending }));
};

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  setPending(1);
  try {
    return await doRequest<T>(path, init);
  } finally {
    setPending(-1);
  }
}

async function doRequest<T>(path: string, init?: RequestInit): Promise<T> {
  const token = tokenStore.get();
  let res: Response;
  try {
    res = await fetch(path, {
      ...init,
      headers: {
        "Content-Type": "application/json",
        "Accept-Language": getLang(),
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
    });
  } catch (e) {
    if (e instanceof DOMException && e.name === "AbortError") throw e;
    throw new Error(networkError()); // 瀏覽器只回 "Failed to fetch"
  }
  if (res.status === 401 && !path.startsWith("/api/auth/")) {
    tokenStore.set(null);
    window.dispatchEvent(new Event("auth:logout"));
  }
  if (!res.ok) {
    // HTTP/2 沒有 statusText，原本的 `${status} ${statusText}` 只會剩下編號
    let body: unknown = null;
    try {
      body = await res.json();
    } catch {
      /* 非 JSON（例如 Caddy／nginx 的錯誤頁）：只用狀態碼的說明 */
    }
    throw new Error(errorMessage(res.status, body));
  }
  return (res.status === 204 ? undefined : await res.json()) as T;
}

const json = (method: string, body: unknown): RequestInit => ({
  method,
  body: JSON.stringify(body),
});

export interface HorizonRisk {
  horizon: string;
  label: string;
  days: number;
  total_return: number;
  annualized_return: number | null;
  volatility: number;
  downside_volatility: number;
  sharpe: number | null;
  sortino: number | null;
  max_drawdown: number;
  calmar: number | null;
  var_95: number;
  cvar_95: number;
  beta: number | null;
  correlation: number | null;
  win_rate: number | null;
  best_day: number | null;
  worst_day: number | null;
  rr: string;
  risk_level: string;
}

export interface RiskResult {
  symbol: string;
  benchmark: string | null;
  window: number;
  rr: string | null;
  risk_level: string | null;
  horizons: HorizonRisk[];
  rolling: Array<{ date: string; close: number | null; vol: number | null; sharpe: number | null; drawdown: number | null; beta?: number | null }>;
}

export interface Scenario {
  horizon: string;
  bear: number;
  base: number;
  bull: number;
  band_pct: number;
  prob_up: number | null;
  median_return: number | null;
  samples: number;
}

export interface CheckItem {
  label: string;
  ok: boolean | null;
}

export interface RatingResult {
  symbol: string;
  benchmark: string | null;
  confidence: { value: number; level: string; level_code?: string; notes: string[] };
  scenarios: Scenario[];
  suitability: { profile: string; rr: string | null; suitable: boolean | null; max_weight: number; message: string };
  checklist: { entry: CheckItem[]; exit: CheckItem[]; entry_passed: number; entry_known: number; exit_triggered: string[] };
  history: Array<{ date: string; score: number; close: number }>;
  score: number;
  rating: string;
  rating_code: "strong_bull" | "bull" | "neutral" | "bear" | "strong_bear";
  /** ic：回測中此面向分數與未來 63 日報酬的跨商品 IC；multiplier：回測校準後的權重倍數 */
  factors: Array<{ key: string; name: string; score: number | null; weight: number; comment: string; details: string[]; ic: number | null; multiplier: number }>;
  horizons: Array<{ key: string; label: string; score: number; rating: string; advice: string }>;
  /** 每週回測：沒有資料時為 null（尚未回測，評分僅供參考） */
  calibration: RatingCalibration | null;
  strengths: string[];
  risks: string[];
  missing: string[];
  /** 產業：個股套用的產業門檻；ETF 為依持股產業曝險 */
  sector: { key: string; label: string; profile: string; source: string } | null;
  plan: {
    close: number;
    support_20d: number;
    resistance_20d: number;
    support_60d: number;
    resistance_60d: number;
    atr: number | null;
    atr_pct: number | null;
    stop_loss: number | null;
    stop_loss_pct: number | null;
    max_position_pct: number | null;
    target_price: number | null;
  };
  disclaimer: string;
}

export interface FrontierPoint {
  ret: number;
  vol: number;
  sharpe?: number | null;
}

export interface StrategyPortfolio extends FrontierPoint {
  key: string;
  name: string;
  weights: Record<string, number>;
  risk_contrib: Record<string, number>;
  total_return: number;
  max_drawdown: number;
}

export interface OptimizeResult {
  symbols: string[];
  period: string;
  observations: number;
  start: string;
  end: string;
  max_weight: number;
  risk_free: number;
  base_currency: string;
  total_value: number | null;
  assets: Array<FrontierPoint & { symbol: string }>;
  frontier: FrontierPoint[];
  cloud: FrontierPoint[];
  portfolios: StrategyPortfolio[];
  backtest: Array<Record<string, number | string>>;
  correlation: Record<string, Record<string, number>>;
  advice: string[];
}

export interface VersionInfo {
  version: string;
  git_sha: string;
  uptime_seconds: number;
}

export interface AlertItem {
  id: number;
  name: string;
  severity: string;
  status: string;
  summary: string;
  description: string;
  labels: Record<string, string>;
  starts_at: string | null;
  ends_at: string | null;
  received_at: string;
}

export interface SystemStatus {
  version: string;
  git_sha: string;
  uptime_seconds: number;
  db_latency_ms: number;
  market_data_provider: string;
  crawl_jobs: Array<{ job: string; last_status: string | null; last_run: string | null; last_success: string | null; error: string }>;
  active_alerts: AlertItem[];
  notifications: string[];
  grafana_url: string;
  /** 近 24 小時的資料驗證問題（error 已阻擋寫入、保留舊資料） */
  data_quality: Array<{ dataset: string; rule: string; severity: "error" | "warning"; subject: string; message: string; created_at: string }>;
}

export interface EtfHolding {
  symbol: string;
  name: string;
  /** 台股 ETF：股數 × 收盤價 ÷ 基金規模；其他 ETF：Yahoo 前十大比例 */
  weight: number;
  shares?: number | null;
  /** 張（台股，1 張 = 1,000 股） */
  lots?: number | null;
}

/** 台股 ETF 官方資料（TWSE / TPEx） */
export interface TwEtf {
  code: string;
  /** 交易簡稱 */
  name: string;
  /** 法定全名 */
  full_name: string;
  market: "TWSE" | "TPEx" | string;
  category: string;
  index_name: string;
  issuer: string;
  manager: string;
  inception_date: string | null;
  listing_date: string | null;
  has_foreign: boolean | null;
  units: number | null;
  /** 當日申贖單位數（正 = 淨申購、負 = 淨買回） */
  units_change: number | null;
  nav: number | null;
  nav_estimate: number | null;
  price: number | null;
  /** 折溢價（%，例如 0.49 代表溢價 0.49%） */
  premium_pct: number | null;
  quote_date: string | null;
  aum: number | null;
  holders: number | null;
  dividends: { ex_date: string; pay_date: string | null; amount: number | null }[];
  dividend_12m: number | null;
  dividend_yield: number | null;
  fetched_at: string;
}

export interface EtfProfile {
  symbol: string;
  name: string;
  family: string;
  category: string;
  expense_ratio: number | null;
  total_assets: number | null;
  turnover: number | null;
  holdings: EtfHolding[];
  sector_weights: Record<string, number>;
  asset_classes: Record<string, number>;
  data_source: string;
  fetched_at: string;
  top10_weight: number | null;
  top1_weight: number | null;
  hhi_top10: number | null;
  tw: TwEtf | null;
  /** issuer = 投信公布的完整持股（張數）；yahoo = 前十大比例 */
  holdings_source: "issuer" | "yahoo";
  holdings_as_of: string | null;
}

export interface EtfFlowPoint {
  date: string;
  units: number;
  units_change: number | null;
  /** 申贖張數（正 = 淨申購） */
  lots_change: number | null;
  amount: number | null;
  nav: number | null;
  price: number | null;
  premium_pct: number | null;
  gap: boolean;
}

export interface EtfFlows {
  code: string;
  name: string;
  points: EtfFlowPoint[];
  lots_5d: number | null;
  lots_20d: number | null;
  units_lots: number | null;
}

export interface EtfFlowRank {
  code: string;
  symbol: string;
  name: string;
  date: string;
  lots_change: number;
  amount: number | null;
  units_lots: number;
  change_pct: number | null;
}

export interface EtfHoldingRow {
  code: string;
  symbol: string;
  name: string;
  kind: "stock" | "future" | "bond";
  unit: string;
  shares: number;
  lots: number | null;
  prev_shares: number | null;
  change: number | null;
  passive_change: number | null;
  active_change: number | null;
  change_lots: number | null;
  active_lots: number | null;
  passive_lots: number | null;
  close: number | null;
  value: number | null;
  weight: number | null;
  status: "new" | "removed" | "increased" | "decreased" | "unchanged" | null;
  industry: string;
}

export interface EtfHoldings {
  code: string;
  supported: boolean;
  note: string;
  as_of: string | null;
  base_as_of: string | null;
  basis: string;
  source: string;
  total_units: number | null;
  units_ratio: number | null;
  stock_value: number | null;
  aum: number | null;
  rows: EtfHoldingRow[];
  industries: Array<{ key: string; label: string; index: string | null; weight: number; prev_weight: number | null; change: number | null }>;
}

export interface EtfHolder {
  etf: string;
  name: string;
  weight: number | null;
  shares: number | null;
  lots: number | null;
  active_lots: number | null;
  as_of: string | null;
  source: "issuer" | "yahoo";
}

export interface EtfCompare {
  symbols: string[];
  period: Period;
  profiles: EtfProfile[];
  overlap: Record<string, Record<string, number>>;
  /** 兩檔共同持有的成分股檔數 */
  common: Record<string, Record<string, number>>;
  /** 所有持股的聯集；lots 只有投信完整持股的 ETF 才有 */
  holdings: Array<{ symbol: string; name: string; weights: Record<string, number>; lots: Record<string, number>; count: number }>;
  sectors: Array<Record<string, number | string>>;
  metrics: Record<string, Metrics>;
  normalized: Array<Record<string, number | string>>;
  correlation: Record<string, Record<string, number>>;
}

export interface RatingCalibration {
  computed_at: string;
  symbols: number;
  weeks: number;
  score_ic: Record<string, number | null>;
  score_t: Record<string, number | null>;
  reliable: boolean;
  adjusted: Record<string, number>;
  note: string;
}

export interface ChipPoint {
  date: string;
  foreign_lots: number | null;
  trust_lots: number | null;
  dealer_lots: number | null;
  total_lots: number | null;
  margin_balance: number | null;
  margin_change: number | null;
  short_balance: number | null;
  short_change: number | null;
}

export interface Chips {
  code: string;
  summary: {
    as_of: string | null;
    days: number;
    foreign_lots: number | null;
    trust_lots: number | null;
    dealer_lots: number | null;
    total_lots: number | null;
    foreign_5d_lots: number | null;
    trust_5d_lots: number | null;
    foreign_streak: number;
    trust_streak: number;
    margin_balance: number | null;
    margin_change_pct: number | null;
    short_balance: number | null;
    short_margin_ratio: number | null;
  } | null;
  series: ChipPoint[];
}

export type ChipInvestor = "foreign" | "trust" | "dealer" | "total";

export interface ChipRank {
  by: ChipInvestor;
  side: "buy" | "sell";
  dates: string[];
  rows: Array<{ code: string; name: string; market: string; lots: number; close: number | null; amount: number | null }>;
}

export interface DividendEvent {
  code: string;
  symbol: string;
  name: string;
  market: string;
  ex_date: string;
  kind: string;
  cash_dividend: number | null;
  stock_dividend: number | null;
  quantity: number | null;
  est_cash: number | null;
  source: string;
}

export interface ActiveMoveEntry { etf: string; etf_name: string; lots: number; amount: number | null; status: string }
export interface ActiveMoveRow {
  code: string;
  symbol: string;
  name: string;
  industry: string;
  buyers: ActiveMoveEntry[];
  sellers: ActiveMoveEntry[];
  net_lots: number;
  net_amount: number;
}
export interface ActiveMoves {
  etfs: Array<{ code: string; name: string; as_of: string; base_as_of: string }>;
  buys: ActiveMoveRow[];
  sells: ActiveMoveRow[];
}

export interface Lookthrough {
  base_currency: string;
  total_value: number;
  etf_value: number;
  exposures: Array<{ symbol: string; name: string; value: number; weight: number; via: Record<string, number> }>;
  overlaps: string[];
}

const qs = (params: Record<string, string | number | undefined>) => {
  const p = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => v !== undefined && v !== "" && p.set(k, String(v)));
  const str = p.toString();
  return str ? `?${str}` : "";
};

export const api = {
  register: (username: string, password: string, email: string) =>
    request<TokenOut>("/api/auth/register", json("POST", { username, password, email })),
  login: (username: string, password: string) =>
    request<TokenOut>("/api/auth/login", json("POST", { username, password })),
  me: () => request<User>("/api/auth/me"),
  changePassword: (current_password: string, new_password: string) =>
    request<TokenOut>("/api/auth/password", json("POST", { current_password, new_password })),
  updateMe: (patch: Partial<Pick<User, "email" | "risk_profile" | "base_currency">>) => request<User>("/api/auth/me", json("PATCH", patch)),
  version: () => request<VersionInfo>("/api/version"),
  systemStatus: () => request<SystemStatus>("/api/ops/status"),
  alerts: (days = 7) => request<AlertItem[]>(`/api/ops/alerts?days=${days}`),
  etf: (symbol: string, refresh = false) =>
    request<EtfProfile>(`/api/etf/${encodeURIComponent(symbol)}${refresh ? "?refresh=true" : ""}`),
  etfCompare: (symbols: string[], period: Period) => request<EtfCompare>("/api/etf/compare", json("POST", { symbols, period })),
  etfHolders: (stock: string) => request<EtfHolder[]>(`/api/etf/holders/${encodeURIComponent(stock)}`),
  etfHoldings: (symbol: string, compare = 1, refresh = false) =>
    request<EtfHoldings>(`/api/etf/${encodeURIComponent(symbol)}/holdings${qs({ compare, refresh: refresh ? "true" : undefined })}`),
  etfFlows: (symbol: string, days = 60) => request<EtfFlows>(`/api/etf/${encodeURIComponent(symbol)}/flows?days=${days}`),
  etfFlowsTop: (side: "create" | "redeem", limit = 10) =>
    request<EtfFlowRank[]>(`/api/etf/flows/top${qs({ side, limit })}`),
  etfActiveMoves: (limit = 20) => request<ActiveMoves>(`/api/etf/active-moves?limit=${limit}`),
  lookthrough: () => request<Lookthrough>("/api/portfolio/lookthrough"),
  chips: (symbol: string, days = 60) => request<Chips>(`/api/tw/chips/${encodeURIComponent(symbol)}?days=${days}`),
  chipsTop: (by: ChipInvestor, side: "buy" | "sell", days = 1, limit = 15) =>
    request<ChipRank>(`/api/tw/chips/top${qs({ by, side, days, limit })}`),
  marketDividends: (days = 30) => request<DividendEvent[]>(`/api/tw/dividends?days=${days}`),
  portfolioDividends: () => request<DividendEvent[]>("/api/portfolio/dividends"),
  myActivity: (params: { method?: string; limit?: number; offset?: number }) =>
    request<AuditEntry[]>(`/api/audit/me${qs(params)}`),
  overview: () => request<MarketOverview>("/api/market/overview"),
  news: (params: { category?: string; tag?: string; q?: string; limit?: number }) =>
    request<News[]>(`/api/market/news${qs(params)}`),
  newsTags: () => request<Record<string, string[]>>("/api/market/news/tags"),
  expectations: (symbol: string) =>
    request<Expectations>(`/api/market/expectations/${encodeURIComponent(symbol)}`),
  crawl: (symbol?: string) => request<{ status: string }>(`/api/market/crawl${qs({ symbol })}`, { method: "POST" }),
  crawlRuns: () => request<CrawlRun[]>("/api/market/crawl-runs"),
  risk: (symbol: string, benchmark?: string) =>
    request<RiskResult>(
      `/api/analysis/${encodeURIComponent(symbol)}/risk` + (benchmark ? `?benchmark=${encodeURIComponent(benchmark)}` : ""),
    ),
  rating: (symbol: string) => request<RatingResult>(`/api/analysis/${encodeURIComponent(symbol)}/rating`),
  optimize: (symbols: string[], period: string, max_weight: number) =>
    request<OptimizeResult>("/api/portfolio/optimize", json("POST", { symbols, period, max_weight })),
  listAssets: () => request<Asset[]>("/api/assets"),
  /** asset_type 省略 = 自動判斷（只在資料來源判斷不出來時才採用指定值） */
  addAsset: (symbol: string, asset_type?: AssetType) =>
    request<Asset>("/api/assets", json("POST", { symbol, asset_type: asset_type ?? null })),
  deleteAsset: (symbol: string) =>
    request<void>(`/api/assets/${encodeURIComponent(symbol)}`, { method: "DELETE" }),
  refreshAsset: (symbol: string) =>
    request<Asset>(`/api/assets/${encodeURIComponent(symbol)}/refresh`, { method: "POST" }),
  analysis: (symbol: string, period: Period, benchmark?: string) =>
    request<Analysis>(
      `/api/analysis/${encodeURIComponent(symbol)}?period=${period}` +
        (benchmark ? `&benchmark=${encodeURIComponent(benchmark)}` : ""),
    ),
  compare: (symbols: string[], period: Period) =>
    request<CompareResult>("/api/analysis/compare", json("POST", { symbols, period })),
  portfolio: () => request<PortfolioSummary>("/api/portfolio"),
  addHolding: (symbol: string, quantity: number, avg_cost: number, note = "") =>
    request<Holding>("/api/portfolio/holdings", json("POST", { symbol, quantity, avg_cost, note })),
  deleteHolding: (id: number) =>
    request<void>(`/api/portfolio/holdings/${id}`, { method: "DELETE" }),
};

export const pct = (v: number | null | undefined, digits = 2) =>
  v == null ? "—" : `${(v * 100).toFixed(digits)}%`;
export const num = (v: number | null | undefined, digits = 2) =>
  v == null ? "—" : v.toLocaleString(undefined, { maximumFractionDigits: digits, minimumFractionDigits: digits });
export const tone = (v: number | null | undefined) => (v == null ? "" : v >= 0 ? "up" : "down");
/** 帶正負號的數字，例如 +1,500、-320 */
export const signed = (v: number | null | undefined, digits = 0) =>
  v == null ? "—" : `${v > 0 ? "+" : ""}${num(v, digits)}`;
/** 金額縮寫：中文、日文用兆／億／萬，英文用 T／B／M */
export const money = (v: number | null | undefined) => (v == null ? "—" : bigNumber(v, num));
