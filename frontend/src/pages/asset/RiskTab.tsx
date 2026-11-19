import { useEffect, useState } from "react";
import { Area, CartesianGrid, ComposedChart, Line, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, type HorizonRisk, type RiskResult, num, pct } from "../../api";
import { SkeletonBlock } from "../../components/motion";

const TOOLTIP_STYLE = { background: "var(--panel)", border: "1px solid var(--border)" };

// 表格列：欄位、名稱、格式、說明、是否「越大越好」
const ROWS: Array<[keyof HorizonRisk, string, (v: number | null) => string, string, boolean | null]> = [
  ["total_return", "累積報酬", (v) => pct(v), "區間總報酬", true],
  ["annualized_return", "年化報酬", (v) => pct(v), "換算成一年的報酬率（短期間僅供參考）", true],
  ["volatility", "年化波動", (v) => pct(v), "報酬的標準差 × √252，越大起伏越劇烈", false],
  ["downside_volatility", "下檔波動", (v) => pct(v), "只計算下跌日的波動", false],
  ["sharpe", "夏普值", (v) => num(v), "每承擔一單位波動獲得的超額報酬，>1 佳", true],
  ["sortino", "Sortino", (v) => num(v), "以下檔波動計算的夏普值", true],
  ["max_drawdown", "最大回撤", (v) => pct(v), "從高點到低點的最大跌幅", true],
  ["calmar", "Calmar", (v) => num(v), "年化報酬 / |最大回撤|", true],
  ["var_95", "日 VaR 95%", (v) => pct(v), "95% 的交易日跌幅不超過此值", true],
  ["cvar_95", "日 CVaR 95%", (v) => pct(v), "最差 5% 交易日的平均跌幅（尾端風險）", true],
  ["beta", "Beta", (v) => num(v), "相對基準的敏感度：>1 漲跌比大盤劇烈", null],
  ["correlation", "與基準相關", (v) => num(v), "與基準日報酬的相關係數", null],
  ["win_rate", "上漲日比例", (v) => pct(v, 1), "上漲交易日占比", true],
  ["best_day", "最佳單日", (v) => pct(v), "", null],
  ["worst_day", "最差單日", (v) => pct(v), "", null],
];

const RR_COLOR: Record<string, string> = { RR1: "var(--c4)", RR2: "var(--c6)", RR3: "var(--c2)", RR4: "var(--c8)", RR5: "var(--up)" };

function bestIndex(rows: HorizonRisk[], key: keyof HorizonRisk, higher: boolean | null) {
  if (higher == null) return -1;
  let idx = -1;
  let best = higher ? -Infinity : Infinity;
  rows.forEach((r, i) => {
    const v = r[key] as number | null;
    if (v == null) return;
    if (higher ? v > best : v < best) {
      best = v;
      idx = i;
    }
  });
  return idx;
}

