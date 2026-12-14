#!/usr/bin/env bash
# 部署指定映像版本；冒煙測試失敗時自動回滾到上一個版本。
# 用法：./scripts/deploy.sh <映像標籤，如 sha-abc1234 或 1.2.0> [顯示用版本號]
# 由 CD 的 deploy job 呼叫，也可以手動執行（例如回滾：./scripts/deploy.sh 1.1.0）。
set -euo pipefail
cd "$(dirname "$0")/.."

NEW_TAG="${1:?請指定映像標籤}"
NEW_VERSION="${2:-$NEW_TAG}"
STATE_DIR=".deploy"
mkdir -p "$STATE_DIR"
PREV_TAG="$(cat "$STATE_DIR/current" 2>/dev/null || echo "")"
COMPOSE=(docker compose --profile monitoring)
[ ! -f .backup-github/repo ] || COMPOSE+=(--profile backup-github)  # 設定過 GitHub 備份才啟動

# 同一時間只允許一個部署（CD 與手動部署同時執行會互相覆蓋，回滾也會錯亂）
exec 9>"$STATE_DIR/lock"
if ! flock -n 9; then
  echo "另一個部署正在進行中（$STATE_DIR/lock），請稍後再試" >&2
  exit 1
fi

log() { echo "[$(date '+%F %T')] $*" | tee -a "$STATE_DIR/history.log"; }

# 備份檔交給部署使用者；node-exporter 讀取的指標目錄要先建立（否則 Docker 會以 root 建立）
export BACKUP_UID BACKUP_GID
BACKUP_UID="$(id -u)" BACKUP_GID="$(id -g)"
mkdir -p "${BACKUP_DIR:-./backups}/metrics"

# 部署前先備份：新版本的 migration 改壞資料時可以還原（make restore FILE=...）。
# 資料庫還沒啟動（第一次部署）時略過；備份失敗就不部署。SKIP_BACKUP=1 可略過（緊急時）。
predeploy_backup() {
  if [ "${SKIP_BACKUP:-0}" = 1 ] || [ -z "$("${COMPOSE[@]}" ps --status running -q db 2>/dev/null)" ]; then
    return 0
  fi
  log "部署前備份資料庫"
  "${COMPOSE[@]}" run --rm --no-deps -T backup sh /backup/backup.sh predeploy 5
}

# 換新容器時 Docker 會刪掉舊容器的日誌：先存一份，事後才查得到部署前的錯誤（例如 500 的 traceback）。
# 日誌可能含使用者資料，只有部署者可讀；保留最近 10 份。存檔失敗只記錄警告，不影響部署。
save_logs() {
  local dir="$STATE_DIR/logs" file old
  file="$dir/$(date '+%Y%m%d-%H%M%S')-${1:-unknown}.log.gz"
  if ! (umask 077 && mkdir -p "$dir" \
        && "${COMPOSE[@]}" logs --no-color --timestamps backend crawler frontend caddy 2>/dev/null | gzip >"$file"); then
    log "警告：$1 的容器日誌沒有存檔"
  fi
  find "$dir" -name '*.log.gz' 2>/dev/null | sort -r | tail -n +11 | while read -r old; do rm -f "$old"; done
  return 0
}

# 注意：up 是在 `if up ...` 裡呼叫，bash 在這種情況下會停用 set -e，所以每一步都要明確 return。
# 否則 pull 失敗（例如 GHCR 未登入）時會沿用本機舊映像繼續，並誤報部署成功。
up() {
  TAG="$1" "${COMPOSE[@]}" pull --quiet backend frontend || { log "拉取映像 $1 失敗（GHCR 是否已登入？）"; return 1; }
  # Caddy 映像在本機建置（官方映像加 DuckDNS 模組）；沒有變更時使用快取，幾秒內完成
  "${COMPOSE[@]}" build --quiet caddy || { log "Caddy 映像建置失敗"; return 1; }
  TAG="$1" "${COMPOSE[@]}" up -d --no-build --remove-orphans --wait --wait-timeout 180 || return 1
}

# 監控與入口的設定檔（Prometheus 規則、Alertmanager、Caddyfile）以目錄掛載：git checkout 換了檔案後，
# 沒有被重建的容器也看得到新檔，重新載入即可生效。失敗只記錄警告（服務沿用舊設定，不影響部署）。
reload_configs() {
  curl -fsS -X POST http://127.0.0.1:9090/-/reload >/dev/null 2>&1 \
    || log "警告：Prometheus 設定重新載入失敗"
  curl -fsS -X POST http://127.0.0.1:9093/-/reload >/dev/null 2>&1 \
    || log "警告：Alertmanager 設定重新載入失敗"
  # shellcheck disable=SC2016
  "${COMPOSE[@]}" exec -T caddy sh -c \
    '. /etc/caddy/env.sh && caddy reload --config /etc/caddy/Caddyfile --adapter caddyfile' >/dev/null 2>&1 \
    || log "警告：Caddy 設定重新載入失敗（沿用舊設定）"
  # 確認 Prometheus 載入的告警規則數和 alerts.yml 一致（曾因掛載單一檔案而停在舊版規則 13 天）
  local want got
  want="$(grep -c '^ *- alert:' deploy/prometheus/alerts.yml || true)"
  got="$(curl -fsS http://127.0.0.1:9090/api/v1/rules 2>/dev/null | grep -o '"type":"alerting"' | wc -l || true)"
  if [ "$want" != "$got" ]; then
    log "警告：Prometheus 載入 ${got:-0} 條告警規則，alerts.yml 有 $want 條"
  fi
}

log "部署 $NEW_TAG（版本 $NEW_VERSION），目前版本：${PREV_TAG:-無}"
if ! predeploy_backup; then
  log "失敗：部署前備份沒有成功，未部署 $NEW_TAG（確認資料庫狀態，或以 SKIP_BACKUP=1 略過）"
  exit 1
fi
save_logs "$PREV_TAG"
if up "$NEW_TAG" && ./scripts/smoke.sh; then
  echo "$NEW_TAG" > "$STATE_DIR/current"
  [ -n "$PREV_TAG" ] && [ "$PREV_TAG" != "$NEW_TAG" ] && echo "$PREV_TAG" > "$STATE_DIR/previous"
  log "成功：$NEW_TAG"
  reload_configs
  docker image prune -f >/dev/null
  exit 0
fi

log "失敗：$NEW_TAG 未通過健康檢查或冒煙測試"
docker compose logs --tail=80 backend frontend caddy || true
if [ -n "$PREV_TAG" ]; then
  log "回滾到 $PREV_TAG"
  save_logs "$NEW_TAG"
  if up "$PREV_TAG" && ./scripts/smoke.sh; then
    log "已回滾到 $PREV_TAG"
  else
    log "回滾也失敗，請手動處理"
  fi
fi
exit 1
