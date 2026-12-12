import { useEffect, useState } from "react";
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, type Asset, type CompareResult, type Period, num, pct, tone } from "../api";
import PeriodPicker from "../components/PeriodPicker";
import { t } from "../i18n";

const COLORS = ["var(--c1)", "var(--c2)", "var(--c3)", "var(--c4)", "var(--c5)", "var(--c6)", "var(--c7)", "var(--c8)"];

function corrColor(v: number) {
  // 正相關偏藍、負相關偏橘
  const a = Math.min(Math.abs(v), 1) * 0.75;
  return v >= 0 ? `rgba(59,130,246,${a})` : `rgba(249,115,22,${a})`;
}

export default function Compare() {
  const [assets, setAssets] = useState<Asset[]>([]);
  const [selected, setSelected] = useState<string[]>([]);
  const [period, setPeriod] = useState<Period>("1y");
  const [data, setData] = useState<CompareResult | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api.listAssets().then((a) => {
      setAssets(a);
      setSelected(a.slice(0, 3).map((x) => x.symbol));
    });
  }, []);

  useEffect(() => {
    if (selected.length < 2) {
      setData(null);
      return;
    }
    // 連續點選時，較早送出的請求可能較晚回來：換了選擇就忽略舊的回應，避免蓋掉新結果
    let stale = false;
    setError("");
    api.compare(selected, period)
      .then((d) => { if (!stale) setData(d); })
      .catch((e) => { if (!stale) setError(e.message); });
    return () => { stale = true; };
  }, [selected, period]);

  const toggle = (s: string) =>
    setSelected((cur) => (cur.includes(s) ? cur.filter((x) => x !== s) : cur.length < 8 ? [...cur, s] : cur));

  return (
    <section>
      <div className="title-row">
        <h1>{t("比較分析")}</h1>
        <div className="spacer" />
        <PeriodPicker value={period} onChange={setPeriod} />
      </div>
      <p className="muted small-text">{t("從觀察清單點選要比較的商品（2～8 檔）。")}</p>
      <div className="chips">
        {assets.map((a) => (
          <button key={a.id} className={`chip ${selected.includes(a.symbol) ? "active" : ""}`} onClick={() => toggle(a.symbol)}>
            {a.symbol}
          </button>
        ))}
      </div>
      {assets.length < 2 && <p className="muted">{t("請先在觀察清單加入至少兩個商品。")}</p>}
      {assets.length >= 2 && selected.length < 2 && <p className="muted">{t("再選一檔就能開始比較。")}</p>}
      {error && <p className="error">{error}</p>}
      {data && (
        <div className="fade-in" key={data.symbols.join() + data.period}>
          <h2>{t("累積績效（起點 = 100）")}</h2>
          <div className="chart">
            <ResponsiveContainer width="100%" height={360}>
              <LineChart data={data.normalized}>
                <CartesianGrid stroke="var(--grid)" />
                <XAxis dataKey="date" minTickGap={40} tick={{ fontSize: 12 }} />
                <YAxis domain={["auto", "auto"]} width={50} tick={{ fontSize: 12 }} />
                <Tooltip contentStyle={{ background: "var(--panel)", border: "1px solid var(--border)" }} />
                <Legend />
                {data.symbols.map((s, i) => (
                  <Line key={s} dataKey={s} stroke={COLORS[i % COLORS.length]} dot={false} strokeWidth={2} />
                ))}
              </LineChart>
            </ResponsiveContainer>
          </div>
          <div className="grid2">
            <div>
              <h2>{t("週報酬相關係數")}</h2>
              <p className="muted small-text">{t("以 5 個交易日的報酬計算。台股與美股的交易時間不重疊，用單日報酬會低估相關性。")}</p>
              <div className="table-wrap">
                <table className="corr">
                  <thead>
                    <tr><th></th>{data.symbols.map((s) => <th key={s}>{s}</th>)}</tr>
                  </thead>
                  <tbody>
                    {data.symbols.map((r) => (
                      <tr key={r}>
                        <th>{r}</th>
                        {data.symbols.map((c) => {
                          const v = data.correlation[r]?.[c];
                          // 共同交易日不足時沒有數值，不要顯示成 0（會被看成「完全不相關」）
                          return v == null ? <td key={c}>—</td> : <td key={c} style={{ background: corrColor(v) }}>{v.toFixed(2)}</td>;
                        })}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
            <div>
              <h2>{t("風險報酬指標")}</h2>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr><th>{t("代號")}</th><th className="r">{t("區間報酬")}</th><th className="r">{t("年化波動")}</th><th className="r">{t("夏普值")}</th><th className="r">{t("最大回撤")}</th></tr>
                  </thead>
                  <tbody>
                    {data.symbols.map((s) => {
                      const m = data.metrics[s];
                      return (
                        <tr key={s}>
                          <td>{s}</td>
                          <td className={`r ${tone(m.period_return)}`}>{pct(m.period_return)}</td>
                          <td className="r">{pct(m.annualized_volatility)}</td>
                          <td className="r">{num(m.sharpe_ratio)}</td>
                          <td className="r down">{pct(m.max_drawdown)}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        </div>
      )}
    </section>
  );
}
