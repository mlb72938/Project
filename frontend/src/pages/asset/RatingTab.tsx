import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { CartesianGrid, ComposedChart, Line, ReferenceArea, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, type CheckItem, type RatingResult, num, pct } from "../../api";
import Icon from "../../components/Icon";
import { GrowBar, ScoreGauge, Segmented, SkeletonBlock, useTabParam } from "../../components/motion";

const TONE: Record<RatingResult["rating_code"], string> = {
  strong_bull: "up", bull: "up", neutral: "muted", bear: "down", strong_bear: "down",
};
const TOOLTIP_STYLE = { background: "var(--panel)", border: "1px solid var(--border)" };

function Check({ item, invert = false }: { item: CheckItem; invert?: boolean }) {
  // invert：出場條件「成立」代表警訊
  const state = item.ok == null ? "na" : item.ok !== invert ? "pass" : "fail";
  return (
    <li className={`check ${state}`}>
      <span className="check-icon"><Icon name={state === "na" ? "x" : item.ok ? "check" : "x"} size={14} /></span>
      {item.label}
      {item.ok == null && <small className="muted">（無資料）</small>}
    </li>
  );
}

type View = "overview" | "advice" | "outlook";
const VIEWS: Array<[View, string]> = [
  ["overview", "評分總覽"],
  ["advice", "操作建議"],
  ["outlook", "情境與走勢"],
];
const VIEW_KEYS = VIEWS.map(([k]) => k);

const scoreColor = (s: number) => (s >= 60 ? "var(--up)" : s <= 40 ? "var(--down)" : "var(--c2)");

