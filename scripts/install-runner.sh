#!/usr/bin/env bash
# 安裝 GitHub Actions self-hosted runner，讓 CD 能自動部署到這台 VM。
# 用法：./scripts/install-runner.sh <REGISTRATION_TOKEN>
#   token 取得：GitHub repo → Settings → Actions → Runners → New self-hosted runner（Linux x64）
set -euo pipefail

TOKEN="${1:?請提供 runner registration token}"
# 預設安裝最新版：GitHub 會拒絕註冊過舊的 runner（404 "runner version is out of date"）
RUNNER_VERSION="${RUNNER_VERSION:-$(curl -fsSL https://api.github.com/repos/actions/runner/releases/latest \
  | sed -n 's/.*"tag_name": *"v\([^"]*\)".*/\1/p')}"
[ -n "$RUNNER_VERSION" ] || { echo "無法取得 runner 最新版本，請以 RUNNER_VERSION=x.y.z 指定" >&2; exit 1; }
RUNNER_DIR="${RUNNER_DIR:-$HOME/actions-runner}"
REPO_URL="$(git config --get remote.origin.url | sed -e 's#git@github.com:#https://github.com/#' -e 's#\.git$##')"

if ! id -nG "$USER" | grep -qw docker; then
  echo "目前使用者不在 docker 群組，請先執行 setup-vm.sh 並重新登入" >&2
  exit 1
fi

mkdir -p "$RUNNER_DIR" && cd "$RUNNER_DIR"
installed="$(./bin/Runner.Listener --version 2>/dev/null || true)"
if [ "$installed" != "$RUNNER_VERSION" ]; then
  [ -z "$installed" ] || echo "更新 runner：${installed} → ${RUNNER_VERSION}"
  rm -rf ./bin ./externals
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
