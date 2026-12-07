# Caddy 啟動（docker-compose.yml 的 command）與部署後重新載入設定（scripts/deploy.sh）共用的環境變數。
# 兩者算出的值要一致：例如重新載入時少了 DEFAULT_SNI，用 IP 連線會出現 TLS 錯誤。
#
# DEFAULT_SNI：由 SITE_ADDRESS（例如 https://192.168.1.10）取出主機名稱，給 Caddyfile 的 default_sni。
# TLS_SNIPPET：依 TLS_MODE 選擇 Caddyfile 中的憑證設定（tls_internal / tls_acme / tls_duckdns）。
#   internal         Caddy 自建 CA（內網 IP 或 localhost；瀏覽器需信任根憑證，見 make trust-ca）
#   acme             Let's Encrypt HTTP 驗證（網域可從網際網路連到這台機器的 80 埠）
#   duckdns          Let's Encrypt DNS 驗證（DuckDNS 子網域；機器在內網也可以，需要 DUCKDNS_TOKEN）
#   你的 Email       舊版寫法，等同 acme 並以此為 ACME_EMAIL
# 設定不完整時直接結束（容器不會用錯誤的設定啟動，重新載入則沿用舊設定）。
h="${SITE_ADDRESS#*://}"
DEFAULT_SNI="${h%%[:/]*}"
export DEFAULT_SNI

case "${TLS_MODE:-internal}" in
  internal) TLS_SNIPPET=internal ;;
  acme) TLS_SNIPPET=acme ;;
  duckdns) TLS_SNIPPET=duckdns ;;
  *@*) TLS_SNIPPET=acme; ACME_EMAIL="$TLS_MODE" ;;
  *)
    echo "TLS_MODE=${TLS_MODE} 無法辨識（可用 internal、acme、duckdns）" >&2
    exit 1
    ;;
esac
export TLS_SNIPPET ACME_EMAIL

if [ "$TLS_SNIPPET" != internal ]; then
  case "${ACME_EMAIL:-}" in
    "" | *@localhost)
      echo "TLS_MODE=${TLS_MODE} 需要在 .env 設定真實的 ACME_EMAIL（Let's Encrypt 不接受 ${ACME_EMAIL:-空白}）" >&2
      exit 1
      ;;
  esac
fi
if [ "$TLS_SNIPPET" = duckdns ] && [ -z "${DUCKDNS_TOKEN:-}" ]; then
  echo "TLS_MODE=duckdns 需要在 .env 設定 DUCKDNS_TOKEN（DuckDNS 網站上的 token）" >&2
  exit 1
fi
