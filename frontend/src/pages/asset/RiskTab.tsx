import { useEffect, useState } from "react";
import { Area, CartesianGrid, ComposedChart, Line, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, type HorizonRisk, type Metrics, type RiskResult, num, pct } from "../../api";
import MetricCards from "../../components/MetricCards";
import { Segmented, SkeletonBlock } from "../../components/motion";
import { t, tk } from "../../i18n";

const TOOLTIP_STYLE = { background: "var(--panel)", border: "1px solid var(--border)" };

// 表格列：欄位、名稱、格式、說明、是否「越大越好」
const ROWS: Array<[keyof HorizonRisk, string, (v: number | null) => string, string, boolean | null]> = [
  ["total_return", tk("累積報酬"), (v) => pct(v), tk("區間總報酬"), true],
  ["annualized_return", tk("年化報酬"), (v) => pct(v), tk("換算成一年的報酬率（短期間僅供參考）"), true],
  ["volatility", tk("年化波動"), (v) => pct(v), tk("報酬的標準差 × √252，越大起伏越劇烈"), false],
  ["downside_volatility", tk("下檔波動"), (v) => pct(v), tk("只計入下跌日的波動（上漲日以 0 計）"), false],
  ["sharpe", tk("夏普值"), (v) => num(v), tk("每承擔一單位波動獲得的超額報酬，>1 佳"), true],
  ["sortino", "Sortino", (v) => num(v), tk("以下檔波動計算的夏普值"), true],
  ["max_drawdown", tk("最大回撤"), (v) => pct(v), tk("從高點到低點的最大跌幅"), true],
  ["calmar", "Calmar", (v) => num(v), tk("年化報酬 / |最大回撤|"), true],
  ["var_95", tk("日 VaR 95%"), (v) => pct(v), tk("95% 的交易日跌幅不超過此值"), true],
  ["cvar_95", tk("日 CVaR 95%"), (v) => pct(v), tk("最差 5% 交易日的平均跌幅（尾端風險）"), true],
  ["beta", "Beta", (v) => num(v), tk("相對基準的敏感度：>1 漲跌比大盤劇烈"), null],
  ["correlation", tk("與基準相關"), (v) => num(v), tk("與基準日報酬的相關係數"), null],
  ["win_rate", tk("上漲日比例"), (v) => pct(v, 1), tk("上漲交易日占比"), true],
  ["best_day", tk("最佳單日"), (v) => pct(v), "", null],
  ["worst_day", tk("最差單日"), (v) => pct(v), "", null],
];

type Rolling = "vol" | "drawdown" | "sharpe" | "beta";
const ROLLING_NOTE: Record<Rolling, string> = {
  vol: tk("波動越高，價格起伏越劇烈；波動突然升高常出現在急跌或重大消息時。"),
  drawdown: tk("距離前高的跌幅（水下圖）：越深代表從高點回落越多，回到 0 代表創新高。"),
  sharpe: tk("每承擔一單位波動獲得的超額報酬；虛線為 1（表現佳的門檻），低於 0 代表報酬不如無風險利率。"),
  beta: tk("相對基準的敏感度：1 代表與大盤同步，大於 1 漲跌都比大盤劇烈。"),
};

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

/**
 * metrics、from：頁面上方所選期間的指標與第一天，走勢圖從這天開始；表格固定列出各期間，不受影響。
 * benchmark：查詢成功的 Beta 基準，空白時由後端依市場選擇；onBenchmark：輸入新的基準。
 */
