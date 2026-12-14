#!/bin/sh
# backup-github 服務：把最新的每日備份加密後上傳到私人 GitHub 倉庫，只保留最近幾份。
# 用法：github.sh        每 10 分鐘檢查一次，有新的每日備份就上傳
#       github.sh once   立即處理最新一份，失敗時回傳非 0
# /config 由 scripts/setup-github-backup.sh 產生：
#   repo（倉庫網址）、id_ed25519（只能存取這個倉庫的 deploy key）、passphrase（加密密碼）
set -eu
umask 077
KEEP="${BACKUP_GITHUB_KEEP:-7}"
BRANCH=refs/heads/main
GPG="gpg --batch --quiet --pinentry-mode loopback --passphrase-file /config/passphrase"
export GIT_SSH_COMMAND="ssh -i /config/id_ed25519 -o IdentitiesOnly=yes -o BatchMode=yes \
 -o ConnectTimeout=20 -o StrictHostKeyChecking=yes -o UserKnownHostsFile=/backup/github_known_hosts"
export GIT_AUTHOR_NAME="FinAnalyzer backup" GIT_AUTHOR_EMAIL="backup@localhost"
export GIT_COMMITTER_NAME="$GIT_AUTHOR_NAME" GIT_COMMITTER_EMAIL="$GIT_AUTHOR_EMAIL"

# GitHub 的 SSH 連線偶爾會中斷：隔 10 秒重試，最多 3 次
retry() {
  for i in 1 2 3; do
    if "$@"; then return 0; fi
    [ "$i" = 3 ] || sleep 10
  done
  return 1
}

newest_daily() { find /backups -maxdepth 1 -name 'daily-*.dump' | sort -r | head -n 1; }

# 指標記錄的是「GitHub 上最新一份備份的時間」，不是上傳的時間
write_metrics() {
  tmp=/backups/metrics/.backup_github.prom.tmp
  {
    echo "# HELP finapp_backup_github_last_success_timestamp_seconds GitHub 上最新一份備份的時間"
    echo "# TYPE finapp_backup_github_last_success_timestamp_seconds gauge"
    echo "finapp_backup_github_last_success_timestamp_seconds $(stat -c %Y "$1")"
  } >"$tmp"
  chmod 644 "$tmp"
  mv "$tmp" /backups/metrics/backup_github.prom
}

upload() {
  src="$(newest_daily)"
  [ -n "$src" ] || { echo "還沒有每日備份" >&2; return 1; }
  name="$(basename "$src").gpg"
  work="$(mktemp -d)"
  trap 'rm -rf "$work"' EXIT
  export GNUPGHOME="$work/gnupg"
  mkdir "$GNUPGHOME"
  git init -q -b main "$work/repo"
  cd "$work/repo"
  git remote add origin "$(cat /config/repo)"

  # 以 GitHub 上現有的檔案為準：換了新 VM 時接著放，不會把舊備份洗掉
  # 不接管線：連線失敗時要在這裡停止，不能當成空的倉庫
  old="$(retry git ls-remote origin "$BRANCH")"
  if [ -n "$old" ]; then
    retry git fetch -q --depth 1 origin "$BRANCH"
    old="$(git rev-parse FETCH_HEAD)"
    git reset -q --hard FETCH_HEAD
  fi
  if [ -f "$name" ]; then
    echo "GitHub 上已有 $name"
    write_metrics "$src"
    return 0
  fi

  $GPG --symmetric --cipher-algo AES256 --s2k-digest-algo SHA512 --s2k-count 65011712 \
    --compress-algo none --output "$name" "$src"
  # 上傳前先解開比對，避免傳上去的是解不開的檔案
  $GPG --decrypt "$name" | cmp - "$src"
  cp /backup/github-README.md README.md
  find . -maxdepth 1 -name 'daily-*.dump.gpg' | sort -r | tail -n +"$((KEEP + 1))" | xargs -r rm -f

  # 每次都是沒有歷史的單一 commit，刪掉的舊備份才不會一直留在倉庫裡。
  # force-with-lease：遠端在這段期間被別的機器更新過就放棄，下一輪重來
  git add -A
  commit="$(git commit-tree "$(git write-tree)" -m "$name")"
  retry git push -q --force-with-lease="$BRANCH:$old" origin "$commit:$BRANCH"
  write_metrics "$src"
  echo "[$(date -u '+%F %T')] 已上傳 $name（$(wc -c <"$name") bytes）"
}

if [ "${1:-}" = once ]; then
  upload
  exit 0
fi

echo "GitHub 備份服務啟動：每 10 分鐘檢查一次，保留 $KEEP 份"
done_file=""
while :; do
  newest="$(newest_daily)"
  if [ -n "$newest" ] && [ "$newest" != "$done_file" ]; then
    # 另外執行一個 sh：在 if 裡直接呼叫函式時 set -e 不會生效
    if sh "$0" once; then done_file="$newest"; else echo "上傳失敗，10 分鐘後重試" >&2; fi
  fi
  sleep 600
done
