import { createContext, Fragment, ReactNode, useContext, useEffect, useState } from "react";
import en from "./locales/en.json";
import ja from "./locales/ja.json";

/**
 * 介面語言。翻譯鍵就是繁體中文原文：t("觀察清單") → "Watchlist"。
 * 字典沒有的鍵直接顯示中文，不會出現空白或鍵名。scripts/i18n-check.mjs 會在建置時檢查漏翻。
 */
export type Lang = "zh-TW" | "en" | "ja";
export const LANGS: Array<[Lang, string]> = [
  ["zh-TW", "繁體中文"], // i18n-ignore
  ["en", "English"],
  ["ja", "日本語"], // i18n-ignore
];

const KEY = "fa_lang";
const DICTS: Record<Lang, Record<string, string> | null> = { "zh-TW": null, en, ja };

function isLang(v: unknown): v is Lang {
  return v === "zh-TW" || v === "en" || v === "ja";
}

function detect(): Lang {
  try {
    const saved = localStorage.getItem(KEY);
    if (isLang(saved)) return saved;
  } catch {
    /* ignore */
  }
  for (const l of navigator.languages ?? [navigator.language]) {
    const x = (l || "").toLowerCase();
    if (x.startsWith("zh")) return "zh-TW";
    if (x.startsWith("ja")) return "ja";
    if (x.startsWith("en")) return "en";
  }
  return "zh-TW";
}

let current: Lang = detect();

/** 目前語言（非 React 的程式碼使用，例如 API 請求的 Accept-Language） */
export const getLang = (): Lang => current;

type Vars = Record<string, string | number>;

function lookup(text: string): string {
  const dict = DICTS[current];
  return (dict && dict[text]) || text;
}

/** 翻譯文字並代入 {變數}：t("新增 {n} 筆", { n: 3 }) */
export function t(text: string, vars?: Vars): string {
  const s = lookup(text);
  return vars ? s.replace(/\{(\w+)\}/g, (m, k: string) => (k in vars ? String(vars[k]) : m)) : s;
}

/** 同 t()，但變數可以是 React 元素：tn("新版本 {v} 已部署", { v: <b>1.6.0</b> }) */
export function tn(text: string, vars: Record<string, ReactNode>): ReactNode {
  return lookup(text)
    .split(/(\{\w+\})/)
    .map((part, i) => {
      const m = /^\{(\w+)\}$/.exec(part);
      return <Fragment key={i}>{m && m[1] in vars ? vars[m[1]] : part}</Fragment>;
    });
}

/** 標記常數中的文字要翻譯（顯示時再用 t() 翻譯），讓檢查腳本找得到 */
export const tk = <T extends string>(s: T): T => s;

/** 讀取時才翻譯的對照表：LABEL[k] 回傳目前語言的文字（值要用 tk() 標記） */
export function translated<K extends PropertyKey>(map: Record<K, string>): Record<K, string> {
  return new Proxy(map, {
    get: (o, k) => (typeof k === "string" && k in o ? t((o as Record<string, string>)[k]) : undefined),
  });
}

/** 大數字縮寫：中文、日文用兆／億／萬，英文用 T／B／M */
export function bigNumber(v: number, num: (v: number, digits: number) => string): string {
  const a = Math.abs(v);
  if (current === "en") {
    if (a >= 1e12) return `${(v / 1e12).toFixed(2)}T`;
    if (a >= 1e9) return `${(v / 1e9).toFixed(2)}B`;
    if (a >= 1e6) return `${(v / 1e6).toFixed(1)}M`;
    return num(v, 0);
  }
  const wan = current === "ja" ? "万" : "萬"; // i18n-ignore
  if (a >= 1e12) return `${(v / 1e12).toFixed(2)} 兆`; // i18n-ignore
  if (a >= 1e8) return `${(v / 1e8).toFixed(1)} 億`; // i18n-ignore
  if (a >= 1e4) return `${(v / 1e4).toFixed(0)} ${wan}`;
  return num(v, 0);
}

/** 日期時間依介面語言顯示 */
export const fmtDateTime = (v: string | number | Date, opts?: Intl.DateTimeFormatOptions) =>
  new Date(v).toLocaleString(current, opts);
export const fmtDate = (v: string | number | Date, opts?: Intl.DateTimeFormatOptions) =>
  new Date(v).toLocaleDateString(current, opts);

const LangContext = createContext<{ lang: Lang; setLang: (l: Lang) => void } | null>(null);

export function LangProvider({ children }: { children: ReactNode }) {
  const [lang, setLangState] = useState<Lang>(current);

  const setLang = (l: Lang) => {
    current = l;
    try {
      localStorage.setItem(KEY, l);
    } catch {
      /* ignore */
    }
    setLangState(l);
  };

  useEffect(() => {
    document.documentElement.lang = lang;
    document.title = t("FinAnalyzer 投資分析平台");
  }, [lang]);

  // 換語言時重新掛載整個畫面：各頁重新以新語言顯示，並重新向後端取得該語言的說明文字
  return (
    <LangContext.Provider value={{ lang, setLang }}>
      <Fragment key={lang}>{children}</Fragment>
    </LangContext.Provider>
  );
}

export function useLang() {
  const ctx = useContext(LangContext);
  if (!ctx) throw new Error("useLang must be used inside LangProvider");
  return ctx;
}
