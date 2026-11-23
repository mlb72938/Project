#!/usr/bin/env bash
# 部署後冒煙測試：經由 HTTPS（Caddy）檢查首頁、API 健康與版本。
# 用法：./scripts/smoke.sh [BASE_URL，預設讀 .env 的 PUBLIC_URL]
set -euo pipefail
cd "$(dirname "$0")/.."

BASE="${1:-$(grep -E '^PUBLIC_URL=' .env 2>/dev/null | cut -d= -f2- || true)}"
BASE="${BASE:-https://localhost}"
# 在本機以 localhost 連線並指定 Host，避免 VM 無法以自己的公開 IP 連回
HOST="$(echo "$BASE" | sed -E 's#^https?://##; s#/.*$##')"
CURL=(curl -fsS -k --max-time 10 --resolve "${HOST}:443:127.0.0.1")

for i in $(seq 1 20); do
  if "${CURL[@]}" "https://${HOST}/api/health" >/dev/null 2>&1; then break; fi
  [ "$i" = 20 ] && { echo "API 健康檢查逾時" >&2; exit 1; }
  sleep 3
done

"${CURL[@]}" "https://${HOST}/" | grep -q '<div id="root">' || { echo "首頁內容不正確" >&2; exit 1; }
echo "health:  $("${CURL[@]}" "https://${HOST}/api/health")"
echo "version: $("${CURL[@]}" "https://${HOST}/api/version")"
echo "冒煙測試通過"
