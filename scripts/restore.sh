#!/usr/bin/env bash
# 從備份還原資料庫（會覆蓋目前所有資料！）
# 用法：./scripts/restore.sh backups/daily-20261207T000000Z.dump [--yes]
# 步驟：先另外備份目前的資料（prerestore-*）→ 停止 backend 與 crawler → pg_restore --clean
#       → 重新啟動 backend（啟動時自動套用 migration，舊備份會升級到目前的資料表結構）。
set -euo pipefail
cd "$(dirname "$0")/.."

FILE="${1:?請指定備份檔，例如 backups/daily-20261207T000000Z.dump}"
CONFIRM="${2:-}"
BACKUP_DIR="${BACKUP_DIR:-./backups}"
COMPOSE=(docker compose)

[ -f "$FILE" ] || { echo "找不到 $FILE" >&2; exit 1; }
# 備份檔必須在備份目錄中（容器只掛載這個目錄）
real_dir="$(cd "$BACKUP_DIR" && pwd -P)"
real_file="$(cd "$(dirname "$FILE")" && pwd -P)/$(basename "$FILE")"
case "$real_file" in
  "$real_dir"/*) ;;
  *) echo "備份檔需放在 $BACKUP_DIR/ 底下" >&2; exit 1 ;;
esac

if [ "$CONFIRM" != "--yes" ]; then
  echo "即將用 $FILE 覆蓋目前資料庫的所有資料。"
  read -r -p "確定要還原請輸入 restore：" answer
  [ "$answer" = "restore" ] || { echo "已取消"; exit 1; }
fi

export BACKUP_UID="${BACKUP_UID:-$(id -u)}" BACKUP_GID="${BACKUP_GID:-$(id -g)}"
# 沿用目前部署的映像版本（沒有指定 TAG 時 compose 會用 latest，可能換到別的版本）
TAG="${TAG:-$(cat .deploy/current 2>/dev/null || echo latest)}"
export TAG
restart() { "${COMPOSE[@]}" up -d --no-build --no-recreate --wait backend crawler; }
echo "1/4 先備份目前資料（失敗就停止，不會動到資料庫）"
"${COMPOSE[@]}" run --rm --no-deps -T backup sh /backup/backup.sh prerestore 5

echo "2/4 停止 backend 與 crawler"
"${COMPOSE[@]}" stop backend crawler

echo "3/4 還原 $(basename "$FILE")"
# 資料庫名稱用容器內的 PGDATABASE（主機上不一定有 .env 的變數）
# shellcheck disable=SC2016
if ! "${COMPOSE[@]}" run --rm --no-deps -T --entrypoint sh backup -c \
  'pg_restore --clean --if-exists --no-owner --single-transaction --exit-on-error --dbname="$PGDATABASE" "$1"' \
  _ "/backups/${real_file#"$real_dir"/}"; then
  echo "還原失敗（單一交易，資料庫維持原狀），重新啟動服務" >&2
  restart
  exit 1
fi

echo "4/4 重新啟動 backend 與 crawler（自動套用 migration）"
restart
echo "還原完成"
