#!/usr/bin/env bash
# 安裝 GitHub Actions self-hosted runner，讓 CD 能自動部署到這台 VM。
# 用法：./scripts/install-runner.sh <REGISTRATION_TOKEN>
#   token 取得：GitHub repo → Settings → Actions → Runners → New self-hosted runner（Linux x64）
set -euo pipefail

TOKEN="${1:?請提供 runner registration token}"
RUNNER_VERSION="2.321.0"
RUNNER_DIR="${RUNNER_DIR:-$HOME/actions-runner}"
REPO_URL="$(git config --get remote.origin.url | sed -e 's#git@github.com:#https://github.com/#' -e 's#\.git$##')"

if ! id -nG "$USER" | grep -qw docker; then
  echo "目前使用者不在 docker 群組，請先執行 setup-vm.sh 並重新登入" >&2
  exit 1
fi

mkdir -p "$RUNNER_DIR" && cd "$RUNNER_DIR"
if [ ! -f ./config.sh ]; then
  curl -fsSL -o runner.tgz \
    "https://github.com/actions/runner/releases/download/v${RUNNER_VERSION}/actions-runner-linux-x64-${RUNNER_VERSION}.tar.gz"
  tar xzf runner.tgz && rm runner.tgz
fi

./config.sh --unattended --replace \
  --url "$REPO_URL" --token "$TOKEN" \
  --name "$(hostname)-finanalyzer" --labels finanalyzer --work _work

sudo ./svc.sh install "$USER"
sudo ./svc.sh start
echo
echo "Runner 已安裝為系統服務。到 GitHub repo → Settings → Secrets and variables → Actions → Variables 新增："
echo "  ENABLE_VM_DEPLOY = true"
echo "  DEPLOY_DIR       = /opt/finanalyzer   （若不是預設路徑）"
echo "  PUBLIC_URL       = $(grep ^PUBLIC_URL /opt/finanalyzer/.env 2>/dev/null | cut -d= -f2 || echo https://你的VM)"
