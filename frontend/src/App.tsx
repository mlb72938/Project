import { NavLink, Route, Routes } from "react-router-dom";
import Watchlist from "./pages/Watchlist";
import AssetDetail from "./pages/AssetDetail";
import Compare from "./pages/Compare";
import Portfolio from "./pages/Portfolio";

export default function App() {
  return (
    <div className="layout">
      <header className="topbar">
        <span className="brand">📈 FinAnalyzer</span>
        <nav>
          <NavLink to="/" end>觀察清單</NavLink>
          <NavLink to="/compare">比較分析</NavLink>
          <NavLink to="/portfolio">投資組合</NavLink>
        </nav>
      </header>
      <main className="content">
        <Routes>
          <Route path="/" element={<Watchlist />} />
          <Route path="/symbol/:symbol" element={<AssetDetail />} />
          <Route path="/compare" element={<Compare />} />
          <Route path="/portfolio" element={<Portfolio />} />
        </Routes>
      </main>
      <footer className="footer">本平台數據與訊號僅供學習參考，不構成任何投資建議。</footer>
    </div>
  );
}
