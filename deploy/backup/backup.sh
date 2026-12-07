#!/bin/sh
# 備份資料庫一次（在 backup 容器內執行，連線參數來自 PGHOST / PGUSER / PGPASSWORD / PGDATABASE）
# 用法：backup.sh <種類 daily|predeploy|manual|prerestore> [保留份數，預設 14]
# 產生 /backups/<種類>-<UTC 時間>.dump（pg_dump custom 格式，已壓縮），寫入後用 pg_restore --list 驗證可讀，
# 超過保留份數的舊檔刪除，最後更新給 node-exporter 讀取的指標。
set -eu
KIND="${1:-manual}"
KEEP="${2:-14}"
DIR=/backups
TS="$(date -u +%Y%m%dT%H%M%SZ)"
OUT="$DIR/$KIND-$TS.dump"
TMP="$DIR/.$KIND-$TS.dump.partial"

mkdir -p "$DIR/metrics"
trap 'rm -f "$TMP"' EXIT
umask 077  # 備份含使用者資料與密碼雜湊：只有擁有者可讀

start="$(date +%s)"
pg_dump --format=custom --no-owner --file="$TMP"
pg_restore --list "$TMP" >/dev/null
mv "$TMP" "$OUT"
# 容器以 root 執行（不受備份目錄擁有者影響），檔案交給部署使用者，方便複製到其他機器
chown "${BACKUP_UID:-0}:${BACKUP_GID:-0}" "$OUT" 2>/dev/null || true
echo "[$(date -u '+%F %T')] 備份完成：$OUT（$(wc -c <"$OUT") bytes，$(($(date +%s) - start)) 秒）"

# 只保留最新的 KEEP 份（依檔名排序，檔名含時間）
find "$DIR" -maxdepth 1 -name "$KIND-*.dump" | sort -r | tail -n +"$((KEEP + 1))" | while read -r old; do
  rm -f "$old" && echo "刪除舊備份：$old"
done

DURATION="$(($(date +%s) - start))" sh /backup/metrics.sh "$KIND"
