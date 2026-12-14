# Caddy 加上 DuckDNS 的 DNS 驗證模組：VM 在內網（私有 IP），Let's Encrypt 無法從外部連進來做 HTTP 驗證，
# 改用 DNS-01（向 DuckDNS 寫入 TXT 紀錄）取得正式憑證。沒有用到 DuckDNS 時與官方映像相同（TLS_MODE=internal）。
# 兩個 FROM 的 Caddy 版本要相同（CI 會檢查）。版本直接寫在 FROM：Dependabot 看不懂用 ARG 組成的版本。
# Dependabot 不會更新 DUCKDNS_VERSION：升級 Caddy 時要自己確認外掛相容（v0.4.0 在 Caddy 2.10 以後無法編譯）。
FROM caddy:2.11.9-builder-alpine AS build
ARG DUCKDNS_VERSION=v0.5.0
RUN xcaddy build --with github.com/caddy-dns/duckdns@${DUCKDNS_VERSION}

FROM caddy:2.11.9-alpine
COPY --from=build /usr/bin/caddy /usr/bin/caddy
