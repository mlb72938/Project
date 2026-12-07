import { FormEvent, useState } from "react";
import { useAuth } from "../auth";

export default function Login() {
  const { login, register } = useAuth();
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
      setError("兩次輸入的密碼不一致");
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
        <div className="login-brand">📈 FinAnalyzer</div>
        <p className="muted">投資金融商品分析平台</p>
        <div className="segmented full">
          <button type="button" className={mode === "login" ? "active" : ""} onClick={() => setMode("login")}>
            登入
          </button>
          <button type="button" className={mode === "register" ? "active" : ""} onClick={() => setMode("register")}>
            註冊
          </button>
        </div>
        <label>
          帳號
          <input value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" required
            minLength={3} maxLength={50} pattern="[A-Za-z0-9_.\-]+" title="英數字、底線、點或減號" />
          {mode === "register" && <small className="muted">3～50 個字元，可用英數字、底線、點或減號</small>}
        </label>
        {mode === "register" && (
          <label>
            Email（選填）
            <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" />
          </label>
        )}
        <label>
          密碼
          <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} required
            minLength={mode === "register" ? 8 : 1} maxLength={72}
            autoComplete={mode === "login" ? "current-password" : "new-password"} />
          {mode === "register" && <small className="muted">至少 8 個字元</small>}
        </label>
        {mode === "register" && (
          <label>
            確認密碼
            <input type="password" value={confirm} onChange={(e) => setConfirm(e.target.value)} required
              autoComplete="new-password" />
          </label>
        )}
        {error && <p className="error">{error}</p>}
        <button disabled={busy}>{busy ? "處理中…" : mode === "login" ? "登入" : "建立帳號"}</button>
        <p className="muted small-text">登入後的每一次操作都會記錄下來，可在「活動紀錄」查看。</p>
      </form>
    </div>
  );
}
