import { useEffect, useState } from "react";
import { api } from "../api";
import { APP_SHA } from "../version";

/** 定期比對後端版本；部署新版後提示使用者重新整理。 */
export default function UpdateBanner() {
  const [next, setNext] = useState<string | null>(null);
  const [dismissed, setDismissed] = useState(false);

  useEffect(() => {
    if (APP_SHA === "local") return; // 開發模式不檢查
    const check = () =>
      api.version().then((v) => {
        if (v.git_sha !== "local" && v.git_sha !== APP_SHA) setNext(v.version);
      }).catch(() => {});
    check();
    const id = window.setInterval(check, 5 * 60 * 1000);
    const onVisible = () => document.visibilityState === "visible" && check();
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      window.clearInterval(id);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, []);

  if (!next || dismissed) return null;
  return (
    <div className="update-banner" role="status">
      <span>新版本 <b>{next}</b> 已部署</span>
      <button onClick={() => window.location.reload()}>重新整理</button>
      <button className="ghost" onClick={() => setDismissed(true)}>稍後</button>
    </div>
  );
}
