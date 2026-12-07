#!/bin/sh
# 依備份目錄中最新的檔案，寫出 node-exporter textfile 指標（原子寫入）
# 用法：metrics.sh <種類>；環境變數 DURATION 為本次備份秒數（選填）
set -eu
KIND="${1:-daily}"
DIR=/backups
newest="$(find "$DIR" -maxdepth 1 -name "$KIND-*.dump" | sort -r | head -n 1)"
[ -n "$newest" ] || exit 0
count="$(find "$DIR" -maxdepth 1 -name "$KIND-*.dump" | wc -l | tr -d ' ')"
mkdir -p "$DIR/metrics"
chmod 755 "$DIR/metrics"
tmp="$DIR/metrics/.backup_$KIND.prom.tmp"
{
  echo "# HELP finapp_backup_last_success_timestamp_seconds 最新一份成功備份的時間"
  echo "# TYPE finapp_backup_last_success_timestamp_seconds gauge"
  echo "finapp_backup_last_success_timestamp_seconds{kind=\"$KIND\"} $(stat -c %Y "$newest")"
  echo "# HELP finapp_backup_size_bytes 最新一份備份的大小"
  echo "# TYPE finapp_backup_size_bytes gauge"
  echo "finapp_backup_size_bytes{kind=\"$KIND\"} $(wc -c <"$newest" | tr -d ' ')"
  echo "# HELP finapp_backup_files 保留中的備份份數"
  echo "# TYPE finapp_backup_files gauge"
  echo "finapp_backup_files{kind=\"$KIND\"} $count"
  if [ -n "${DURATION:-}" ]; then
    echo "# HELP finapp_backup_duration_seconds 最近一次備份花費的秒數"
    echo "# TYPE finapp_backup_duration_seconds gauge"
    echo "finapp_backup_duration_seconds{kind=\"$KIND\"} $DURATION"
  fi
} >"$tmp"
chmod 644 "$tmp"
mv "$tmp" "$DIR/metrics/backup_$KIND.prom"
