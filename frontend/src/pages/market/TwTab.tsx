import { useEffect, useState } from "react";
import { api, type DividendEvent, type EtfFlowRank, money, pct, signed, tone } from "../../api";
import { Segmented, useTabParam } from "../../components/motion";
import { ChipRanking, DividendTable } from "../../components/TwMarket";
import { t, tk } from "../../i18n";

type View = "flows" | "dividends";
const VIEWS: Array<[View, string]> = [["flows", tk("資金流向")], ["dividends", tk("除權息")]];
const VIEW_KEYS = VIEWS.map(([k]) => k);

/** 台股市場：ETF 申贖與法人買賣超排行、除權息預告 */
export default function TwTab() {
  const [view, setView] = useTabParam(VIEW_KEYS, "flows", "view");
  const [creates, setCreates] = useState<EtfFlowRank[]>([]);
  const [redeems, setRedeems] = useState<EtfFlowRank[]>([]);
  const [dividends, setDividends] = useState<DividendEvent[]>([]);

  useEffect(() => {
    api.etfFlowsTop("create").then(setCreates).catch(() => {});
    api.etfFlowsTop("redeem").then(setRedeems).catch(() => {});
    api.marketDividends(14).then(setDividends).catch(() => {});
  }, []);

  return (
    <>
      <div className="sub-nav-row">
        <Segmented label={tk("台股市場的內容")} options={VIEWS} value={view} onChange={setView} />
      </div>
      {view === "flows" && (
        <>
          {creates.length > 0 || redeems.length > 0 ? (
            <>
              <h2>{t("台股 ETF 申贖排行（{date}）", { date: (creates[0] ?? redeems[0]).date })}</h2>
              <div className="grid2">
                <FlowTable title={t("淨申購")} rows={creates} />
                <FlowTable title={t("淨買回")} rows={redeems} />
              </div>
              <p className="muted small-text">{t("依已發行單位數的當日增減換算（1 張 = 1,000 單位），金額 ≈ 張數 × 淨值。資料來源：證交所 MIS。")}</p>
            </>
          ) : (
            <p className="muted">{t("還沒有 ETF 申贖資料，收盤後爬蟲會抓取。")}</p>
          )}
          <ChipRanking />
        </>
      )}
      {view === "dividends" && (
        <>
          <h2>{t("近兩週除權息")}</h2>
          {dividends.length === 0 ? <p className="muted">{t("近兩週沒有除權息預告。")}</p> : (
            <>
              <DividendTable events={dividends} />
              <p className="muted small-text">{t("來源：證交所、櫃買中心除權息預告表（含 ETF 收益分配）；現金股利公告前顯示「未公告」。持倉的除權息與預估可領金額在「投資組合」。")}</p>
            </>
          )}
        </>
      )}
    </>
  );
}

function FlowTable({ title, rows }: { title: string; rows: EtfFlowRank[] }) {
  return (
    <div className="table-wrap">
      <table className="flow-rank">
        <thead><tr><th>{title}</th><th>{t("名稱")}</th><th className="r">{t("張數")}</th><th className="r">{t("金額")}</th><th className="r">{t("占已發行")}</th></tr></thead>
        <tbody className="stagger-rows">
          {rows.length === 0 && <tr><td colSpan={5} className="muted">{t("無")}</td></tr>}
          {rows.map((r) => (
            <tr key={r.code}>
              <td className="mono">{r.code}</td>
              <td className="ellipsis">{r.name}</td>
              <td className={`r ${tone(r.lots_change)}`}>{signed(r.lots_change)}</td>
              <td className="r">{money(r.amount)}</td>
              <td className="r muted">{pct(r.change_pct, 2)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
