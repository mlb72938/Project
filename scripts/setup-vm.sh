#!/usr/bin/env bash
# 在 Ubuntu 24.04 VM 上一次完成：安裝 Docker、防火牆、建立正式部署目錄與 .env（含隨機密碼）。
# 用法：./scripts/setup-vm.sh [部署目錄，預設 /opt/finanalyzer]
# 可重複執行：已存在的 .env 不會被覆寫。
set -euo pipefail

DEPLOY_DIR="${1:-/opt/finanalyzer}"
REPO_URL="$(git config --get remote.origin.url 2>/dev/null || echo https://github.com/mlb72938/Project.git)"
REPO_URL="${REPO_URL/git@github.com:/https://github.com/}"

echo "==> 1/5 安裝 Docker 與工具"
sudo apt-get update -qq
sudo apt-get install -y -qq docker.io docker-compose-v2 make git curl jq openssl ufw >/dev/null
sudo systemctl enable --now docker
if ! id -nG "$USER" | grep -qw docker; then
  sudo usermod -aG docker "$USER"
  echo "    已將 $USER 加入 docker 群組（重新登入後生效）"
fi

echo "==> 2/5 防火牆：只開 SSH、HTTP、HTTPS"
sudo ufw allow OpenSSH >/dev/null
sudo ufw allow 80/tcp >/dev/null
sudo ufw allow 443/tcp >/dev/null
sudo ufw allow 443/udp >/dev/null
sudo ufw --force enable >/dev/null

echo "==> 3/5 建立部署目錄 $DEPLOY_DIR"
if [ ! -d "$DEPLOY_DIR/.git" ]; then
  sudo mkdir -p "$DEPLOY_DIR"
  sudo chown "$USER:$USER" "$DEPLOY_DIR"
  git clone "$REPO_URL" "$DEPLOY_DIR"
fi

echo "==> 4/5 產生 .env"
ENV_FILE="$DEPLOY_DIR/.env"
if [ -f "$ENV_FILE" ]; then
  echo "    $ENV_FILE 已存在，保留不動"
else
  IP="$(hostname -I | awk '{print $1}')"
  rand() { openssl rand -hex "$1"; }
  sed \
    -e "s#^POSTGRES_PASSWORD=.*#POSTGRES_PASSWORD=$(rand 16)#" \
    -e "s#^SECRET_KEY=.*#SECRET_KEY=$(rand 32)#" \
    -e "s#^ALERT_WEBHOOK_TOKEN=.*#ALERT_WEBHOOK_TOKEN=$(rand 24)#" \
    -e "s#^GRAFANA_ADMIN_PASSWORD=.*#GRAFANA_ADMIN_PASSWORD=$(rand 8)#" \
    -e "s#^PUBLIC_URL=.*#PUBLIC_URL=https://${IP}#" \
    "$DEPLOY_DIR/.env.example" > "$ENV_FILE"
  chmod 600 "$ENV_FILE"
  echo "    已建立 $ENV_FILE（PUBLIC_URL=https://${IP}）"
  echo "    Grafana 管理員密碼：$(grep ^GRAFANA_ADMIN_PASSWORD "$ENV_FILE" | cut -d= -f2)"
fi

echo "==> 5/5 完成"
cat <<MSG

下一步：
  1. 重新登入（讓 docker 群組生效），然後：
       cd $DEPLOY_DIR && make up
  2. 瀏覽 \$(grep ^PUBLIC_URL $ENV_FILE | cut -d= -f2)
     內建 CA 憑證：執行 make trust-ca 取得 caddy-root.crt，匯入電腦的「受信任的根憑證」
  3. 啟用自動部署：./scripts/install-runner.sh <GitHub 產生的 runner token>
MSG
