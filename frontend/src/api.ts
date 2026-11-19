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
  max_drawdown: number;
  var_95: number;
  beta: number | null;
}

export interface IndicatorPoint {
  date: string;
  close: number;
  sma20: number | null;
  sma60: number | null;
  bb_upper: number | null;
  bb_lower: number | null;
  rsi14: number | null;
  macd: number | null;
  macd_signal: number | null;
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

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...init,
  });
  if (!res.ok) {
    let msg = `${res.status} ${res.statusText}`;
    try {
      const body = await res.json();
      if (typeof body.detail === "string") msg = body.detail;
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

export const api = {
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
