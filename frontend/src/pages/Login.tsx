import { FormEvent, useState } from "react";
import { useAuth } from "../auth";
import { LANGS, t, useLang, type Lang } from "../i18n";

export default function Login() {
  const { login, register } = useAuth();
  const { lang, setLang } = useLang();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [email, setEmail] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const onSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError("");
    if (mode === "register" && password !== confirm) {
      setError(t("兩次輸入的密碼不一致"));
      return;
    }
    setBusy(true);
    try {
      if (mode === "login") await login(username.trim(), password);
      else await register(username.trim(), password, email.trim());
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="login-wrap">
      <form className="login-card" onSubmit={onSubmit}>
        <div className="login-top">
          <div className="login-brand">📈 FinAnalyzer</div>
          <select className="small lang-select" value={lang} onChange={(e) => setLang(e.target.value as Lang)} aria-label="Language">
            {LANGS.map(([k, label]) => <option key={k} value={k}>{label}</option>)}
          </select>
        </div>
        <p className="muted">{t("投資金融商品分析平台")}</p>
        <div className="segmented full">
          <button type="button" className={mode === "login" ? "active" : ""} onClick={() => setMode("login")}>
            {t("登入")}
          </button>
          <button type="button" className={mode === "register" ? "active" : ""} onClick={() => setMode("register")}>
            {t("註冊")}
          </button>
        </div>
        <label>
          {t("帳號")}
          <input value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" required
            minLength={3} maxLength={50} pattern="[A-Za-z0-9_.\-]+" title={t("英數字、底線、點或減號")} />
          {mode === "register" && <small className="muted">{t("3～50 個字元，可用英數字、底線、點或減號")}</small>}
        </label>
        {mode === "register" && (
          <label>
            {t("Email（選填）")}
            <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" />
          </label>
        )}
        <label>
          {t("密碼")}
          <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} required
            minLength={mode === "register" ? 8 : 1} maxLength={72}
            autoComplete={mode === "login" ? "current-password" : "new-password"} />
          {mode === "register" && <small className="muted">{t("至少 8 個字元")}</small>}
        </label>
        {mode === "register" && (
          <label>
            {t("確認密碼")}
            <input type="password" value={confirm} onChange={(e) => setConfirm(e.target.value)} required
              autoComplete="new-password" />
          </label>
        )}
        {error && <p className="error">{error}</p>}
        <button disabled={busy}>{busy ? t("處理中…") : mode === "login" ? t("登入") : t("建立帳號")}</button>
        <p className="muted small-text">{t("登入後的每一次操作都會記錄下來，可在「活動紀錄」查看。")}</p>
      </form>
    </div>
  );
}
