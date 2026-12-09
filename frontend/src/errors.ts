// 錯誤訊息：狀態碼一律附上中文說明，不單獨顯示編號

const STATUS_TEXT: Record<number, string> = {
  400: "請求內容有誤",
  401: "登入已過期，請重新登入",
  403: "沒有權限執行這個操作",
  404: "找不到資料",
  405: "不支援這個操作",
  408: "請求逾時，請再試一次",
  409: "資料衝突，請重新整理後再試",
  413: "資料太大",
  422: "輸入的資料格式不正確",
  429: "請求太頻繁，請稍後再試",
  500: "伺服器發生錯誤，請稍後再試",
  502: "伺服器暫時無法回應（可能正在更新），請稍後再試",
  503: "服務暫時無法使用，請稍後再試",
  504: "伺服器回應逾時，請稍後再試",
};

// 活動紀錄等空間有限的地方使用的短說明
const STATUS_SHORT: Record<number, string> = {
  400: "請求有誤",
  401: "未登入",
  403: "無權限",
  404: "找不到",
  405: "不支援",
  408: "逾時",
  409: "資料衝突",
  413: "資料太大",
  422: "格式錯誤",
  429: "太頻繁",
  500: "伺服器錯誤",
  502: "閘道錯誤",
  503: "暫停服務",
  504: "逾時",
};

/** 502 → 「伺服器暫時無法回應（可能正在更新），請稍後再試（HTTP 502）」 */
export function statusMessage(code: number): string {
  const text = STATUS_TEXT[code] ?? (code >= 500 ? "伺服器發生錯誤，請稍後再試" : "請求失敗");
  return `${text}（HTTP ${code}）`;
}

export function statusShort(code: number): string {
  if (code < 400) return "成功";
  return STATUS_SHORT[code] ?? (code >= 500 ? "伺服器錯誤" : "失敗");
}

export const NETWORK_ERROR = "無法連線到伺服器，請確認網路連線後再試";

const CJK = /[㐀-鿿]/;
// 只有狀態碼或標準英文片語（例如 "Bad Gateway"）的 detail 沒有額外資訊
const BARE =
  /^(\d{3})?\s*(Bad Request|Unauthorized|Forbidden|Not Found|Method Not Allowed|Request Timeout|Conflict|Unprocessable (Entity|Content)|Too Many Requests|Internal Server Error|Bad Gateway|Service Unavailable|Gateway Timeout)?$/i;

/** 從錯誤回應的 body 取出說明；沒有中文說明時，以狀態碼的中文說明為主 */
export function errorMessage(code: number, body: unknown): string {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string") {
    const d = detail.trim();
    if (CJK.test(d)) return d;
    if (!BARE.test(d)) return `${statusMessage(code)}：${d}`;
  }
  if (Array.isArray(detail)) {
    const msgs = detail.map((d: { msg?: string }) => d?.msg).filter((m): m is string => !!m && CJK.test(m));
    if (msgs.length) return msgs.join("；");
  }
  return statusMessage(code);
}
