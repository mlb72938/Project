import { lazy, Suspense, useEffect, useState } from "react";
import { NavLink, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { useAuth } from "./auth";
import Icon from "./components/Icon";
import { MovedTabs, TopProgress } from "./components/motion";
import UpdateBanner from "./components/UpdateBanner";
import Login from "./pages/Login";
import { useTheme } from "./theme";
import { APP_VERSION } from "./version";
import { t, tk } from "./i18n";

// 頁面需要時才載入：圖表套件（約 520 KB）不會跟著登入頁一起下載
const Activity = lazy(() => import("./pages/Activity"));
const Allocation = lazy(() => import("./pages/Allocation"));
const AssetDetail = lazy(() => import("./pages/AssetDetail"));
const Compare = lazy(() => import("./pages/Compare"));
const Etf = lazy(() => import("./pages/Etf"));
const Market = lazy(() => import("./pages/Market"));
const Portfolio = lazy(() => import("./pages/Portfolio"));
const Settings = lazy(() => import("./pages/Settings"));
const System = lazy(() => import("./pages/System"));
const Watchlist = lazy(() => import("./pages/Watchlist"));

// 2026-12 分頁重新分組前的網址
const MOVED_MARKET = { rates: "tab=us", sectors: "tab=us&view=sectors", dividends: "tab=tw&view=dividends" };
const MOVED_ETF = { performance: "" };

const NAV: Array<{ label: string; items: Array<[string, string, string, boolean?]> }> = [
  { label: tk("市場"), items: [["/market", tk("市場概況"), "market"], ["/", tk("觀察清單"), "star", true], ["/compare", tk("比較分析"), "compare"], ["/etf", tk("ETF 比較"), "layers"]] },
  { label: tk("投資"), items: [["/portfolio", tk("投資組合"), "briefcase"], ["/allocation", tk("資產配置"), "pie"]] },
  { label: tk("系統"), items: [["/activity", tk("活動紀錄"), "clock"], ["/system", tk("系統狀態"), "server"], ["/settings", tk("設定"), "settings"]] },
];

export default function App() {
  const { user, ready, logout } = useAuth();
  const theme = useTheme();
  const location = useLocation();
  const [navOpen, setNavOpen] = useState(false);

  useEffect(() => setNavOpen(false), [location.pathname]);

  if (!ready) return <div className="login-wrap"><div className="spinner" /></div>;
  if (!user)
    return (
      <>
        <TopProgress />
        <Login />
      </>
    );

  return (
    <div className={`app ${theme.collapsed ? "collapsed" : ""} ${navOpen ? "nav-open" : ""}`}>
      <TopProgress />
      <aside className="sidebar" aria-label={t("主選單")}>
        <div className="brand-row">
          <div className="logo"><Icon name="market" size={18} /></div>
          <div className="brand-name">FinAnalyzer<small>{t("投資分析平台")}</small></div>
        </div>
        {NAV.map((g) => (
          <nav className="nav-group" key={g.label}>
            <div className="nav-label">{t(g.label)}</div>
            {g.items.map(([to, label, icon, end]) => (
              <NavLink key={to} to={to} end={end} className="nav-item" title={theme.collapsed ? t(label) : undefined}>
                <Icon name={icon} />
                <span className="nav-text">{t(label)}</span>
              </NavLink>
            ))}
          </nav>
        ))}
        <div className="sidebar-foot">
          <button className="icon-btn collapse-btn" onClick={() => theme.set({ collapsed: !theme.collapsed })}
            title={theme.collapsed ? t("展開側欄") : t("收合側欄")} aria-label={t("切換側欄寬度")}>
            <Icon name="sidebar" />
          </button>
        </div>
      </aside>
      <div className="backdrop" onClick={() => setNavOpen(false)} />

      <div className="main">
        <header className="appbar">
          <button className="icon-btn menu-btn" onClick={() => setNavOpen(true)} aria-label={t("開啟選單")}><Icon name="menu" /></button>
          <div className="spacer" />
          <span className="version-badge" title={t("目前前端版本")}>v{APP_VERSION}</span>
          <button className="icon-btn" onClick={theme.cycleMode} aria-label={t("切換深淺色")}
            title={theme.resolved === "dark" ? t("切換為淺色") : t("切換為深色")}>
            <Icon name={theme.resolved === "dark" ? "sun" : "moon"} />
          </button>
          <NavLink to="/settings" className="user-chip" title={t("個人設定")}>
            <span className="avatar">{user.username.slice(0, 1).toUpperCase()}</span>
            <span className="hide-sm">{user.username}</span>
          </NavLink>
          <button className="icon-btn" onClick={logout} title={t("登出")} aria-label={t("登出")}><Icon name="logout" /></button>
        </header>

        {/* key 隨路徑改變 → 每次換頁重新播放進場動畫 */}
        <main className="content page-transition" key={location.pathname}>
          <Suspense fallback={<div className="page-loading" role="status" aria-label={t("載入中")}><div className="spinner" /></div>}>
          <Routes location={location}>
            <Route path="/" element={<Watchlist />} />
            <Route path="/market" element={<MovedTabs moved={MOVED_MARKET}><Market /></MovedTabs>} />
            <Route path="/symbol/:symbol" element={<AssetDetail />} />
            <Route path="/compare" element={<Compare />} />
            <Route path="/etf" element={<MovedTabs moved={MOVED_ETF}><Etf /></MovedTabs>} />
            <Route path="/portfolio" element={<Portfolio />} />
            <Route path="/allocation" element={<Allocation />} />
            <Route path="/activity" element={<Activity />} />
            <Route path="/system" element={<System />} />
            <Route path="/settings" element={<Settings />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
          </Suspense>
        </main>
        <footer className="footer">
          <span>FinAnalyzer v{APP_VERSION}</span>
          <span>{t("本平台數據與訊號僅供學習參考，不構成任何投資建議。")}</span>
        </footer>
      </div>
      <UpdateBanner />
    </div>
  );
}
