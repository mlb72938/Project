import { NavLink, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { useAuth } from "./auth";
import { TopProgress } from "./components/motion";
import Activity from "./pages/Activity";
import Allocation from "./pages/Allocation";
import AssetDetail from "./pages/AssetDetail";
import Compare from "./pages/Compare";
import Login from "./pages/Login";
import Market from "./pages/Market";
import Portfolio from "./pages/Portfolio";
import Watchlist from "./pages/Watchlist";

export default function App() {
  const { user, ready, logout } = useAuth();
  const location = useLocation();

  if (!ready) return <div className="login-wrap"><div className="spinner" /></div>;
  if (!user)
    return (
      <>
        <TopProgress />
        <Login />
      </>
    );

  return (
    <div className="layout">
      <TopProgress />
      <header className="topbar">
        <span className="brand">📈 FinAnalyzer</span>
        <nav>
          <NavLink to="/market">市場概況</NavLink>
          <NavLink to="/" end>觀察清單</NavLink>
          <NavLink to="/compare">比較分析</NavLink>
          <NavLink to="/portfolio">投資組合</NavLink>
          <NavLink to="/allocation">資產配置</NavLink>
          <NavLink to="/activity">活動紀錄</NavLink>
        </nav>
        <div className="spacer" />
        <span className="muted">👤 {user.username}</span>
        <button className="ghost" onClick={logout}>登出</button>
      </header>
      {/* key 隨路徑改變 → 每次換頁重新播放進場動畫 */}
      <main className="content page-transition" key={location.pathname}>
        <Routes location={location}>
          <Route path="/" element={<Watchlist />} />
          <Route path="/market" element={<Market />} />
          <Route path="/symbol/:symbol" element={<AssetDetail />} />
          <Route path="/compare" element={<Compare />} />
          <Route path="/portfolio" element={<Portfolio />} />
          <Route path="/allocation" element={<Allocation />} />
          <Route path="/activity" element={<Activity />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </main>
      <footer className="footer">本平台數據與訊號僅供學習參考，不構成任何投資建議。</footer>
    </div>
  );
}
