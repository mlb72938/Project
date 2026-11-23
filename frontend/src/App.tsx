import { useEffect, useState } from "react";
import { NavLink, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { useAuth } from "./auth";
import Icon from "./components/Icon";
import { TopProgress } from "./components/motion";
import UpdateBanner from "./components/UpdateBanner";
import Activity from "./pages/Activity";
import Allocation from "./pages/Allocation";
import AssetDetail from "./pages/AssetDetail";
import Compare from "./pages/Compare";
import Etf from "./pages/Etf";
import Login from "./pages/Login";
import Market from "./pages/Market";
import Portfolio from "./pages/Portfolio";
import Settings from "./pages/Settings";
import System from "./pages/System";
import Watchlist from "./pages/Watchlist";
import { useTheme } from "./theme";
import { APP_VERSION } from "./version";

const NAV: Array<{ label: string; items: Array<[string, string, string, boolean?]> }> = [
  { label: "市場", items: [["/market", "市場概況", "market"], ["/", "觀察清單", "star", true], ["/compare", "比較分析", "compare"], ["/etf", "ETF 比較", "layers"]] },
  { label: "投資", items: [["/portfolio", "投資組合", "briefcase"], ["/allocation", "資產配置", "pie"]] },
  { label: "系統", items: [["/activity", "活動紀錄", "clock"], ["/system", "系統狀態", "server"], ["/settings", "設定", "settings"]] },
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
      <aside className="sidebar" aria-label="主選單">
        <div className="brand-row">
          <div className="logo"><Icon name="market" size={18} /></div>
          <div className="brand-name">FinAnalyzer<small>投資分析平台</small></div>
        </div>
        {NAV.map((g) => (
          <nav className="nav-group" key={g.label}>
            <div className="nav-label">{g.label}</div>
            {g.items.map(([to, label, icon, end]) => (
              <NavLink key={to} to={to} end={end} className="nav-item" title={theme.collapsed ? label : undefined}>
                <Icon name={icon} />
                <span className="nav-text">{label}</span>
              </NavLink>
            ))}
          </nav>
        ))}
        <div className="sidebar-foot">
          <button className="icon-btn collapse-btn" onClick={() => theme.set({ collapsed: !theme.collapsed })}
            title={theme.collapsed ? "展開側欄" : "收合側欄"} aria-label="切換側欄寬度">
            <Icon name="sidebar" />
          </button>
        </div>
      </aside>
      <div className="backdrop" onClick={() => setNavOpen(false)} />

      <div className="main">
        <header className="appbar">
          <button className="icon-btn menu-btn" onClick={() => setNavOpen(true)} aria-label="開啟選單"><Icon name="menu" /></button>
          <div className="spacer" />
          <span className="version-badge" title="目前前端版本">v{APP_VERSION}</span>
          <button className="icon-btn" onClick={theme.cycleMode} aria-label="切換深淺色"
            title={theme.resolved === "dark" ? "切換為淺色" : "切換為深色"}>
            <Icon name={theme.resolved === "dark" ? "sun" : "moon"} />
          </button>
          <NavLink to="/settings" className="user-chip" title="個人設定">
            <span className="avatar">{user.username.slice(0, 1).toUpperCase()}</span>
            <span className="hide-sm">{user.username}</span>
          </NavLink>
          <button className="icon-btn" onClick={logout} title="登出" aria-label="登出"><Icon name="logout" /></button>
        </header>

        {/* key 隨路徑改變 → 每次換頁重新播放進場動畫 */}
        <main className="content page-transition" key={location.pathname}>
          <Routes location={location}>
            <Route path="/" element={<Watchlist />} />
            <Route path="/market" element={<Market />} />
            <Route path="/symbol/:symbol" element={<AssetDetail />} />
            <Route path="/compare" element={<Compare />} />
            <Route path="/etf" element={<Etf />} />
            <Route path="/portfolio" element={<Portfolio />} />
            <Route path="/allocation" element={<Allocation />} />
            <Route path="/activity" element={<Activity />} />
            <Route path="/system" element={<System />} />
            <Route path="/settings" element={<Settings />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </main>
        <footer className="footer">
          <span>FinAnalyzer v{APP_VERSION}</span>
          <span>本平台數據與訊號僅供學習參考，不構成任何投資建議。</span>
        </footer>
      </div>
      <UpdateBanner />
    </div>
  );
}
