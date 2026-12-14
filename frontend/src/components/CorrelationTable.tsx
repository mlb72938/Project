function corrColor(v: number) {
  // 正相關偏藍、負相關偏橘
  const a = Math.min(Math.abs(v), 1) * 0.75;
  return v >= 0 ? `rgba(59,130,246,${a})` : `rgba(249,115,22,${a})`;
}

/** 商品兩兩之間的週報酬相關係數（比較頁、資產配置頁共用） */
export default function CorrelationTable({ symbols, correlation }: {
  symbols: string[];
  correlation: Record<string, Record<string, number>>;
}) {
  return (
    <div className="table-wrap">
      <table className="corr">
        <thead>
          <tr><th></th>{symbols.map((s) => <th key={s}>{s}</th>)}</tr>
        </thead>
        <tbody>
          {symbols.map((r) => (
            <tr key={r}>
              <th>{r}</th>
              {symbols.map((c) => {
                const v = correlation[r]?.[c];
                // 共同交易日不足時沒有數值，不要顯示成 0（會被看成「完全不相關」）
                return v == null ? <td key={c}>—</td> : <td key={c} style={{ background: corrColor(v) }}>{v.toFixed(2)}</td>;
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
