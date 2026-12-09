import { tk } from "./i18n";
import { createContext, ReactNode, useContext, useEffect, useState } from "react";

export type ThemeMode = "system" | "light" | "dark";
export type Accent = "blue" | "teal" | "magenta" | "amber" | "rose";
export type UpDown = "tw" | "us";

interface Prefs {
  mode: ThemeMode;
  accent: Accent;
  updown: UpDown;
  collapsed: boolean;
}

const DEFAULTS: Prefs = { mode: "system", accent: "blue", updown: "tw", collapsed: false };
const KEY = "fa_appearance";

function load(): Prefs {
  try {
    const p = { ...DEFAULTS, ...JSON.parse(localStorage.getItem(KEY) || "{}") };
    // 「紫羅蘭」和海軍藍太接近，已換成「洋紅」；舊設定自動改過去
    if ((p.accent as string) === "violet") p.accent = "magenta";
    if (!ACCENTS.some(([k]) => k === p.accent)) p.accent = DEFAULTS.accent;
    return p;
  } catch {
    return DEFAULTS;
  }
}

interface ThemeState extends Prefs {
  resolved: "light" | "dark";
  set: (patch: Partial<Prefs>) => void;
  cycleMode: () => void;
}

const ThemeContext = createContext<ThemeState | null>(null);

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [prefs, setPrefs] = useState<Prefs>(load);
  const [systemDark, setSystemDark] = useState(() => window.matchMedia?.("(prefers-color-scheme: dark)").matches ?? false);

  useEffect(() => {
    const mq = window.matchMedia?.("(prefers-color-scheme: dark)");
    const onChange = (e: MediaQueryListEvent) => setSystemDark(e.matches);
    mq?.addEventListener("change", onChange);
    return () => mq?.removeEventListener("change", onChange);
  }, []);

  useEffect(() => {
    const root = document.documentElement;
    if (prefs.mode === "system") root.removeAttribute("data-theme");
    else root.setAttribute("data-theme", prefs.mode);
    root.setAttribute("data-accent", prefs.accent);
    root.setAttribute("data-updown", prefs.updown);
    try {
      localStorage.setItem(KEY, JSON.stringify(prefs));
    } catch {
      /* ignore */
    }
  }, [prefs]);

  const set = (patch: Partial<Prefs>) => {
    const visual = patch.mode !== undefined || patch.accent !== undefined || patch.updown !== undefined;
    const root = document.documentElement;
    if (visual && !window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) {
      root.classList.add("theme-switching");
      window.setTimeout(() => root.classList.remove("theme-switching"), 400);
    }
    setPrefs((p) => ({ ...p, ...patch }));
  };

  const resolved = prefs.mode === "system" ? (systemDark ? "dark" : "light") : prefs.mode;
  const cycleMode = () => set({ mode: resolved === "dark" ? "light" : "dark" });

  return <ThemeContext.Provider value={{ ...prefs, resolved, set, cycleMode }}>{children}</ThemeContext.Provider>;
}

export function useTheme() {
  const ctx = useContext(ThemeContext);
  if (!ctx) throw new Error("useTheme must be used inside ThemeProvider");
  return ctx;
}

export const ACCENTS: Array<[Accent, string, string]> = [
  ["blue", tk("海軍藍"), "#2563eb"],
  ["teal", tk("松石綠"), "#0d9488"],
  ["magenta", tk("洋紅"), "#a21caf"],
  ["amber", tk("琥珀橘"), "#c2410c"],
  ["rose", tk("胭脂紅"), "#be123c"],
];
