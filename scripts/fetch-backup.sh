#!/usr/bin/env bash
# 從 GitHub 下載加密的資料庫備份並解密到 backups/，之後用 make restore 還原。不會動到資料庫。
# 用法：./scripts/fetch-backup.sh [檔名，預設最新一份；list 只列出檔案]
# 新機器沒有 .backup-github/ 時，以 REPO 指定倉庫網址（用你自己的 GitHub 登入），並輸入加密密碼。
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
CONFIG=.backup-github
WANT="${1:-}"
REPO="${REPO:-$(cat "$CONFIG/repo" 2>/dev/null || true)}"
[ -n "$REPO" ] || { echo "請指定倉庫：make fetch-backup REPO=https://github.com/<帳號>/<倉庫>.git" >&2; exit 1; }

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
if [ "$REPO" = "$(cat "$CONFIG/repo" 2>/dev/null || true)" ] && [ -s "$CONFIG/id_ed25519" ]; then
  export GIT_SSH_COMMAND="ssh -i '$PWD/$CONFIG/id_ed25519' -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes \
    -o UserKnownHostsFile='$PWD/deploy/backup/github_known_hosts'"
fi
git clone -q --depth 1 "$REPO" "$work/repo"
files="$(cd "$work/repo" && find . -maxdepth 1 -name '*.dump.gpg' -printf '%f\n' | sort -r)"
[ -n "$files" ] || { echo "倉庫裡沒有備份" >&2; exit 1; }
if [ "$WANT" = list ]; then
  echo "$files"
  exit 0
fi
name="${WANT:-$(head -n 1 <<<"$files")}"
grep -qxF -- "$name" <<<"$files" || { printf '找不到 %s，現有：\n%s\n' "$name" "$files" >&2; exit 1; }

if [ -s "$CONFIG/passphrase" ]; then
  pass="$(cat "$CONFIG/passphrase")"
else
  IFS= read -r -s -p "加密密碼：" pass; echo
fi
mkdir -p "${BACKUP_DIR:-./backups}"
out="${BACKUP_DIR:-./backups}/github-${name%.gpg}"
export GNUPGHOME="$work/gnupg"
mkdir "$GNUPGHOME"
if ! gpg --batch --quiet --pinentry-mode loopback --passphrase-fd 3 \
  --output "$work/out.dump" --decrypt "$work/repo/$name" 3<<<"$pass"; then
  echo "解密失敗：密碼不正確或檔案損壞" >&2
  exit 1
fi
mv "$work/out.dump" "$out"
echo "已下載並解密：$out"
echo "還原（會覆蓋目前資料）：make restore FILE=$out"
