import { useEffect, useState } from "react";
import { api, type RatingResult, num, pct } from "../../api";
import { GrowBar, ScoreGauge, SkeletonBlock } from "../../components/motion";

const TONE: Record<RatingResult["rating_code"], string> = {
  strong_bull: "up", bull: "up", neutral: "muted", bear: "down", strong_bear: "down",
};
const scoreColor = (s: number) => (s >= 60 ? "var(--up)" : s <= 40 ? "var(--down)" : "var(--c2)");

export default function RatingTab({ symbol }: { symbol: string }) {
  const [data, setData] = useState<RatingResult | null>(null);
  const [error, setError] = useState("");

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
      <div className="rating-top">
        <div className="panel center">
          <ScoreGauge score={data.score} label={data.rating} tone={TONE[data.rating_code]} />
          <p className="muted small-text">綜合評分（中期權重）</p>
        </div>
        <div className="panel">
          <h3>各面向評分</h3>
          <div className="factors stagger">
            {data.factors.map((f) => (
              <div key={f.key} className={`factor ${f.score == null ? "disabled" : ""}`}>
                <div className="factor-head">
                  <b>{f.name}</b>
                  <span className="muted">{f.score == null ? "未納入" : `權重 ${(f.weight * 100).toFixed(0)}%`}</span>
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

      {data.missing.length > 0 && (
        <p className="muted small-text">未納入評分的面向：{data.missing.join("、")}（資料不足時會自動排除並重新分配權重）。</p>
      )}
      <p className="disclaimer">{data.disclaimer}</p>
    </>
  );
}
