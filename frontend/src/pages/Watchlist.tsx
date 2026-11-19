import { FormEvent, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, type Asset, num, pct, tone } from "../api";

const TYPES = [
  ["stock", "股票"],
  ["etf", "ETF"],
  ["crypto", "加密貨幣"],
  ["fund", "基金"],
  ["index", "指數"],
] as const;

export default function Watchlist() {
  const [assets, setAssets] = useState<Asset[]>([]);
  const [symbol, setSymbol] = useState("");
  const [type, setType] = useState("stock");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const load = () => api.listAssets().then(setAssets).catch((e) => setError(e.message));
  useEffect(() => {
    load();
  }, []);

  async function run(fn: () => Promise<unknown>) {
    setBusy(true);
    setError("");
    try {
      await fn();
      await load();
      return true;
    } catch (e) {
      setError((e as Error).message);
      return false;
    } finally {
      setBusy(false);
    }
  }

  const onAdd = async (e: FormEvent) => {
    e.preventDefault();
    if (!symbol.trim()) return;
    if (await run(() => api.addAsset(symbol.trim(), type))) setSymbol("");
  };

  return (
    <section>
      <h1>觀察清單</h1>
      <form className="toolbar" onSubmit={onAdd}>
        <input
          placeholder="代號，例如 AAPL、2330.TW、0050.TW、BTC-USD"
          value={symbol}
          onChange={(e) => setSymbol(e.target.value)}
        />
        <select value={type} onChange={(e) => setType(e.target.value)}>
          {TYPES.map(([v, l]) => (
            <option key={v} value={v}>{l}</option>
          ))}
        </select>
        <button disabled={busy}>{busy ? "處理中…" : "加入"}</button>
      </form>
      {error && <p className="error">{error}</p>}
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>代號</th><th>名稱</th><th>類型</th><th className="r">收盤</th>
              <th className="r">漲跌</th><th>資料來源</th><th></th>
            </tr>
          </thead>
          <tbody className="stagger-rows">
            {assets.length === 0 && (
              <tr><td colSpan={7} className="muted">尚無商品，請先加入代號。</td></tr>
            )}
            {assets.map((a) => (
              <tr key={a.id}>
                <td><Link to={`/symbol/${encodeURIComponent(a.symbol)}`}>{a.symbol}</Link></td>
                <td>{a.name}</td>
                <td>{a.asset_type}</td>
                <td className="r">{num(a.last_close)} <small className="muted">{a.currency}</small></td>
                <td className={`r ${tone(a.change_pct)}`}>{pct(a.change_pct)}</td>
                <td>{a.data_source === "demo" ? <span className="badge">模擬</span> : a.data_source}</td>
                <td className="actions">
                  <button className="ghost" disabled={busy} onClick={() => run(() => api.refreshAsset(a.symbol))}>更新</button>
                  <button className="ghost danger" disabled={busy} onClick={() => run(() => api.deleteAsset(a.symbol))}>刪除</button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
