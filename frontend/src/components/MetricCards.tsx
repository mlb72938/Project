import { t } from "../i18n";
import { type Metrics } from "../api";
import { AnimatedNumber } from "./motion";

const P = (v: number) => `${(v * 100).toFixed(2)}%`;
const N = (v: number) => v.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const toneOf = (v: number | null) => (v == null ? "" : v >= 0 ? "up" : "down");

/** key：頁面上方的主要指標；risk：風險分頁的其餘指標，沒有值時不顯示（沒有指定基準就沒有 Beta） */
export default function MetricCards({ m, group }: { m: Metrics; group: "key" | "risk" }) {
  const items: Array<[string, number | null, (v: number) => string, string, string]> = group === "key" ? [
    [t("最新收盤"), m.last_close, N, "", ""],
    [t("區間報酬"), m.period_return, P, toneOf(m.period_return), ""],
    [t("年化報酬"), m.annualized_return, P, toneOf(m.annualized_return), ""],
    [t("年化波動"), m.annualized_volatility, P, "", t("日報酬標準差 × √252")],
    [t("夏普值"), m.sharpe_ratio, N, toneOf(m.sharpe_ratio), t("(日報酬平均 × 252 − 無風險利率) / 年化波動")],
    [t("最大回撤"), m.max_drawdown, P, "down", t("區間內從高點到低點的最大跌幅")],
  ] : [
    ["Sortino", m.sortino_ratio, N, toneOf(m.sortino_ratio), t("只以下檔波動衡量風險的夏普值")],
    ["Calmar", m.calmar_ratio, N, toneOf(m.calmar_ratio), t("年化報酬 / |最大回撤|")],
    [t("日 VaR 95%"), m.var_95, P, "down", t("歷史法：95% 的交易日跌幅不超過此值")],
    ["Beta", m.beta, N, "", t("相對基準的系統性風險（需指定基準）")],
  ];
  return (
    <div className="cards stagger">
      {items.filter(([, value]) => group === "key" || value != null).map(([label, value, fmt, cls, hint]) => (
        <div className="card" key={label} title={hint}>
          <div className="card-label">{label}</div>
          <div className={`card-value ${cls}`}>
            <AnimatedNumber value={value} format={fmt} />
          </div>
        </div>
      ))}
    </div>
  );
}
