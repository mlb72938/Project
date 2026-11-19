import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
  Area, CartesianGrid, ComposedChart, Line, LineChart, ReferenceLine,
  ResponsiveContainer, Tooltip, XAxis, YAxis, Bar,
} from "recharts";
import { api, type Analysis, type Period } from "../api";
import MetricCards from "../components/MetricCards";
import PeriodPicker from "../components/PeriodPicker";

export default function AssetDetail() {
  const { symbol = "" } = useParams();
  const [period, setPeriod] = useState<Period>("1y");
  const [benchmark, setBenchmark] = useState("");
  const [data, setData] = useState<Analysis | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    setError("");
    api.analysis(symbol, period, benchmark || undefined).then(setData).catch((e) => setError(e.message));
  }, [symbol, period, benchmark]);

  const series = data?.series.map((p) => ({
    ...p,
    bb: p.bb_lower != null && p.bb_upper != null ? [p.bb_lower, p.bb_upper] : null,
    hist: p.macd != null && p.macd_signal != null ? p.macd - p.macd_signal : null,
  }));

  return (
    <section>
      <p><Link to="/">← 返回觀察清單</Link></p>
      <div className="title-row">
        <h1>{symbol}</h1>
        {data?.data_source === "demo" && <span className="badge">模擬資料</span>}
        <div className="spacer" />
        <input
          className="small"
          placeholder="Beta 基準（如 SPY）"
          onKeyDown={(e) => e.key === "Enter" && setBenchmark((e.target as HTMLInputElement).value.trim())}
        />
        <PeriodPicker value={period} onChange={setPeriod} />
      </div>
      {error && <p className="error">{error}</p>}
      {data && series && (
        <>
          <MetricCards m={data.metrics} />
          {data.signals.length > 0 && (
            <ul className="signals">{data.signals.map((s) => <li key={s}>{s}</li>)}</ul>
          )}
          <h2>價格、均線與布林通道</h2>
          <div className="chart">
            <ResponsiveContainer width="100%" height={360}>
              <ComposedChart data={series}>
                <CartesianGrid stroke="var(--grid)" />
                <XAxis dataKey="date" minTickGap={40} tick={{ fontSize: 12 }} />
                <YAxis domain={["auto", "auto"]} tick={{ fontSize: 12 }} width={60} />
                <Tooltip contentStyle={{ background: "var(--panel)", border: "1px solid var(--border)" }} />
                <Area dataKey="bb" name="布林通道" stroke="none" fill="var(--c3)" fillOpacity={0.15} />
                <Line dataKey="close" name="收盤" stroke="var(--c1)" dot={false} strokeWidth={2} />
                <Line dataKey="sma20" name="SMA20" stroke="var(--c2)" dot={false} />
                <Line dataKey="sma60" name="SMA60" stroke="var(--c4)" dot={false} />
              </ComposedChart>
            </ResponsiveContainer>
          </div>
          <div className="grid2">
            <div>
              <h2>RSI(14)</h2>
              <div className="chart">
                <ResponsiveContainer width="100%" height={200}>
                  <LineChart data={series}>
                    <CartesianGrid stroke="var(--grid)" />
                    <XAxis dataKey="date" minTickGap={40} tick={{ fontSize: 12 }} />
                    <YAxis domain={[0, 100]} ticks={[30, 50, 70]} width={40} />
                    <Tooltip contentStyle={{ background: "var(--panel)", border: "1px solid var(--border)" }} />
                    <ReferenceLine y={70} stroke="var(--up)" strokeDasharray="4 4" />
                    <ReferenceLine y={30} stroke="var(--down)" strokeDasharray="4 4" />
                    <Line dataKey="rsi14" name="RSI" stroke="var(--c1)" dot={false} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </div>
            <div>
              <h2>MACD (12, 26, 9)</h2>
              <div className="chart">
                <ResponsiveContainer width="100%" height={200}>
                  <ComposedChart data={series}>
                    <CartesianGrid stroke="var(--grid)" />
                    <XAxis dataKey="date" minTickGap={40} tick={{ fontSize: 12 }} />
                    <YAxis width={50} tick={{ fontSize: 12 }} />
                    <Tooltip contentStyle={{ background: "var(--panel)", border: "1px solid var(--border)" }} />
                    <Bar dataKey="hist" name="柱狀體" fill="var(--c3)" />
                    <Line dataKey="macd" name="MACD" stroke="var(--c1)" dot={false} />
                    <Line dataKey="macd_signal" name="訊號線" stroke="var(--c2)" dot={false} />
                  </ComposedChart>
                </ResponsiveContainer>
              </div>
            </div>
          </div>
        </>
      )}
    </section>
  );
}
