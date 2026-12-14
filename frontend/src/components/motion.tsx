import { ReactNode, useEffect, useRef, useState } from "react";
import { Navigate, useSearchParams } from "react-router-dom";
import { t } from "../i18n";

export const prefersReducedMotion = () =>
  typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

/** 數字從舊值平滑過渡到新值（easeOutCubic） */
export function AnimatedNumber({
  value,
  format,
  duration = 700,
}: {
  value: number | null | undefined;
  format: (v: number) => string;
  duration?: number;
}) {
  const [display, setDisplay] = useState(0);
  const current = useRef(0);

  useEffect(() => {
    if (value == null) return;
    if (prefersReducedMotion()) {
      current.current = value;
      setDisplay(value);
      return;
    }
    const from = current.current;
    const start = performance.now();
    let raf = 0;
    const tick = (t: number) => {
      const p = Math.min(1, (t - start) / duration);
      const eased = 1 - Math.pow(1 - p, 3);
      current.current = from + (value - from) * eased;
      setDisplay(current.current);
      if (p < 1) raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [value, duration]);

  if (value == null) return <>—</>;
  return <>{format(display)}</>;
}

/** 骨架載入佔位 */
export function Skeleton({ height = 16, width = "100%", radius = 6 }: { height?: number | string; width?: number | string; radius?: number }) {
  return <div className="skeleton" style={{ height, width, borderRadius: radius }} />;
}

export function SkeletonCards({ count = 8 }: { count?: number }) {
  return (
    <div className="cards">
      {Array.from({ length: count }, (_, i) => (
        <div className="card" key={i}>
          <Skeleton height={12} width="60%" />
          <div style={{ height: 8 }} />
          <Skeleton height={22} width="80%" />
        </div>
      ))}
    </div>
  );
}

export function SkeletonBlock({ height = 300 }: { height?: number }) {
  return (
    <div className="chart">
      <Skeleton height={height} />
    </div>
  );
}

/** 依序淡入的容器：子元素依 index 延遲出現 */
export function Stagger({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <div className={`stagger ${className}`}>{children}</div>;
}

/** 有滑動指示條的分頁 */
export function Tabs<T extends string>({
  tabs,
  value,
  onChange,
}: {
  tabs: Array<[T, string]>;
  value: T;
  onChange: (v: T) => void;
}) {
  const refs = useRef<Record<string, HTMLButtonElement | null>>({});
  const [bar, setBar] = useState({ left: 0, width: 0 });

  useEffect(() => {
    const update = () => {
      const el = refs.current[value];
      if (el) setBar({ left: el.offsetLeft, width: el.offsetWidth });
    };
    update();
    window.addEventListener("resize", update);
    return () => window.removeEventListener("resize", update);
  }, [value, tabs.map(([k, l]) => k + l).join()]);

  return (
    <div className="tabs" role="tablist">
      {tabs.map(([k, label]) => (
        <button
          key={k}
          role="tab"
          aria-selected={k === value}
          ref={(el) => {
            refs.current[k] = el; // React 19：callback ref 不能回傳值（回傳值會被當成清除函式）
          }}
          className={k === value ? "active" : ""}
          onClick={() => onChange(k)}
        >
          {t(label)}
        </button>
      ))}
      <span className="tabs-bar" style={{ transform: `translateX(${bar.left}px)`, width: bar.width }} />
    </div>
  );
}

/**
 * 分頁狀態存在網址，重新整理或分享連結都會回到同一個分頁：第一層（主題）是 ?tab=，
 * 第二層（同一主題的不同資料，用 Segmented）是 &view=，換主題時清除。
 * 用 replace 更新網址：按「上一頁」回到上一個頁面，而不是上一個分頁。
 */
export function useTabParam<T extends string>(keys: readonly T[], fallback: T, param = "tab"): [T, (v: T) => void] {
  const [params, setParams] = useSearchParams();
  const raw = params.get(param) as T | null;
  const value = raw != null && keys.includes(raw) ? raw : fallback;
  const set = (v: T) =>
    setParams((cur) => {
      const next = new URLSearchParams(cur);
      if (v === fallback) next.delete(param);
      else next.set(param, v);
      if (param === "tab") next.delete("view");
      return next;
    }, { replace: true });
  return [value, set];
}

/** 分頁合併或改名後，舊網址（書籤、分享的連結）轉到新位置。moved：舊的 tab → 新的查詢字串 */
export function MovedTabs({ moved, children }: { moved: Record<string, string>; children: ReactNode }) {
  const [params] = useSearchParams();
  const to = moved[params.get("tab") ?? ""];
  return to === undefined ? <>{children}</> : <Navigate to={{ search: to }} replace />;
}

/** 頁面內的次層切換（比 Tabs 輕量，用在分頁裡再分區）。Tabs 與 Segmented 會自動翻譯標籤（常數用 tk() 標記） */
export function Segmented<T extends string>({
  options,
  value,
  onChange,
  label,
}: {
  options: Array<[T, string]>;
  value: T;
  onChange: (v: T) => void;
  label: string;
}) {
  return (
    <div className="segmented sub-nav" role="tablist" aria-label={t(label)}>
      {options.map(([k, l]) => (
        <button key={k} type="button" role="tab" aria-selected={k === value} className={k === value ? "active" : ""} onClick={() => onChange(k)}>
          {t(l)}
        </button>
      ))}
    </div>
  );
}

/** 半圓評分儀表（0~100），掛載後由 0 轉到目標分數 */
export function ScoreGauge({ score, label, tone }: { score: number; label: string; tone: string }) {
  const [shown, setShown] = useState(0);
  useEffect(() => {
    const id = requestAnimationFrame(() => setShown(score));
    return () => cancelAnimationFrame(id);
  }, [score]);
  const r = 80;
  const len = Math.PI * r;
  return (
    <div className="gauge">
      <svg viewBox="0 0 200 115" width="220" role="img" aria-label={t("綜合評分 {score}", { score: score.toFixed(0) })}>
        <defs>
          <linearGradient id="gauge-grad" x1="0" x2="1">
            <stop offset="0%" stopColor="var(--down)" />
            <stop offset="50%" stopColor="var(--c2)" />
            <stop offset="100%" stopColor="var(--up)" />
          </linearGradient>
        </defs>
        <path d="M20 100 A80 80 0 0 1 180 100" fill="none" stroke="var(--grid)" strokeWidth="14" strokeLinecap="round" />
        <path
          d="M20 100 A80 80 0 0 1 180 100"
          fill="none"
          stroke="url(#gauge-grad)"
          strokeWidth="14"
          strokeLinecap="round"
          strokeDasharray={len}
          strokeDashoffset={len * (1 - shown / 100)}
          className="gauge-arc"
        />
        <text x="100" y="88" textAnchor="middle" className="gauge-score">
          <AnimatedNumber value={score} format={(v) => v.toFixed(0)} duration={900} />
        </text>
      </svg>
      <div className={`gauge-label ${tone}`}>{label}</div>
    </div>
  );
}

/** 頂端載入進度條：有 API 請求進行中時顯示 */
export function TopProgress() {
  const [active, setActive] = useState(false);
  useEffect(() => {
    let timer = 0;
    const onPending = (e: Event) => {
      const n = (e as CustomEvent<number>).detail;
      window.clearTimeout(timer);
      // 請求很快完成時不閃爍：延遲 120ms 才顯示
      if (n > 0) timer = window.setTimeout(() => setActive(true), 120);
      else setActive(false);
    };
    window.addEventListener("api:pending", onPending);
    return () => {
      window.removeEventListener("api:pending", onPending);
      window.clearTimeout(timer);
    };
  }, []);
  return <div className={`top-progress ${active ? "on" : ""}`} aria-hidden="true" />;
}

/** 進場時展開的水平長條（用於權重、評分） */
export function GrowBar({ value, max = 1, color = "var(--accent)" }: { value: number; max?: number; color?: string }) {
  const [w, setW] = useState(0);
  useEffect(() => {
    const id = requestAnimationFrame(() => setW(Math.max(0, Math.min(1, value / max))));
    return () => cancelAnimationFrame(id);
  }, [value, max]);
  return (
    <div className="growbar">
      <div className="growbar-fill" style={{ width: `${w * 100}%`, background: color }} />
    </div>
  );
}
