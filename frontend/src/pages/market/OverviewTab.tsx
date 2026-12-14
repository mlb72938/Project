import { type MarketIndicator, type MarketOverview } from "../../api";
import { t, tk } from "../../i18n";
import IndicatorTable from "./IndicatorTable";

/** 總覽的分組：標題與包含的類別 */
const GROUPS: Array<[string, string[]]> = [
  [tk("股市與波動率"), ["index", "volatility"]],
  [tk("利率（殖利率 %）"), ["rate"]],
  [tk("原物料與加密貨幣"), ["commodity", "crypto"]],
  [tk("匯率"), ["fx"]],
];
/** 總覽只列主要天期，全部天期在「美國市場」（總覽放 14 列在手機上會過長） */
const KEY_RATES = ["UST3M", "UST2Y", "UST5Y", "UST10Y", "UST30Y"];

export default function OverviewTab({ ov, onAllRates }: { ov: MarketOverview; onAllRates: () => void }) {
  const rowsOf = (cats: string[]): MarketIndicator[] => cats.flatMap((c) => ov.indicators.filter((r) => r.category === c));
  return (
    <>
      {ov.highlights.length > 0 && (
        <ul className="signals stagger">{ov.highlights.map((h) => <li key={h}>{h}</li>)}</ul>
      )}
      {ov.indicators.length === 0 && (
        <p className="muted">{t("還沒有市場資料。按「立即更新」，或等待系統每 30 分鐘自動更新。")}</p>
      )}
      <div className="grid2 half stagger">
        {GROUPS.map(([title, cats]) => {
          const all = rowsOf(cats);
          const key = cats[0] === "rate" ? all.filter((r) => KEY_RATES.includes(r.symbol)) : all;
          const rows = key.length ? key : all;
          if (rows.length === 0) return null;
          return (
            <div key={title}>
              <h2>{t(title)}</h2>
              <IndicatorTable rows={rows} compact />
              {rows.length < all.length && (
                <button className="ghost" onClick={onAllRates}>{t("查看全部 {n} 個天期", { n: all.length })}</button>
              )}
            </div>
          );
        })}
      </div>
    </>
  );
}
