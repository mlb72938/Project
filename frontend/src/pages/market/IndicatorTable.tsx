import { type MarketIndicator, num, pct, signed, tone } from "../../api";
import Sparkline from "../../components/Sparkline";
import { t } from "../../i18n";

/** 利率的變動是百分點差額，顯示成基點（0.01 個百分點 = 1 bp）；其他是漲跌幅 */
function Change({ value, isRate, className = "" }: { value: number | null; isRate: boolean; className?: string }) {
  if (!isRate || value == null) return <td className={`r ${className} ${tone(value)}`}>{pct(value)}</td>;
  const bp = Math.round(value * 100);
  return <td className={`r ${className} ${bp ? tone(bp) : ""}`}>{signed(bp)} bp</td>;
}

/** compact：總覽用，版面較窄時先收起「今年」、再收起走勢圖（.indicators），不讓欄位被切掉 */
export default function IndicatorTable({ rows, compact = false }: { rows: MarketIndicator[]; compact?: boolean }) {
  const isRate = rows[0]?.category === "rate";
  return (
    <div className={`table-wrap ${compact ? "indicators" : ""}`}>
      <table>
        <thead>
          <tr>
            <th>{t("名稱")}</th><th className="r">{t("最新")}</th><th className="r">{isRate ? t("日變動") : t("日漲跌")}</th>
            <th className="r">{t("1 月")}</th><th className="r c-ytd">{t("今年")}</th><th className="c-spark">{t("30 日走勢")}</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.symbol}>
              <td title={r.symbol}>
                {r.name} {r.data_source === "demo" && <span className="badge">{t("模擬")}</span>}
              </td>
              <td className="r">{num(r.last)}</td>
              <Change value={r.change_1d} isRate={isRate} />
              <Change value={r.change_1m} isRate={isRate} />
              <Change value={r.change_ytd} isRate={isRate} className="c-ytd" />
              <td className="c-spark">{r.spark && <Sparkline data={r.spark} />}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
