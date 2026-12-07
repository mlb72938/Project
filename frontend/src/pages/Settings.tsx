import { useState } from "react";
import { api, type BaseCurrency, type RiskProfile } from "../api";
import { useAuth } from "../auth";
import { ACCENTS, type ThemeMode, useTheme } from "../theme";

const MODES: Array<[ThemeMode, string, string, [string, string, string]]> = [
  ["system", "跟隨系統", "依作業系統的深淺色設定自動切換", ["#f4f6f9", "#0b1017", "#2563eb"]],
  ["light", "淺色", "明亮背景，適合白天與投影", ["#f4f6f9", "#ffffff", "#2563eb"]],
  ["dark", "深色", "低亮度背景，長時間看盤較不刺眼", ["#0b1017", "#121923", "#6ea8ff"]],
];

const CURRENCIES: Array<[BaseCurrency, string]> = [
  ["TWD", "新台幣"],
  ["USD", "美元"],
  ["JPY", "日圓"],
  ["EUR", "歐元"],
  ["HKD", "港幣"],
];

const PROFILES: Array<[RiskProfile, string, string]> = [
  ["conservative", "保守型", "可承受 RR1～RR2，重視本金安全；單一部位上限 5%"],
  ["balanced", "穩健型", "可承受至 RR4，追求風險與報酬平衡；單一部位上限 10%"],
  ["aggressive", "積極型", "可承受 RR5 高波動商品；單一部位上限 20%"],
];

export default function Settings() {
  const theme = useTheme();
  const { user, setUser } = useAuth();
  const [email, setEmail] = useState(user?.email ?? "");
  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");

  const save = async (patch: Parameters<typeof api.updateMe>[0], ok: string) => {
    setError("");
    try {
      setUser(await api.updateMe(patch));
      setMsg(ok);
      window.setTimeout(() => setMsg(""), 2500);
    } catch (e) {
      setError((e as Error).message);
    }
  };

  return (
    <section>
      <h1>設定</h1>
      {msg && <p className="info">{msg}</p>}
      {error && <p className="error">{error}</p>}

      <h2>帳號</h2>
      <form className="toolbar" onSubmit={(e) => { e.preventDefault(); save({ email }, "已更新 Email"); }}>
        <input value={user?.username ?? ""} disabled aria-label="帳號" />
        <input type="email" placeholder="Email（選填）" value={email} onChange={(e) => setEmail(e.target.value)} aria-label="Email" />
        <button>儲存</button>
      </form>

      <h2>投資屬性</h2>
      <p className="muted small-text">決定「綜合評價」中的適合度判斷與建議的單一部位上限。</p>
      <div className="option-grid">
        {PROFILES.map(([k, label, desc]) => (
          <button key={k} className={`option ${user?.risk_profile === k ? "active" : ""}`}
            onClick={() => save({ risk_profile: k }, `投資屬性已設定為${label}`)}>
            <b>{label}</b>
            <small>{desc}</small>
          </button>
        ))}
      </div>

      <h2>基準幣別</h2>
      <p className="muted small-text">同時持有台股與海外商品時，投資組合的總值、損益、權重與資產配置都會先換算成這個幣別再計算。</p>
      <div className="option-grid">
        {CURRENCIES.map(([k, label]) => (
          <button key={k} className={`option ${user?.base_currency === k ? "active" : ""}`}
            onClick={() => save({ base_currency: k }, `基準幣別已設定為${label}（${k}）`)}>
            <b>{k}</b>
            <small>{label}</small>
          </button>
        ))}
      </div>

      <h2>外觀主題</h2>
      <div className="option-grid stagger">
        {MODES.map(([m, label, desc, [a, b, c]]) => (
          <button key={m} className={`option ${theme.mode === m ? "active" : ""}`} onClick={() => theme.set({ mode: m })}>
            <div className="theme-preview"><span style={{ background: a }} /><span style={{ background: b }} /><span style={{ background: c, flex: 0.35 }} /></div>
            <b>{label}</b>
            <small>{desc}</small>
          </button>
        ))}
      </div>

      <h2>強調色</h2>
      <div className="option-grid">
        {ACCENTS.map(([k, label, color]) => (
          <button key={k} className={`option ${theme.accent === k ? "active" : ""}`} onClick={() => theme.set({ accent: k })}>
            <span className="swatch" style={{ background: color }} />
            <b>{label}</b>
          </button>
        ))}
      </div>

      <h2>漲跌顏色</h2>
      <div className="option-grid">
        <button className={`option ${theme.updown === "tw" ? "active" : ""}`} onClick={() => theme.set({ updown: "tw" })}>
          <b><span style={{ color: "var(--red)" }}>▲ 紅漲</span>　<span style={{ color: "var(--green)" }}>▼ 綠跌</span></b>
          <small>台股、陸股慣例</small>
        </button>
        <button className={`option ${theme.updown === "us" ? "active" : ""}`} onClick={() => theme.set({ updown: "us" })}>
          <b><span style={{ color: "var(--green)" }}>▲ 綠漲</span>　<span style={{ color: "var(--red)" }}>▼ 紅跌</span></b>
          <small>美股、歐股慣例</small>
        </button>
      </div>
    </section>
  );
}
