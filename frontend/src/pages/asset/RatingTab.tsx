import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { CartesianGrid, ComposedChart, Line, ReferenceArea, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, type CheckItem, type RatingResult, num, pct } from "../../api";
import Icon from "../../components/Icon";
import { GrowBar, ScoreGauge, Segmented, SkeletonBlock, useTabParam } from "../../components/motion";
import { fmtDate, t, tk, tn, translated } from "../../i18n";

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
      {item.ok == null && <small className="muted">{t("（無資料）")}</small>}
    </li>
  );
}

type View = "overview" | "advice" | "outlook";
const VIEWS: Array<[View, string]> = [
  ["overview", tk("評分總覽")],
  ["advice", tk("操作建議")],
  ["outlook", tk("情境與走勢")],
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
        <Segmented label={tk("綜合評價的內容")} options={VIEWS} value={view} onChange={setView} />
      </div>
      <div className="fade-in" key={view}>
        {view === "overview" && (
          <>
            <div className="rating-top">
              <div className="panel center">
                <ScoreGauge score={data.score} label={data.rating} tone={TONE[data.rating_code]} />
                <p className="muted small-text">{t("綜合評分（中期權重）")}</p>
                {!data.calibration?.reliable && <span className="badge" title={t("回測結果在「情境與走勢」")}>{t("預測力未經驗證 · 僅供參考")}</span>}
              </div>
              <div className="panel">
                <h3>{t("各面向評分")}</h3>
                {data.sector && (
                  <p className="muted small-text">
                    {t("產業：{label}", { label: data.sector.label })}
                    {data.sector.profile && t("（基本面與估值套用「{profile}」產業門檻）", { profile: data.sector.profile })}
                  </p>
                )}
                <div className="factors stagger">
                  {data.factors.map((f) => (
                    <div key={f.key} className={`factor ${f.score == null ? "disabled" : ""}`}>
                      <div className="factor-head">
                        <b>{f.name}</b>
                        <span className="muted">{f.score == null ? t("未納入") : t("權重 {pct}%", { pct: (f.weight * 100).toFixed(0) })}</span>
                        {f.multiplier !== 1 && (
                          <span className="badge" title={t("回測顯著，依 IC 調整權重")}>{t("回測 ×{m}", { m: f.multiplier.toFixed(2) })}</span>
                        )}
                        {f.ic != null && <span className="muted small-text" title={t("回測：此面向分數與未來 3 個月報酬的排序相關（跨商品平均）")}>IC {f.ic >= 0 ? "+" : ""}{f.ic.toFixed(2)}</span>}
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
                <h3>{t("評價信心：")}<span className={CONF_TONE[data.confidence.level_code ?? ""] ?? ""}>{data.confidence.level}</span></h3>
                <GrowBar value={data.confidence.value} max={100} color="var(--accent)" />
                <ul className="factor-details">{data.confidence.notes.map((n) => <li key={n}>{n}</li>)}</ul>
                {data.benchmark && <p className="muted small-text">{t("相對強弱基準：{benchmark}", { benchmark: data.benchmark })}</p>}
              </div>
              <div className={`panel suit ${data.suitability.suitable === false ? "warn" : ""}`}>
                <h3>
                  {t("投資屬性適合度：{profile}", { profile: data.suitability.profile })}
                  {data.suitability.suitable != null && (
                    <span className={`status-pill ${data.suitability.suitable ? "good" : "bad"}`} style={{ marginLeft: ".5rem" }}>
                      {data.suitability.suitable ? t("適合") : t("風險偏高")}
                    </span>
                  )}
                </h3>
                <p>{data.suitability.message}</p>
                <p className="muted small-text">{tn("建議單一部位上限 {pct}（取投資屬性上限與 ATR 1% 風險法則的較小值）。", { pct: <b>{pct(data.suitability.max_weight, 0)}</b> })}<Link to="/settings">{t("變更投資屬性")}</Link></p>
              </div>
            </div>
          </>
        )}
        {view === "advice" && (
          <>
            <h2>{t("依投資期間的建議")}</h2>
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
                <h2>{t("優勢")}</h2>
                {data.strengths.length ? (
                  <ul className="signals good stagger">{data.strengths.map((s) => <li key={s}>{s}</li>)}</ul>
                ) : <p className="muted">{t("目前沒有特別突出的面向。")}</p>}
              </div>
              <div>
                <h2>{t("風險提醒")}</h2>
                {data.risks.length ? (
                  <ul className="signals bad stagger">{data.risks.map((s) => <li key={s}>{s}</li>)}</ul>
                ) : <p className="muted">{t("目前沒有明顯的風險警訊。")}</p>}
              </div>
            </div>

            <div className="grid2">
              <div>
                <h2>{t("進場條件檢查（{passed}/{known}）", { passed: data.checklist.entry_passed, known: data.checklist.entry_known })}</h2>
                <ul className="checklist panel">{data.checklist.entry.map((c) => <Check key={c.label} item={c} />)}</ul>
              </div>
              <div>
                <h2>{t("出場 / 減碼警訊")}{data.checklist.exit_triggered.length > 0 && <span className="status-pill bad" style={{ marginLeft: ".5rem" }}>{t("{n} 項觸發", { n: data.checklist.exit_triggered.length })}</span>}</h2>
                <ul className="checklist panel">{data.checklist.exit.map((c) => <Check key={c.label} item={c} invert />)}</ul>
              </div>
            </div>

            <h2>{t("交易計畫參考")}</h2>
            <div className="cards stagger">
              <div className="card"><div className="card-label">{t("現價")}</div><div className="card-value">{num(p.close)}</div></div>
              <div className="card" title={t("收盤價 − 2 × ATR(14)")}>
                <div className="card-label">{t("ATR 停損價")}</div>
                <div className="card-value down">{num(p.stop_loss)}</div>
                <small className="muted">{pct(p.stop_loss_pct, 1)}</small>
              </div>
              <div className="card" title={t("1% 風險法則：觸及停損時，虧損不超過總資金 1%")}>
                <div className="card-label">{t("建議部位上限")}</div>
                <div className="card-value">{pct(p.max_position_pct, 0)}</div>
                <small className="muted">{t("占總資金")}</small>
              </div>
              <div className="card"><div className="card-label">{t("日均波幅 ATR")}</div><div className="card-value">{num(p.atr)}</div><small className="muted">{pct(p.atr_pct, 1)}</small></div>
              <div className="card"><div className="card-label">{t("20 日支撐 / 壓力")}</div><div className="card-value small">{num(p.support_20d)} / {num(p.resistance_20d)}</div></div>
              <div className="card"><div className="card-label">{t("60 日支撐 / 壓力")}</div><div className="card-value small">{num(p.support_60d)} / {num(p.resistance_60d)}</div></div>
              {p.target_price != null && (
                <div className="card"><div className="card-label">{t("分析師平均目標價")}</div><div className="card-value up">{num(p.target_price)}</div></div>
              )}
            </div>
          </>
        )}
        {view === "outlook" && (
          <>
            {data.history.length > 5 && (
              <>
                <h2>{t("評分走勢（近一年，技術面）")}</h2>
                <div className="chart">
                  <ResponsiveContainer width="100%" height={240}>
                    <ComposedChart data={data.history}>
                      <CartesianGrid stroke="var(--grid)" />
                      <XAxis dataKey="date" minTickGap={50} tick={{ fontSize: 11 }} />
                      <YAxis yAxisId="s" domain={[0, 100]} width={35} tick={{ fontSize: 11 }} />
                      <YAxis yAxisId="p" orientation="right" domain={["auto", "auto"]} width={55} tick={{ fontSize: 11 }} />
                      <Tooltip contentStyle={TOOLTIP_STYLE} formatter={(v, n) => (n === t("評分") ? Number(v).toFixed(0) : num(Number(v)))} />
                      <ReferenceArea yAxisId="s" y1={60} y2={100} fill="var(--up)" fillOpacity={0.06} />
                      <ReferenceArea yAxisId="s" y1={0} y2={40} fill="var(--down)" fillOpacity={0.06} />
                      <Line yAxisId="p" dataKey="close" name={t("收盤")} stroke="var(--muted)" dot={false} strokeOpacity={0.6} />
                      <Line yAxisId="s" dataKey="score" name={t("評分")} stroke="var(--accent)" strokeWidth={2.5} dot={false} />
                    </ComposedChart>
                  </ResponsiveContainer>
                </div>
                <p className="muted small-text">{t("每週以當時資料重算趨勢、動能、相對強弱、風險四個面向（估值與新聞沒有歷史資料，不納入）。上方淡紅區為偏多、下方淡綠區為偏空。")}</p>
              </>
            )}

            <h2>{t("評分的預測力（回測）")}</h2>
            <Calibration c={data.calibration} />
            <h2>{t("情境分析")}</h2>
            <div className="table-wrap">
              <table>
                <thead><tr><th>{t("期間")}</th><th className="r">{t("悲觀（−1σ）")}</th><th className="r">{t("現價")}</th><th className="r">{t("樂觀（+1σ）")}</th><th className="r">{t("區間幅度")}</th><th className="r">{t("歷史上漲機率")}</th><th className="r">{t("歷史報酬中位數")}</th></tr></thead>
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
            <p className="muted small-text">{t("價格區間以近一年波動推估，約 68% 的情況會落在其中；上漲機率與中位數統計自全部歷史中所有同長度期間（樣本數 {n} 以上）。", { n: data.scenarios[data.scenarios.length - 1]?.samples ?? 0 })}</p>
          </>
        )}
      </div>

      {data.missing.length > 0 && (
        <p className="muted small-text">{t("未納入評分的面向：{names}（資料不足時會自動排除並重新分配權重）。", { names: data.missing.join(t("、")) })}</p>
      )}
      <p className="disclaimer">{data.disclaimer}</p>
    </>
  );
}

const FACTOR_NAME: Record<string, string> = translated({ trend: tk("趨勢"), momentum: tk("動能"), relative: tk("相對強弱"), risk: tk("風險"), industry: tk("產業趨勢") });
const CONF_TONE: Record<string, string> = { high: "up", low: "down" };

/** 回測校準：分數對未來報酬有沒有預測力（每週重算） */
function Calibration({ c }: { c: RatingResult["calibration"] }) {
  if (!c) {
    return (
      <div className="calibration">
        <b>{t("預測力未經驗證")}</b>{t("：系統每週會用快取的行情回測各面向分數與未來報酬的關係，目前還沒有回測結果。評分僅供參考。")}
      </div>
    );
  }
  const fmt = (v: number | null | undefined, d = 3) => (v == null ? "—" : `${v >= 0 ? "+" : ""}${v.toFixed(d)}`);
  const adjusted = Object.entries(c.adjusted);
  return (
    <div className={`calibration ${c.reliable ? "ok" : ""}`}>
      <b>{c.reliable ? t("回測有預測力") : t("預測力未經驗證")}</b>{t("：")}{c.note}
      <div className="muted small-text">
        {t("技術面分數與未來 1 個月報酬 IC {ic1}（t = {t1}）、3 個月 IC {ic3}（t = {t3}）；", { ic1: fmt(c.score_ic["21"]), t1: fmt(c.score_t["21"], 1), ic3: fmt(c.score_ic["63"]), t3: fmt(c.score_t["63"], 1) })}
        {t("{n} 檔商品、{weeks} 週，{date} 計算。", { n: c.symbols, weeks: c.weeks, date: fmtDate(c.computed_at) })}
        {" "}{t("IC 是分數排名與報酬排名的相關係數，0 代表沒有關係、0.05 以上就算有用；|t| ≥ 2 才視為統計顯著。")}
        {" "}{adjusted.length > 0 ? t("已依回測調整權重：{list}。", { list: adjusted.map(([k, v]) => `${FACTOR_NAME[k] ?? k} ×${v}`).join(t("、")) }) : t("沒有面向通過顯著性檢定，權重維持原設定。")}
      </div>
    </div>
  );
}