export default function RiskTab({ symbol }: { symbol: string }) {
  const [data, setData] = useState<RiskResult | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    setData(null);
    setError("");
    api.risk(symbol).then(setData).catch((e) => setError(e.message));
  }, [symbol]);

  if (error) return <p className="error">{error}</p>;
  if (!data) return <SkeletonBlock height={420} />;

  const rolling = data.rolling.map((p) => ({
    ...p,
    vol: p.vol != null ? p.vol * 100 : null,
    drawdown: p.drawdown != null ? p.drawdown * 100 : null,
  }));

  return (
    <>
      <div className="risk-head">
        {data.rr && (
          <div className="rr-badge" style={{ borderColor: RR_COLOR[data.rr], color: RR_COLOR[data.rr] }}>
            <b>{data.rr}</b>
            <span>{data.risk_level}</span>
          </div>
        )}
        <div className="rr-scale">
          {Object.entries(RR_COLOR).map(([k, c]) => (
            <span key={k} className={k === data.rr ? "on" : ""} style={{ background: c }}>{k}</span>
          ))}
        </div>
        <p className="muted small-text">
          風險等級依「近一年年化波動」概略換算（&lt;5% RR1、&lt;10% RR2、&lt;18% RR3、&lt;30% RR4、其餘 RR5），
          與基金公司正式的 RR 分級方法不同，僅供參考。基準：{data.benchmark ?? "無"}
        </p>
      </div>

      <h2>不同期間的風險係數</h2>
      <div className="table-wrap">
        <table className="risk-table">
          <thead>
            <tr>
              <th>指標</th>
              {data.horizons.map((h) => (
                <th key={h.horizon} className="r">
                  {h.label}
                  <div><span className="rr-mini" style={{ background: RR_COLOR[h.rr] }}>{h.rr}</span></div>
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="stagger-rows">
            {ROWS.map(([key, label, fmt, hint, higher]) => {
              const best = bestIndex(data.horizons, key, higher);
              return (
                <tr key={key}>
                  <th title={hint}>{label}</th>
                  {data.horizons.map((h, i) => (
                    <td key={h.horizon} className={`r ${i === best ? "best" : ""}`}>{fmt(h[key] as number | null)}</td>
                  ))}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <p className="muted small-text">綠底標示各指標表現最好的期間。期間越短，數字受單一事件影響越大。</p>

      <div className="grid2">
        <div>
          <h2>滾動年化波動（{data.window} 日）</h2>
          <div className="chart">
            <ResponsiveContainer width="100%" height={220}>
              <ComposedChart data={rolling} syncId="risk">
                <CartesianGrid stroke="var(--grid)" />
                <XAxis dataKey="date" minTickGap={50} tick={{ fontSize: 11 }} />
                <YAxis width={45} tick={{ fontSize: 11 }} unit="%" />
                <Tooltip contentStyle={TOOLTIP_STYLE} formatter={(v) => `${Number(v).toFixed(2)}%`} />
                <Area dataKey="vol" name="年化波動" stroke="var(--c8)" fill="var(--c8)" fillOpacity={0.18} />
              </ComposedChart>
            </ResponsiveContainer>
          </div>
        </div>
        <div>
          <h2>回撤（水下圖）</h2>
          <div className="chart">
            <ResponsiveContainer width="100%" height={220}>
              <ComposedChart data={rolling} syncId="risk">
                <CartesianGrid stroke="var(--grid)" />
                <XAxis dataKey="date" minTickGap={50} tick={{ fontSize: 11 }} />
                <YAxis width={45} tick={{ fontSize: 11 }} unit="%" />
                <Tooltip contentStyle={TOOLTIP_STYLE} formatter={(v) => `${Number(v).toFixed(2)}%`} />
                <Area dataKey="drawdown" name="回撤" stroke="var(--down)" fill="var(--down)" fillOpacity={0.2} />
              </ComposedChart>
            </ResponsiveContainer>
          </div>
        </div>
        <div>
          <h2>滾動夏普值（{data.window} 日）</h2>
          <div className="chart">
            <ResponsiveContainer width="100%" height={220}>
              <ComposedChart data={rolling} syncId="risk">
                <CartesianGrid stroke="var(--grid)" />
                <XAxis dataKey="date" minTickGap={50} tick={{ fontSize: 11 }} />
                <YAxis width={45} tick={{ fontSize: 11 }} />
                <Tooltip contentStyle={TOOLTIP_STYLE} formatter={(v) => num(Number(v))} />
                <ReferenceLine y={0} stroke="var(--muted)" />
                <ReferenceLine y={1} stroke="var(--c4)" strokeDasharray="4 4" />
                <Line dataKey="sharpe" name="夏普值" stroke="var(--c1)" dot={false} />
              </ComposedChart>
            </ResponsiveContainer>
          </div>
        </div>
        {data.benchmark && (
          <div>
            <h2>滾動 Beta（對 {data.benchmark}）</h2>
            <div className="chart">
              <ResponsiveContainer width="100%" height={220}>
                <ComposedChart data={rolling} syncId="risk">
                  <CartesianGrid stroke="var(--grid)" />
                  <XAxis dataKey="date" minTickGap={50} tick={{ fontSize: 11 }} />
                  <YAxis width={45} tick={{ fontSize: 11 }} />
                  <Tooltip contentStyle={TOOLTIP_STYLE} formatter={(v) => num(Number(v))} />
                  <ReferenceLine y={1} stroke="var(--muted)" strokeDasharray="4 4" />
                  <Line dataKey="beta" name="Beta" stroke="var(--c3)" dot={false} />
                </ComposedChart>
              </ResponsiveContainer>
            </div>
          </div>
        )}
      </div>
    </>
  );
}
