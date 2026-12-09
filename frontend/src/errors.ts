// 錯誤訊息：狀態碼一律附上說明，不單獨顯示編號
import { getLang, t, tk, translated } from "./i18n";

const STATUS_TEXT: Record<number, string> = translated({
  400: tk("請求內容有誤"),
  401: tk("登入已過期，請重新登入"),
  403: tk("沒有權限執行這個操作"),
  404: tk("找不到資料"),
  405: tk("不支援這個操作"),
  408: tk("請求逾時，請再試一次"),
  409: tk("資料衝突，請重新整理後再試"),
  413: tk("資料太大"),
  422: tk("輸入的資料格式不正確"),
  429: tk("請求太頻繁，請稍後再試"),
  500: tk("伺服器發生錯誤，請稍後再試"),
  502: tk("伺服器暫時無法回應（可能正在更新），請稍後再試"),
  503: tk("服務暫時無法使用，請稍後再試"),
  504: tk("伺服器回應逾時，請稍後再試"),
});

// 活動紀錄等空間有限的地方使用的短說明
const STATUS_SHORT: Record<number, string> = translated({
  400: tk("請求有誤"),
  401: tk("未登入"),
  403: tk("無權限"),
  404: tk("找不到"),
  405: tk("不支援"),
  408: tk("逾時"),
  409: tk("資料衝突"),
  413: tk("資料太大"),
  422: tk("格式錯誤"),
  429: tk("太頻繁"),
  500: tk("伺服器錯誤"),
  502: tk("閘道錯誤"),
  503: tk("暫停服務"),
  504: tk("逾時"),
});

/** 502 → 「伺服器暫時無法回應（可能正在更新），請稍後再試（HTTP 502）」 */
export function statusMessage(code: number): string {
  const text = STATUS_TEXT[code] ?? (code >= 500 ? t("伺服器發生錯誤，請稍後再試") : t("請求失敗"));
  return t("{text}（HTTP {code}）", { text, code });
}

export function statusShort(code: number): string {
  if (code < 400) return t("成功");
  return STATUS_SHORT[code] ?? (code >= 500 ? t("伺服器錯誤") : t("失敗"));
}

export const networkError = () => t("無法連線到伺服器，請確認網路連線後再試");

// 中文或日文：後端依 Accept-Language 回傳的說明
const LOCAL_TEXT = /[぀-ヿ㐀-鿿]/; // i18n-ignore
// 只有狀態碼或標準英文片語（例如 "Bad Gateway"）的 detail 沒有額外資訊
const BARE =
  /^(\d{3})?\s*(Bad Request|Unauthorized|Forbidden|Not Found|Method Not Allowed|Request Timeout|Conflict|Unprocessable (Entity|Content)|Too Many Requests|Internal Server Error|Bad Gateway|Service Unavailable|Gateway Timeout)?$/i;

/** 從錯誤回應的 body 取出說明；沒有說明或只有英文片語時，以狀態碼的說明為主 */
export function errorMessage(code: number, body: unknown): string {
  const detail = (body as { detail?: unknown } | null)?.detail;
  const withStatus = (d: string) => t("{status}：{detail}", { status: statusMessage(code), detail: d });
  if (typeof detail === "string") {
    const d = detail.trim();
    if (d && !BARE.test(d)) return getLang() === "en" || LOCAL_TEXT.test(d) ? d : withStatus(d);
  }
  if (Array.isArray(detail)) {
    const msgs = detail.map((d: { msg?: string }) => d?.msg).filter((m): m is string => !!m);
    if (msgs.length) return withStatus(msgs.join("; "));
  }
  return statusMessage(code);
}
