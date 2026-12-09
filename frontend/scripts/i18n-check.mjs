// 介面翻譯檢查（npm run build / lint 時執行）：
// 1. 程式中的中文文字都要經過 t() / tn() / tk()；確定不用翻譯的行加註解 i18n-ignore
// 2. 每個翻譯鍵在 en.json、ja.json 都要有翻譯，且 {變數} 要一致
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";

const ROOT = new URL("../src/", import.meta.url).pathname;
// 尚未改成多語的檔案（逐步移除）
const PENDING = new Set([]);

const CJK = /[\u3400-\u9fff\u3040-\u30ff\uff01-\uff60]/;
const CALL = /\b(?:t|tn|tk)\(\s*(["'])((?:\\.|(?!\1).)*)\1/g;
const VARS = (s) => [...s.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort().join(",");

function walk(dir) {
  return readdirSync(dir).flatMap((name) => {
    const p = join(dir, name);
    if (statSync(p).isDirectory()) return name === "locales" ? [] : walk(p);
    return /\.(ts|tsx)$/.test(name) ? [p] : [];
  });
}

const dicts = Object.fromEntries(
  ["en", "ja"].map((l) => [l, JSON.parse(readFileSync(join(ROOT, "locales", `${l}.json`), "utf8"))]),
);

const keys = new Map(); // key -> 第一次出現的位置
const errors = [];

for (const file of walk(ROOT)) {
  const rel = relative(ROOT, file);
  const src = readFileSync(file, "utf8").replace(/\/\*[\s\S]*?\*\//g, (m) => m.replace(/[^\n]/g, " "));
  src.split("\n").forEach((raw, i) => {
    const line = raw.replace(/(^|\s)\/\/.*$/, "");
    for (const m of line.matchAll(CALL)) {
      const key = m[2].replace(/\\(["'\\])/g, "$1");
      if (!keys.has(key)) keys.set(key, `${rel}:${i + 1}`);
    }
    if (raw.includes("i18n-ignore")) return; // 例如資料來源的中文值、語言本身的名稱
    if (!PENDING.has(rel) && CJK.test(line.replace(CALL, "")))
      errors.push(`${rel}:${i + 1} 中文文字沒有經過 t()：${raw.trim().slice(0, 100)}`);
  });
}

for (const [key, where] of keys) {
  for (const [lang, dict] of Object.entries(dicts)) {
    if (!(key in dict)) errors.push(`${where} ${lang}.json 缺少翻譯：${key}`);
    else if (VARS(dict[key]) !== VARS(key)) errors.push(`${where} ${lang}.json 的變數與原文不同：${key}`);
  }
}

const unused = Object.keys(dicts.en).filter((k) => !keys.has(k));
if (unused.length) console.warn(`i18n：${unused.length} 個翻譯沒有用到（可刪除）：${unused.slice(0, 5).join("、")}…`);

if (errors.length) {
  console.error(errors.join("\n"));
  console.error(`\ni18n 檢查失敗：${errors.length} 個問題`);
  process.exit(1);
}
console.log(`i18n 檢查通過：${keys.size} 個翻譯鍵（en、ja）`);
