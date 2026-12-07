#!/bin/sh
# backup 服務：每 10 分鐘檢查一次，最新的每日備份超過 BACKUP_INTERVAL_HOURS 小時就備份。
# 以「距離上次備份多久」判斷，而不是固定時刻：容器重啟、VM 關機後都會自動補上。
set -u
INTERVAL="$((${BACKUP_INTERVAL_HOURS:-24} * 3600))"
echo "備份服務啟動：每 ${BACKUP_INTERVAL_HOURS:-24} 小時一次，保留 ${BACKUP_KEEP:-14} 份"
while :; do
  newest="$(find /backups -maxdepth 1 -name "daily-*.dump" | sort -r | head -n 1)"
  age="$INTERVAL"
  [ -n "$newest" ] && age="$(($(date +%s) - $(stat -c %Y "$newest")))"
  if [ "$age" -ge "$INTERVAL" ]; then
    sh /backup/backup.sh daily "${BACKUP_KEEP:-14}" || echo "備份失敗，10 分鐘後重試" >&2
  else
    sh /backup/metrics.sh daily || true  # 指標檔被刪除時補回
  fi
  sleep 600
done
