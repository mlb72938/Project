# 由 SITE_ADDRESS（例如 https://192.168.1.10）取出主機名稱，給 Caddyfile 的 default_sni 使用。
# 容器啟動（docker-compose.yml 的 command）與部署後重新載入設定（scripts/deploy.sh）共用，
# 兩者算出的值才會一致：重新載入時若少了 DEFAULT_SNI，用 IP 連線會出現 TLS 錯誤。
h="${SITE_ADDRESS#*://}"
DEFAULT_SNI="${h%%[:/]*}"
export DEFAULT_SNI
