import { FormEvent, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api, type Asset, type AssetType, num, pct, SUBTYPE_LABEL, TYPE_LABEL, tone } from "../api";
import { t, tk } from "../i18n";

// 「自動判斷」是預設值：類型由資料來源決定，指定的類型只在判斷不出來時採用
const TYPE_OPTIONS: [AssetType | "auto", string][] = [
  ["auto", tk("自動判斷")],
  ["stock", tk("股票")],
  ["etf", "ETF"],
  ["crypto", tk("加密貨幣")],
  ["fund", tk("基金")],
  ["index", tk("指數")],
  ["fx", tk("匯率")],
  ["futures", tk("期貨")],
];

function typeLabel(a: Asset) {
  const base = TYPE_LABEL[a.asset_type] ?? a.asset_type;
  return a.asset_subtype ? `${base} · ${SUBTYPE_LABEL[a.asset_subtype] ?? a.asset_subtype}` : base;
}

export default function Watchlist() {
  const [assets, setAssets] = useState<Asset[]>([]);
  const [symbol, setSymbol] = useState("");
  const [type, setType] = useState<AssetType | "auto">("auto");
  const [filter, setFilter] = useState<string>("all");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);

  const load = () => api.listAssets().then(setAssets).catch((e) => setError(e.message));
  useEffect(() => {
    load();
  }, []);

  async function run<T>(fn: () => Promise<T>): Promise<T | undefined> {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const out = await fn();
      await load();
      return out;
    } catch (e) {
      setError((e as Error).message);
      return undefined;
    } finally {
      setBusy(false);
    }
  }

  const onAdd = async (e: FormEvent) => {
    e.preventDefault();
    const input = symbol.trim().toUpperCase();
    if (!input) return;
    const added = await run(() => api.addAsset(input, type === "auto" ? undefined : type));
    if (!added) return;
    setSymbol("");
    // 告訴使用者系統做了哪些修正（補上 .TW / .TWO、類型與指定的不同）
    const notes: string[] = [];
    if (added.symbol !== input) notes.push(t("代號已補為 {symbol}", { symbol: added.symbol }));
    if (type !== "auto" && added.asset_type !== type && added.type_source === "auto")
      notes.push(t("依資料來源判定為「{detected}」，而不是「{chosen}」", { detected: typeLabel(added), chosen: TYPE_LABEL[type] }));
    setNotice(notes.length ? t("已加入 {symbol}：{notes}", { symbol: added.symbol, notes: notes.join(t("；")) }) : "");
  };

  // 只顯示清單中實際有的類型
  const counts = useMemo(() => {
    const c: Record<string, number> = {};
    for (const a of assets) c[a.asset_type] = (c[a.asset_type] ?? 0) + 1;
    return c;
  }, [assets]);
  const shown = filter === "all" ? assets : assets.filter((a) => a.asset_type === filter);

  return (
    <section>
      <h1>{t("觀察清單")}</h1>
      <form className="toolbar" onSubmit={onAdd}>
        <input
          placeholder={t("代號，例如 AAPL、2330、0050、00679B、BTC-USD")}
          value={symbol}
          onChange={(e) => setSymbol(e.target.value)}
        />
        <select
          value={type}
          onChange={(e) => setType(e.target.value as AssetType | "auto")}
          title={t("類型會依資料來源自動判斷；只有判斷不出來時才採用這裡的選擇")}
        >
          {TYPE_OPTIONS.map(([v, l]) => (
            <option key={v} value={v}>{t(l)}</option>
          ))}
        </select>
        <button disabled={busy}>{busy ? t("處理中…") : t("加入")}</button>
      </form>
      <p className="muted small">{t("台股可只輸入代號，系統會自動判斷上市（.TW）或上櫃（.TWO）。")}</p>
      {error && <p className="error">{error}</p>}
      {notice && <p className="info">{notice}</p>}

      {Object.keys(counts).length > 1 && (
        <div className="chips">
          <button className={`chip ${filter === "all" ? "active" : ""}`} onClick={() => setFilter("all")}>
            {t("全部 {n}", { n: assets.length })}
          </button>
          {Object.entries(counts).map(([k, n]) => (
            <button key={k} className={`chip ${filter === k ? "active" : ""}`} onClick={() => setFilter(k)}>
              {TYPE_LABEL[k] ?? k} {n}
            </button>
          ))}
        </div>
      )}

      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>{t("代號")}</th><th>{t("名稱")}</th><th>{t("類型")}</th><th className="r">{t("最新收盤")}</th>
              <th className="r">{t("日漲跌")}</th><th>{t("資料來源")}</th><th></th>
            </tr>
          </thead>
          <tbody className="stagger-rows">
            {shown.length === 0 && (
              <tr><td colSpan={7} className="muted">{t("尚無商品，請先加入代號。")}</td></tr>
            )}
            {shown.map((a) => (
              <tr key={a.id}>
                <td><Link to={`/symbol/${encodeURIComponent(a.symbol)}`}>{a.symbol}</Link></td>
                <td>
                  {a.name}
                  {a.exchange && <small className="muted"> · {a.exchange}</small>}
                </td>
                <td title={a.type_source === "auto" ? t("由資料來源自動判斷") : t("尚未由資料來源確認，下次更新時會自動修正")}>
                  {typeLabel(a)}
                  {a.type_source !== "auto" && <small className="muted"> *</small>}
                </td>
                <td className="r">{num(a.last_close)} <small className="muted">{a.currency}</small></td>
                <td className={`r ${tone(a.change_pct)}`}>{pct(a.change_pct)}</td>
                <td>{a.data_source === "demo" ? <span className="badge">{t("模擬")}</span> : a.data_source === "yfinance" ? "Yahoo Finance" : a.data_source}</td>
                <td className="actions">
                  <button className="ghost" disabled={busy} onClick={() => run(() => api.refreshAsset(a.symbol))}>{t("更新")}</button>
                  <button className="ghost danger" disabled={busy} onClick={() => run(() => api.deleteAsset(a.symbol))}>{t("刪除")}</button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {assets.some((a) => a.type_source !== "auto") && (
        <p className="muted small">{t("* 類型尚未由資料來源確認，按「更新」或等待下次自動更新後會修正。")}</p>
      )}
    </section>
  );
}
