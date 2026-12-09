import { useState } from "react";
import {
  Area, Bar, CartesianGrid, Cell, ComposedChart, Line, ReferenceLine,
  ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import { type Analysis, type IndicatorPoint, num } from "../../api";
import { t, tk } from "../../i18n";

type Key = keyof IndicatorPoint;
const TOOLTIP_STYLE = { background: "var(--panel)", border: "1px solid var(--border)" };

// 主圖疊加線
const OVERLAYS: Array<{ id: string; label: string; keys: Array<[Key, string, string]> }> = [
  { id: "sma", label: "SMA 20/60", keys: [["sma20", "SMA20", "var(--c2)"], ["sma60", "SMA60", "var(--c4)"]] },
  { id: "ema", label: "EMA 12/26", keys: [["ema12", "EMA12", "var(--c5)"], ["ema26", "EMA26", "var(--c6)"]] },
  { id: "bb", label: tk("布林通道"), keys: [] },
];

// 副圖指標
interface Panel {
  id: string;
  label: string;
  desc: string;
  lines: Array<[Key, string, string]>;
  bar?: Key;
  refs?: number[];
  domain?: [number, number];
}
const PANELS: Panel[] = [
  { id: "volume", label: tk("成交量"), desc: tk("每日成交量"), lines: [], bar: "volume" },
  { id: "rsi", label: "RSI(14)", desc: tk("相對強弱指標：>70 超買、<30 超賣"), lines: [["rsi14", "RSI", "var(--c1)"]], refs: [30, 70], domain: [0, 100] },
  { id: "kd", label: "KD(9,3,3)", desc: tk("隨機指標：K 穿越 D 為交叉訊號，>80 高檔、<20 低檔"), lines: [["k", "K", "var(--c1)"], ["d", "D", "var(--c2)"]], refs: [20, 80], domain: [0, 100] },
  { id: "macd", label: "MACD", desc: tk("EMA12 − EMA26 與其 9 日訊號線，柱狀體為差值"), lines: [["macd", "MACD", "var(--c1)"], ["macd_signal", tk("訊號線"), "var(--c2)"]], bar: "macd_hist", refs: [0] },
  { id: "willr", label: tk("威廉 %R(14)"), desc: tk(">−20 超買、<−80 超賣"), lines: [["willr14", "%R", "var(--c3)"]], refs: [-80, -20], domain: [-100, 0] },
  { id: "cci", label: "CCI(20)", desc: tk("商品通道指標：>100 強勢、<−100 弱勢"), lines: [["cci20", "CCI", "var(--c5)"]], refs: [-100, 100] },
  { id: "adx", label: "ADX / DI(14)", desc: tk("ADX>25 代表趨勢明確；+DI>−DI 為上升趨勢"), lines: [["adx14", "ADX", "var(--c1)"], ["plus_di", "+DI", "var(--up)"], ["minus_di", "−DI", "var(--down)"]], refs: [25] },
  { id: "atr", label: "ATR(14)", desc: tk("平均真實波幅：衡量價格波動大小，常用於設定停損"), lines: [["atr14", "ATR", "var(--c6)"]] },
  { id: "obv", label: "OBV", desc: tk("能量潮：漲日加量、跌日減量的累積，觀察量價背離"), lines: [["obv", "OBV", "var(--c4)"]] },
  { id: "mfi", label: "MFI(14)", desc: tk("資金流量指標（含成交量的 RSI）：>80 過熱、<20 過冷"), lines: [["mfi14", "MFI", "var(--c7)"]], refs: [20, 80], domain: [0, 100] },
  { id: "roc", label: "ROC(12)", desc: tk("變動率：與 12 日前相比的漲跌幅 (%)"), lines: [["roc12", "ROC", "var(--c8)"]], refs: [0] },
  { id: "bias", label: tk("乖離率(20)"), desc: tk("收盤價偏離 20 日均線的百分比"), lines: [["bias20", "BIAS", "var(--c3)"]], refs: [0] },
];

function IndicatorPanel({ panel, data }: { panel: Panel; data: IndicatorPoint[] }) {
  return (
    <div>
      {/* 說明放在標題下一行並限制一行：說明長短不同時，並排的圖表仍會對齊 */}
      <h2 className="panel-title" title={t(panel.desc)}>{t(panel.label)}<small className="muted">{t(panel.desc)}</small></h2>
      <div className="chart">
        <ResponsiveContainer width="100%" height={180}>
          <ComposedChart data={data} syncId="asset">
            <CartesianGrid stroke="var(--grid)" />
            <XAxis dataKey="date" minTickGap={40} tick={{ fontSize: 11 }} />
            <YAxis domain={panel.domain ?? ["auto", "auto"]} width={60} tick={{ fontSize: 11 }}
              tickFormatter={(v: number) => (Math.abs(v) >= 1e6 ? `${(v / 1e6).toFixed(0)}M` : String(Math.round(v * 100) / 100))} />
            <Tooltip contentStyle={TOOLTIP_STYLE} formatter={(v) => num(Number(v))} />
            {panel.refs?.map((y) => <ReferenceLine key={y} y={y} stroke="var(--muted)" strokeDasharray="4 4" />)}
            {panel.bar && (
              <Bar dataKey={panel.bar} name={t(panel.label)} fill="var(--c3)" isAnimationActive={false}>
                {panel.bar === "macd_hist" &&
                  data.map((p, i) => <Cell key={i} fill={(p.macd_hist ?? 0) >= 0 ? "var(--up)" : "var(--down)"} />)}
              </Bar>
            )}
            {panel.lines.map(([k, name, color]) => (
              <Line key={k} dataKey={k} name={t(name)} stroke={color} dot={false} isAnimationActive={false} />
            ))}
          </ComposedChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}

const loadPrefs = (key: string, fallback: string[]) => {
  try {
    const v = localStorage.getItem(key);
    return v ? (JSON.parse(v) as string[]) : fallback;
  } catch {
    return fallback;
  }
};
const savePrefs = (key: string, v: string[]) => {
  try {
    localStorage.setItem(key, JSON.stringify(v));
  } catch {
    /* ignore */
  }
};


export default function TechnicalTab({ data }: { data: Analysis }) {
  const [overlays, setOverlays] = useState<string[]>(() => loadPrefs("fa_overlays", ["sma", "bb"]));
  const [panels, setPanels] = useState<string[]>(() => loadPrefs("fa_panels", ["volume", "rsi", "kd", "macd"]));

  const toggle = (list: string[], set: (v: string[]) => void, key: string, id: string) => {
    const next = list.includes(id) ? list.filter((x) => x !== id) : [...list, id];
    set(next);
    savePrefs(key, next);
  };

  const series = data.series.map((p) => ({
    ...p,
    bb: p.bb_lower != null && p.bb_upper != null ? [p.bb_lower, p.bb_upper] : null,
  }));

  return (
    <>
      {data.signals.length > 0 && (
        <ul className="signals stagger">{data.signals.map((s) => <li key={s}>{s}</li>)}</ul>
      )}
      <div className="title-row" style={{ marginTop: "1rem" }}>
        <h2 style={{ margin: 0 }}>{t("價格走勢")}</h2>
        <div className="chips">
          {OVERLAYS.map((o) => (
            <button key={o.id} className={`chip ${overlays.includes(o.id) ? "active" : ""}`}
              onClick={() => toggle(overlays, setOverlays, "fa_overlays", o.id)}>{t(o.label)}</button>
          ))}
        </div>
      </div>
      <div className="chart">
        <ResponsiveContainer width="100%" height={360}>
          <ComposedChart data={series} syncId="asset">
            <CartesianGrid stroke="var(--grid)" />
            <XAxis dataKey="date" minTickGap={40} tick={{ fontSize: 12 }} />
            <YAxis domain={["auto", "auto"]} tick={{ fontSize: 12 }} width={60} />
            <Tooltip contentStyle={TOOLTIP_STYLE} formatter={(v) => (Array.isArray(v) ? v.map((x) => num(Number(x))).join(" ~ ") : num(Number(v)))} />
            {overlays.includes("bb") && (
              <Area dataKey="bb" name={t("布林通道")} stroke="none" fill="var(--c3)" fillOpacity={0.15} animationDuration={600} />
            )}
            <Line dataKey="close" name={t("收盤")} stroke="var(--c1)" dot={false} strokeWidth={2} animationDuration={800} />
            {OVERLAYS.filter((o) => overlays.includes(o.id)).flatMap((o) =>
              o.keys.map(([k, name, color]) => (
                <Line key={k} dataKey={k} name={name} stroke={color} dot={false} animationDuration={600} />
              )),
            )}
          </ComposedChart>
        </ResponsiveContainer>
      </div>

      <h2>{t("技術指標")}</h2>
      <div className="chips">
        {PANELS.map((p) => (
          <button key={p.id} title={t(p.desc)} className={`chip ${panels.includes(p.id) ? "active" : ""}`}
            onClick={() => toggle(panels, setPanels, "fa_panels", p.id)}>{t(p.label)}</button>
        ))}
      </div>
      <div className="grid2">
        {PANELS.filter((p) => panels.includes(p.id)).map((p) => (
          <div className="pop-in" key={p.id}>
            <IndicatorPanel panel={p} data={data.series} />
          </div>
        ))}
      </div>
    </>
  );
}