export default function RiskTab({ symbol, metrics, from, benchmark, onBenchmark }: {
  symbol: string;
  metrics: Metrics | null;
  from?: string;
  benchmark?: string;
  onBenchmark: (symbol: string) => void;
}) {
  const [data, setData] = useState<RiskResult | null>(null);
  const [error, setError] = useState("");
  const [picked, setChart] = useState<Rolling>("vol");

  useEffect(() => {
    let stale = false;
    setData(null);
    setError("");
    api.risk(symbol, benchmark || undefined)
      .then((d) => !stale && setData(d))
      .catch((e) => !stale && setError(e.message));
    return () => { stale = true; };
  }, [symbol, benchmark]);

  // 換基準時表格會重新載入，輸入框與指標卡留在外面，不跟著消失
  const head = (
    <>
      <div className="title-row" style={{ marginTop: "1rem" }}>
        <h2 style={{ margin: 0 }}>{t("所選期間的風險指標")}</h2>
        <div className="spacer" />
        <input className="small" placeholder={t("Beta 基準（如 SPY）")} aria-label={t("Beta 基準（如 SPY）")} defaultValue={benchmark}
          onKeyDown={(e) => e.key === "Enter" && onBenchmark((e.target as HTMLInputElement).value.trim())} />
      </div>
      {metrics && <MetricCards m={metrics} group="risk" />}
    </>
  );
  if (error) return <>{head}<p className="error">{error}</p></>;
  if (!data) return <>{head}<SkeletonBlock height={420} /></>;

  // 沒有基準時（例如基準就是商品本身）沒有 Beta 可看，改顯示波動
  const chart = picked === "beta" && !data.benchmark ? "vol" : picked;

  const rolling = data.rolling.filter((p) => !from || p.date >= from).map((p) => ({
    ...p,
    vol: p.vol != null ? p.vol * 100 : null,
    drawdown: p.drawdown != null ? p.drawdown * 100 : null,
  }));

  return (
    <>
      {head}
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
          {t("風險等級依「近一年年化波動」概略換算（<5% RR1、<10% RR2、<18% RR3、<30% RR4、其餘 RR5），與基金公司正式的 RR 分級方法不同，僅供參考。基準：{benchmark}", { benchmark: data.benchmark ?? t("無") })}
        </p>
      </div>

      <h2>{t("不同期間的風險係數")}</h2>
      <div className="table-wrap">
        <table className="risk-table">
          <thead>
            <tr>
              <th>{t("指標")}</th>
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
                  <th title={t(hint)}>{t(label)}</th>
                  {data.horizons.map((h, i) => (
                    <td key={h.horizon} className={`r ${i === best ? "best" : ""}`}>{fmt(h[key] as number | null)}</td>
                  ))}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <p className="muted small-text">{t("綠底標示各指標表現最好的期間。期間越短，數字受單一事件影響越大。")}</p>

      <div className="title-row" style={{ marginTop: "1.5rem" }}>
        <h2 style={{ margin: 0 }}>{t("風險走勢")}</h2>
        <div className="spacer" />
        <Segmented label={tk("滾動指標")} value={chart} onChange={setChart}
          options={[["vol", tk("年化波動")], ["drawdown", tk("回撤")], ["sharpe", tk("夏普值")], ...(data.benchmark ? [["beta", "Beta"] as [Rolling, string]] : [])]} />
      </div>
      <div className="chart">
        <ResponsiveContainer width="100%" height={260}>
          <ComposedChart data={rolling}>
            <CartesianGrid stroke="var(--grid)" />
            <XAxis dataKey="date" minTickGap={50} tick={{ fontSize: 11 }} />
            <YAxis width={45} tick={{ fontSize: 11 }} unit={chart === "vol" || chart === "drawdown" ? "%" : undefined} />
            <Tooltip contentStyle={TOOLTIP_STYLE}
              formatter={(v) => (chart === "vol" || chart === "drawdown" ? `${Number(v).toFixed(2)}%` : num(Number(v)))} />
            {chart === "vol" && <Area dataKey="vol" name={t("年化波動")} stroke="var(--c8)" fill="var(--c8)" fillOpacity={0.18} />}
            {chart === "drawdown" && <Area dataKey="drawdown" name={t("回撤")} stroke="var(--down)" fill="var(--down)" fillOpacity={0.2} />}
            {chart === "sharpe" && <ReferenceLine y={0} stroke="var(--muted)" />}
            {chart === "sharpe" && <ReferenceLine y={1} stroke="var(--c4)" strokeDasharray="4 4" />}
            {chart === "sharpe" && <Line dataKey="sharpe" name={t("夏普值")} stroke="var(--c1)" dot={false} />}
            {chart === "beta" && <ReferenceLine y={1} stroke="var(--muted)" strokeDasharray="4 4" />}
            {chart === "beta" && <Line dataKey="beta" name={t("Beta（對 {benchmark}）", { benchmark: data.benchmark ?? "" })} stroke="var(--c3)" dot={false} connectNulls />}
          </ComposedChart>
        </ResponsiveContainer>
      </div>
      <p className="muted small-text">{chart === "beta" ? t("以最近 {n} 個共同交易日滾動計算（商品與基準都有交易的日子）。", { n: data.window }) : chart !== "drawdown" && t("以最近 {n} 個交易日滾動計算。", { n: data.window })}{t(ROLLING_NOTE[chart])}</p>
    </>
  );
}
