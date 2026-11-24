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

# 同一時間只允許一個部署（CD 與手動部署同時執行會互相覆蓋，回滾也會錯亂）
exec 9>"$STATE_DIR/lock"
if ! flock -n 9; then
  echo "另一個部署正在進行中（$STATE_DIR/lock），請稍後再試" >&2
  exit 1
fi

log() { echo "[$(date '+%F %T')] $*" | tee -a "$STATE_DIR/history.log"; }

# 注意：up 是在 `if up ...` 裡呼叫，bash 在這種情況下會停用 set -e，所以每一步都要明確 return。
# 否則 pull 失敗（例如 GHCR 未登入）時會沿用本機舊映像繼續，並誤報部署成功。
up() {
  TAG="$1" "${COMPOSE[@]}" pull --quiet backend frontend || { log "拉取映像 $1 失敗（GHCR 是否已登入？）"; return 1; }
  TAG="$1" "${COMPOSE[@]}" up -d --no-build --remove-orphans --wait --wait-timeout 180 || return 1
}

log "部署 $NEW_TAG（版本 $NEW_VERSION），目前版本：${PREV_TAG:-無}"
if up "$NEW_TAG" && ./scripts/smoke.sh; then
  echo "$NEW_TAG" > "$STATE_DIR/current"
  [ -n "$PREV_TAG" ] && [ "$PREV_TAG" != "$NEW_TAG" ] && echo "$PREV_TAG" > "$STATE_DIR/previous"
  log "成功：$NEW_TAG"
  docker image prune -f >/dev/null
  exit 0
fi

log "失敗：$NEW_TAG 未通過健康檢查或冒煙測試"
docker compose logs --tail=80 backend frontend caddy || true
if [ -n "$PREV_TAG" ]; then
  log "回滾到 $PREV_TAG"
  if up "$PREV_TAG" && ./scripts/smoke.sh; then
    log "已回滾到 $PREV_TAG"
  else
    log "回滾也失敗，請手動處理"
  fi
fi
exit 1
