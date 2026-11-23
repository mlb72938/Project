#!/usr/bin/env bash
# 取出 Caddy 內建 CA 的根憑證（TLS_MODE=internal 時使用）。
# 把產生的 caddy-root.crt 匯入你電腦的「受信任的根憑證授權單位」，瀏覽器就不會再顯示不安全警告。
set -euo pipefail
cd "$(dirname "$0")/.."
docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt ./caddy-root.crt
echo "已輸出 ./caddy-root.crt"
echo "Windows：按兩下 → 安裝憑證 → 本機電腦 → 放入「受信任的根憑證授權單位」"
echo "macOS：  鑰匙圈存取 → 系統 → 匯入 → 設為「永遠信任」"
