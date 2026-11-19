export type Period = "3mo" | "6mo" | "1y" | "2y" | "5y";

export interface Asset {
  id: number;
  symbol: string;
  name: string;
  asset_type: string;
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
  last_price: number | null;
  market_value: number | null;
  cost_basis: number;
  unrealized_pnl: number | null;
  unrealized_pnl_pct: number | null;
  weight: number | null;
}

export interface PortfolioSummary {
  total_cost: number;
  total_value: number;
  unrealized_pnl: number;
  unrealized_pnl_pct: number;
  annualized_volatility: number | null;
  sharpe_ratio: number | null;
  holdings: Holding[];
}

export interface User {
  id: number;
  username: string;
  email: string;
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

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const token = tokenStore.get();
  const res = await fetch(path, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
  });
  if (res.status === 401 && !path.startsWith("/api/auth/")) {
    tokenStore.set(null);
    window.dispatchEvent(new Event("auth:logout"));
  }
  if (!res.ok) {
    let msg = `${res.status} ${res.statusText}`;
    try {
      const body = await res.json();
      if (typeof body.detail === "string") msg = body.detail;
      else if (Array.isArray(body.detail)) msg = body.detail.map((d: { msg: string }) => d.msg).join("；");
    } catch {
      /* ignore */
    }
    throw new Error(msg);
  }
  return (res.status === 204 ? undefined : await res.json()) as T;
}

const json = (method: string, body: unknown): RequestInit => ({
  method,
  body: JSON.stringify(body),
});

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
  myActivity: (method?: string) => request<AuditEntry[]>(`/api/audit/me${qs({ limit: 200, method })}`),
  overview: () => request<MarketOverview>("/api/market/overview"),
  news: (params: { category?: string; tag?: string; q?: string; limit?: number }) =>
    request<News[]>(`/api/market/news${qs(params)}`),
  newsTags: () => request<Record<string, string[]>>("/api/market/news/tags"),
  expectations: (symbol: string) =>
    request<Expectations>(`/api/market/expectations/${encodeURIComponent(symbol)}`),
  crawl: (symbol?: string) => request<{ status: string }>(`/api/market/crawl${qs({ symbol })}`, { method: "POST" }),
  crawlRuns: () => request<CrawlRun[]>("/api/market/crawl-runs"),
  listAssets: () => request<Asset[]>("/api/assets"),
  addAsset: (symbol: string, asset_type: string) =>
    request<Asset>("/api/assets", json("POST", { symbol, asset_type })),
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
