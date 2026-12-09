import { t, tk } from "../i18n";
import type { Period } from "../api";

const PERIODS: Period[] = ["3mo", "6mo", "1y", "2y", "5y"];
const LABEL: Record<Period, string> = { "3mo": tk("3月"), "6mo": tk("6月"), "1y": tk("1年"), "2y": tk("2年"), "5y": tk("5年") };

export default function PeriodPicker({ value, onChange }: { value: Period; onChange: (p: Period) => void }) {
  return (
    <div className="segmented">
      {PERIODS.map((p) => (
        <button key={p} className={p === value ? "active" : ""} onClick={() => onChange(p)}>
          {t(LABEL[p])}
        </button>
      ))}
    </div>
  );
}
