import { type Metrics, num, pct, tone } from "../api";

export default function MetricCards({ m }: { m: Metrics }) {
  const items: Array<[string, string, string]> = [
    ["最新收盤", num(m.last_close), ""],
    ["區間報酬", pct(m.period_return), tone(m.period_return)],
    ["年化報酬", pct(m.annualized_return), tone(m.annualized_return)],
    ["年化波動", pct(m.annualized_volatility), ""],
    ["夏普值", num(m.sharpe_ratio), tone(m.sharpe_ratio)],
    ["最大回撤", pct(m.max_drawdown), "down"],
    ["日 VaR 95%", pct(m.var_95), "down"],
    ["Beta", num(m.beta), ""],
  ];
  return (
    <div className="cards">
      {items.map(([label, value, cls]) => (
        <div className="card" key={label}>
          <div className="card-label">{label}</div>
          <div className={`card-value ${cls}`}>{value}</div>
        </div>
      ))}
    </div>
  );
}