export default function RatingTab({ symbol }: { symbol: string }) {
  const [data, setData] = useState<RatingResult | null>(null);
  const [error, setError] = useState("");
  const [view, setView] = useTabParam(VIEW_KEYS, "overview", "view");

  useEffect(() => {
    setData(null);
    setError("");
    api.rating(symbol).then(setData).catch((e) => setError(e.message));
  }, [symbol]);

  if (error) return <p className="error">{error}</p>;
  if (!data) return <SkeletonBlock height={420} />;
  const p = data.plan;

  return (
    <>
      <div className="sub-nav-row">
        <Segmented label="綜合評價的內容" options={VIEWS} value={view} onChange={setView} />
      </div>
      <div className="fade-in" key={view}>
        {view === "overview" && (
          <>
            <div className="rating-top">
              <div className="panel center">
                <ScoreGauge score={data.score} label={data.rating} tone={TONE[data.rating_code]} />
                <p className="muted small-text">綜合評分（中期權重）</p>
                {!data.calibration?.reliable && <span className="badge" title="回測結果在「情境與走勢」">預測力未經驗證・僅供參考</span>}
              </div>
              <div className="panel">
                <h3>各面向評分</h3>
                {data.sector && (
                  <p className="muted small-text">
                    產業：{data.sector.label}
                    {data.sector.profile && `（基本面與估值套用「${data.sector.profile}」產業門檻）`}
                  </p>
                )}
                <div className="factors stagger">
                  {data.factors.map((f) => (
                    <div key={f.key} className={`factor ${f.score == null ? "disabled" : ""}`}>
                      <div className="factor-head">
                        <b>{f.name}</b>
                        <span className="muted">{f.score == null ? "未納入" : `權重 ${(f.weight * 100).toFixed(0)}%`}</span>
                        {f.multiplier !== 1 && (
                          <span className="badge" title="回測顯著，依 IC 調整權重">回測 ×{f.multiplier.toFixed(2)}</span>
                        )}
                        {f.ic != null && <span className="muted small-text" title="回測：此面向分數與未來 3 個月報酬的排序相關（跨商品平均）">IC {f.ic >= 0 ? "+" : ""}{f.ic.toFixed(2)}</span>}
                        <span className="spacer" />
                        <b style={{ color: f.score == null ? undefined : scoreColor(f.score) }}>
                          {f.score == null ? "—" : f.score.toFixed(0)}
                        </b>
                      </div>
                      {f.score != null && <GrowBar value={f.score} max={100} color={scoreColor(f.score)} />}
                      <div className="factor-comment">{f.comment}</div>
                      {f.details.length > 0 && (
                        <ul className="factor-details">{f.details.map((d) => <li key={d}>{d}</li>)}</ul>
                      )}
                    </div>
                  ))}
                </div>
              </div>
            </div>


            <div className="grid2" style={{ marginTop: "1rem" }}>
              <div className="panel">
                <h3>評價信心：<span className={data.confidence.level === "高" ? "up" : data.confidence.level === "低" ? "down" : ""}>{data.confidence.level}</span></h3>
                <GrowBar value={data.confidence.value} max={100} color="var(--accent)" />
                <ul className="factor-details">{data.confidence.notes.map((n) => <li key={n}>{n}</li>)}</ul>
                {data.benchmark && <p className="muted small-text">相對強弱基準：{data.benchmark}</p>}
              </div>
              <div className={`panel suit ${data.suitability.suitable === false ? "warn" : ""}`}>
                <h3>
                  投資屬性適合度：{data.suitability.profile}
                  {data.suitability.suitable != null && (
                    <span className={`status-pill ${data.suitability.suitable ? "good" : "bad"}`} style={{ marginLeft: ".5rem" }}>
                      {data.suitability.suitable ? "適合" : "風險偏高"}
                    </span>
                  )}
                </h3>
                <p>{data.suitability.message}</p>
                <p className="muted small-text">建議單一部位上限 <b>{pct(data.suitability.max_weight, 0)}</b>（取投資屬性上限與 ATR 1% 風險法則的較小值）。<Link to="/settings">變更投資屬性</Link></p>
              </div>
            </div>
          </>
        )}
        {view === "advice" && (
          <>
            <h2>依投資期間的建議</h2>
            <div className="horizon-cards stagger">
              {data.horizons.map((h) => (
                <div key={h.key} className="panel horizon-card">
                  <div className="factor-head">
                    <b>{h.label}</b>
                    <span className="spacer" />
                    <span className="score-pill" style={{ background: scoreColor(h.score) }}>{h.score.toFixed(0)}</span>
                  </div>
                  <GrowBar value={h.score} max={100} color={scoreColor(h.score)} />
                  <p>{h.advice}</p>
                </div>
              ))}
            </div>

            <div className="grid2">
              <div>
                <h2>優勢</h2>
                {data.strengths.length ? (
                  <ul className="signals good stagger">{data.strengths.map((s) => <li key={s}>{s}</li>)}</ul>
                ) : <p className="muted">目前沒有特別突出的面向。</p>}
              </div>
              <div>
                <h2>風險提醒</h2>
                {data.risks.length ? (
                  <ul className="signals bad stagger">{data.risks.map((s) => <li key={s}>{s}</li>)}</ul>
                ) : <p className="muted">目前沒有明顯的風險警訊。</p>}
              </div>
            </div>

            <div className="grid2">
              <div>
                <h2>進場條件檢查（{data.checklist.entry_passed}/{data.checklist.entry_known}）</h2>
                <ul className="checklist panel">{data.checklist.entry.map((c) => <Check key={c.label} item={c} />)}</ul>
              </div>
              <div>
                <h2>出場 / 減碼警訊{data.checklist.exit_triggered.length > 0 && <span className="status-pill bad" style={{ marginLeft: ".5rem" }}>{data.checklist.exit_triggered.length} 項觸發</span>}</h2>
                <ul className="checklist panel">{data.checklist.exit.map((c) => <Check key={c.label} item={c} invert />)}</ul>
              </div>
            </div>

            <h2>交易計畫參考</h2>
            <div className="cards stagger">
              <div className="card"><div className="card-label">現價</div><div className="card-value">{num(p.close)}</div></div>
              <div className="card" title="收盤價 − 2 × ATR(14)">
                <div className="card-label">ATR 停損價</div>
                <div className="card-value down">{num(p.stop_loss)}</div>
                <small className="muted">{pct(p.stop_loss_pct, 1)}</small>
              </div>
              <div className="card" title="1% 風險法則：觸及停損時，虧損不超過總資金 1%">
                <div className="card-label">建議部位上限</div>
                <div className="card-value">{pct(p.max_position_pct, 0)}</div>
                <small className="muted">占總資金</small>
              </div>
              <div className="card"><div className="card-label">日均波幅 ATR</div><div className="card-value">{num(p.atr)}</div><small className="muted">{pct(p.atr_pct, 1)}</small></div>
              <div className="card"><div className="card-label">20 日支撐 / 壓力</div><div className="card-value small">{num(p.support_20d)} / {num(p.resistance_20d)}</div></div>
              <div className="card"><div className="card-label">60 日支撐 / 壓力</div><div className="card-value small">{num(p.support_60d)} / {num(p.resistance_60d)}</div></div>
              {p.target_price != null && (
                <div className="card"><div className="card-label">分析師平均目標價</div><div className="card-value up">{num(p.target_price)}</div></div>
              )}
            </div>
          </>
        )}
        {view === "outlook" && (
          <>
            {data.history.length > 5 && (
              <>
                <h2>評分走勢（近一年，技術面）</h2>
                <div className="chart">
                  <ResponsiveContainer width="100%" height={240}>
                    <ComposedChart data={data.history}>
                      <CartesianGrid stroke="var(--grid)" />
                      <XAxis dataKey="date" minTickGap={50} tick={{ fontSize: 11 }} />
                      <YAxis yAxisId="s" domain={[0, 100]} width={35} tick={{ fontSize: 11 }} />
                      <YAxis yAxisId="p" orientation="right" domain={["auto", "auto"]} width={55} tick={{ fontSize: 11 }} />
                      <Tooltip contentStyle={TOOLTIP_STYLE} formatter={(v, n) => (n === "評分" ? Number(v).toFixed(0) : num(Number(v)))} />
                      <ReferenceArea yAxisId="s" y1={60} y2={100} fill="var(--up)" fillOpacity={0.06} />
                      <ReferenceArea yAxisId="s" y1={0} y2={40} fill="var(--down)" fillOpacity={0.06} />
                      <Line yAxisId="p" dataKey="close" name="收盤" stroke="var(--muted)" dot={false} strokeOpacity={0.6} />
                      <Line yAxisId="s" dataKey="score" name="評分" stroke="var(--accent)" strokeWidth={2.5} dot={false} />
                    </ComposedChart>
                  </ResponsiveContainer>
                </div>
                <p className="muted small-text">每週以當時資料重算趨勢、動能、相對強弱、風險四個面向（估值與新聞沒有歷史資料，不納入）。上方淡紅區為偏多、下方淡綠區為偏空。</p>
              </>
            )}

            <h2>評分的預測力（回測）</h2>
            <Calibration c={data.calibration} />
            <h2>情境分析</h2>
            <div className="table-wrap">
              <table>
                <thead><tr><th>期間</th><th className="r">悲觀（−1σ）</th><th className="r">現價</th><th className="r">樂觀（+1σ）</th><th className="r">區間幅度</th><th className="r">歷史上漲機率</th><th className="r">歷史報酬中位數</th></tr></thead>
                <tbody className="stagger-rows">
                  {data.scenarios.map((s) => (
                    <tr key={s.horizon}>
                      <td>{s.horizon}</td>
                      <td className="r down">{num(s.bear)}</td>
                      <td className="r">{num(s.base)}</td>
                      <td className="r up">{num(s.bull)}</td>
                      <td className="r">±{pct(s.band_pct, 1)}</td>
                      <td className="r">{s.prob_up == null ? "—" : pct(s.prob_up, 0)}</td>
                      <td className={`r ${(s.median_return ?? 0) >= 0 ? "up" : "down"}`}>{pct(s.median_return, 1)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="muted small-text">價格區間以近一年波動推估，約 68% 的情況會落在其中；上漲機率與中位數統計自全部歷史中所有同長度期間（樣本數 {data.scenarios[data.scenarios.length - 1]?.samples ?? 0} 以上）。</p>
          </>
        )}
      </div>

      {data.missing.length > 0 && (
        <p className="muted small-text">未納入評分的面向：{data.missing.join("、")}（資料不足時會自動排除並重新分配權重）。</p>
      )}
      <p className="disclaimer">{data.disclaimer}</p>
    </>
  );
}

const FACTOR_NAME: Record<string, string> = { trend: "趨勢", momentum: "動能", relative: "相對強弱", risk: "風險", industry: "產業趨勢" };

/** 回測校準：分數對未來報酬有沒有預測力（每週重算） */
function Calibration({ c }: { c: RatingResult["calibration"] }) {
  if (!c) {
    return (
      <div className="calibration">
        <b>預測力未經驗證</b>：系統每週會用快取的行情回測各面向分數與未來報酬的關係，目前還沒有回測結果。評分僅供參考。
      </div>
    );
  }
  const fmt = (v: number | null | undefined, d = 3) => (v == null ? "—" : `${v >= 0 ? "+" : ""}${v.toFixed(d)}`);
  const adjusted = Object.entries(c.adjusted);
  return (
    <div className={`calibration ${c.reliable ? "ok" : ""}`}>
      <b>{c.reliable ? "回測有預測力" : "預測力未經驗證"}</b>：{c.note}
      <div className="muted small-text">
        技術面分數與未來 1 個月報酬 IC {fmt(c.score_ic["21"])}（t = {fmt(c.score_t["21"], 1)}）、3 個月 IC {fmt(c.score_ic["63"])}（t = {fmt(c.score_t["63"], 1)}）；
        {c.symbols} 檔商品、{c.weeks} 週，{new Date(c.computed_at).toLocaleDateString()} 計算。
        IC 是分數排名與報酬排名的相關係數，0 代表沒有關係、0.05 以上就算有用；|t| ≥ 2 才視為統計顯著。
        {adjusted.length > 0 ? ` 已依回測調整權重：${adjusted.map(([k, v]) => `${FACTOR_NAME[k] ?? k} ×${v}`).join("、")}。` : " 沒有面向通過顯著性檢定，權重維持原設定。"}
      </div>
    </div>
  );
}
