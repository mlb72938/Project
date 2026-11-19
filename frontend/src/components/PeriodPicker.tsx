import type { Period } from "../api";

const PERIODS: Period[] = ["3mo", "6mo", "1y", "2y", "5y"];
const LABEL: Record<Period, string> = { "3mo": "3月", "6mo": "6月", "1y": "1年", "2y": "2年", "5y": "5年" };

export default function PeriodPicker({ value, onChange }: { value: Period; onChange: (p: Period) => void }) {
  return (
    <div className="segmented">
      {PERIODS.map((p) => (
        <button key={p} className={p === value ? "active" : ""} onClick={() => onChange(p)}>
          {LABEL[p]}
        </button>
      ))}
    </div>
  );
}
