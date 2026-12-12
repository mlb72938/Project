import { useState } from "react";
import { api, type BaseCurrency, type RiskProfile } from "../api";
import { useAuth } from "../auth";
import { LANGS, t, tk, useLang } from "../i18n";
import { ACCENTS, type ThemeMode, useTheme } from "../theme";

const MODES: Array<[ThemeMode, string, string, [string, string, string]]> = [
  ["system", tk("跟隨系統"), tk("依作業系統的深淺色設定自動切換"), ["#f4f6f9", "#0b1017", "#2563eb"]],
  ["light", tk("淺色"), tk("明亮背景，適合白天與投影"), ["#f4f6f9", "#ffffff", "#2563eb"]],
  ["dark", tk("深色"), tk("低亮度背景，長時間看盤較不刺眼"), ["#0b1017", "#121923", "#6ea8ff"]],
];

const CURRENCIES: Array<[BaseCurrency, string]> = [
  ["TWD", tk("新台幣")],
  ["USD", tk("美元")],
  ["JPY", tk("日圓")],
  ["EUR", tk("歐元")],
  ["HKD", tk("港幣")],
];

const PROFILES: Array<[RiskProfile, string, string]> = [
  ["conservative", tk("保守型"), tk("可承受 RR1～RR2，重視本金安全；單一部位上限 5%")],
  ["balanced", tk("穩健型"), tk("可承受至 RR4，追求風險與報酬平衡；單一部位上限 10%")],
  ["aggressive", tk("積極型"), tk("可承受 RR5 高波動商品；單一部位上限 20%")],
];

export default function Settings() {
  const theme = useTheme();
  const { user, setUser, changePassword } = useAuth();
  const { lang, setLang } = useLang();
  const [email, setEmail] = useState(user?.email ?? "");
  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");
  const [pw, setPw] = useState({ current: "", next: "", again: "" });
  const [pwBusy, setPwBusy] = useState(false);

  const submitPassword = async () => {
    setError("");
    if (pw.next !== pw.again) {
      setError(t("兩次輸入的新密碼不一致"));
      return;
    }
    setPwBusy(true);
    try {
      await changePassword(pw.current, pw.next);
      setPw({ current: "", next: "", again: "" });
      setMsg(t("密碼已變更；其他裝置需要重新登入。"));
      window.setTimeout(() => setMsg(""), 4000);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setPwBusy(false);
    }
  };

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
      <h1>{t("設定")}</h1>
      {msg && <p className="info">{msg}</p>}
      {error && <p className="error">{error}</p>}

      <h2>{t("帳號")}</h2>
      <form className="toolbar" onSubmit={(e) => { e.preventDefault(); save({ email }, t("已更新 Email")); }}>
        <input value={user?.username ?? ""} disabled aria-label={t("帳號")} />
        <input type="email" placeholder={t("Email（選填）")} value={email} onChange={(e) => setEmail(e.target.value)} aria-label="Email" />
        <button>{t("儲存")}</button>
      </form>

      <h2>{t("變更密碼")}</h2>
      <form className="toolbar" onSubmit={(e) => { e.preventDefault(); submitPassword(); }}>
        <input type="password" autoComplete="current-password" required placeholder={t("目前的密碼")} aria-label={t("目前的密碼")}
          value={pw.current} onChange={(e) => setPw({ ...pw, current: e.target.value })} />
        <input type="password" autoComplete="new-password" required minLength={8} maxLength={72} placeholder={t("新密碼（至少 8 個字元）")} aria-label={t("新密碼")}
          value={pw.next} onChange={(e) => setPw({ ...pw, next: e.target.value })} />
        <input type="password" autoComplete="new-password" required minLength={8} maxLength={72} placeholder={t("再輸入一次新密碼")} aria-label={t("再輸入一次新密碼")}
          value={pw.again} onChange={(e) => setPw({ ...pw, again: e.target.value })} />
        <button disabled={pwBusy}>{t("變更密碼")}</button>
      </form>
      <p className="muted small-text">{t("連續輸錯 5 次密碼，帳號會鎖定 15 分鐘。")}</p>

      <h2>{t("語言")}</h2>
      <div className="option-grid">
        {LANGS.map(([k, label]) => (
          <button key={k} className={`option ${lang === k ? "active" : ""}`} onClick={() => setLang(k)} lang={k}>
            <b>{label}</b>
          </button>
        ))}
      </div>

      <h2>{t("投資屬性")}</h2>
      <p className="muted small-text">{t("決定「綜合評價」中的適合度判斷與建議的單一部位上限。")}</p>
      <div className="option-grid">
        {PROFILES.map(([k, label, desc]) => (
          <button key={k} className={`option ${user?.risk_profile === k ? "active" : ""}`}
            onClick={() => save({ risk_profile: k }, t("投資屬性已設定為{label}", { label: t(label) }))}>
            <b>{t(label)}</b>
            <small>{t(desc)}</small>
          </button>
        ))}
      </div>

      <h2>{t("基準幣別")}</h2>
      <p className="muted small-text">{t("同時持有台股與海外商品時，投資組合的總值、損益、權重與資產配置都會先換算成這個幣別再計算。")}</p>
      <div className="option-grid">
        {CURRENCIES.map(([k, label]) => (
          <button key={k} className={`option ${user?.base_currency === k ? "active" : ""}`}
            onClick={() => save({ base_currency: k }, t("基準幣別已設定為{label}（{code}）", { label: t(label), code: k }))}>
            <b>{k}</b>
            <small>{t(label)}</small>
          </button>
        ))}
      </div>

      <h2>{t("外觀主題")}</h2>
      <div className="option-grid stagger">
        {MODES.map(([m, label, desc, [a, b, c]]) => (
          <button key={m} className={`option ${theme.mode === m ? "active" : ""}`} onClick={() => theme.set({ mode: m })}>
            <div className="theme-preview"><span style={{ background: a }} /><span style={{ background: b }} /><span style={{ background: c, flex: 0.35 }} /></div>
            <b>{t(label)}</b>
            <small>{t(desc)}</small>
          </button>
        ))}
      </div>

      <h2>{t("強調色")}</h2>
      <div className="option-grid">
        {ACCENTS.map(([k, label, color]) => (
          <button key={k} className={`option ${theme.accent === k ? "active" : ""}`} onClick={() => theme.set({ accent: k })}>
            <span className="swatch" style={{ background: color }} />
            <b>{t(label)}</b>
          </button>
        ))}
      </div>

      <h2>{t("漲跌顏色")}</h2>
      <div className="option-grid">
        <button className={`option ${theme.updown === "tw" ? "active" : ""}`} onClick={() => theme.set({ updown: "tw" })}>
          <b><span style={{ color: "var(--red)" }}>{t("▲ 紅漲")}</span>{"　"}<span style={{ color: "var(--green)" }}>{t("▼ 綠跌")}</span></b>
          <small>{t("台股、陸股慣例")}</small>
        </button>
        <button className={`option ${theme.updown === "us" ? "active" : ""}`} onClick={() => theme.set({ updown: "us" })}>
          <b><span style={{ color: "var(--green)" }}>{t("▲ 綠漲")}</span>{"　"}<span style={{ color: "var(--red)" }}>{t("▼ 紅跌")}</span></b>
          <small>{t("美股、歐股慣例")}</small>
        </button>
      </div>
    </section>
  );
}
