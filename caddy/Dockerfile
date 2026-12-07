# Caddy 加上 DuckDNS 的 DNS 驗證模組：VM 在內網（私有 IP），Let's Encrypt 無法從外部連進來做 HTTP 驗證，
# 改用 DNS-01（向 DuckDNS 寫入 TXT 紀錄）取得正式憑證。沒有用到 DuckDNS 時與官方映像相同（TLS_MODE=internal）。
ARG CADDY_VERSION=2.8.4
FROM caddy:${CADDY_VERSION}-builder-alpine AS build
ARG DUCKDNS_VERSION=v0.4.0
RUN xcaddy build --with github.com/caddy-dns/duckdns@${DUCKDNS_VERSION}

FROM caddy:${CADDY_VERSION}-alpine
COPY --from=build /usr/bin/caddy /usr/bin/caddy
