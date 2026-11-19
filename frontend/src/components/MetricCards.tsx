import { type Metrics, num, pct, tone } from "../api";

export default function MetricCards({ m }: { m: Metrics }) {
  const items: Array<[string, string, string, string]> = [
    ["最新收盤", num(m.last_close), "", ""],
    ["區間報酬", pct(m.period_return), tone(m.period_return), ""],
    ["年化報酬", pct(m.annualized_return), tone(m.annualized_return), ""],
    ["年化波動", pct(m.annualized_volatility), "", "日報酬標準差 × √252"],
    ["夏普值", num(m.sharpe_ratio), tone(m.sharpe_ratio), "(年化報酬 − 無風險利率) / 年化波動"],
    ["Sortino", num(m.sortino_ratio), tone(m.sortino_ratio), "只以下檔波動衡量風險的夏普值"],
    ["Calmar", num(m.calmar_ratio), tone(m.calmar_ratio), "年化報酬 / |最大回撤|"],
    ["最大回撤", pct(m.max_drawdown), "down", "區間內從高點到低點的最大跌幅"],
    ["日 VaR 95%", pct(m.var_95), "down", "歷史法：95% 的交易日跌幅不超過此值"],
    ["Beta", num(m.beta), "", "相對基準的系統性風險（需指定基準）"],
  ];
  return (
    <div className="cards">
      {items.map(([label, value, cls, hint]) => (
        <div className="card" key={label} title={hint}>
          <div className="card-label">{label}</div>
          <div className={`card-value ${cls}`}>{value}</div>
        </div>
      ))}
    </div>
  );
}
