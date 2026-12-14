#!/usr/bin/env bash
# 設定「每日備份加密後上傳到私人 GitHub 倉庫」，並立即上傳一份。在部署目錄執行一次即可。
# 用法：./scripts/setup-github-backup.sh [帳號/倉庫，預設 <登入的帳號>/finanalyzer-backup]
# 需要：gh 已登入。可重複執行：已有的金鑰與密碼會保留。
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
CONFIG=.backup-github

REPO="${1:-$(gh api user --jq .login)/finanalyzer-backup}"
if ! private="$(gh repo view "$REPO" --json isPrivate --jq .isPrivate 2>/dev/null)"; then
  echo "找不到倉庫 $REPO，請先建立：gh repo create $REPO --private" >&2
  exit 1
fi
[ "$private" = true ] || { echo "$REPO 是公開倉庫，不能存放備份" >&2; exit 1; }

mkdir -p "$CONFIG" "${BACKUP_DIR:-./backups}/metrics"
if [ -s "$CONFIG/passphrase" ]; then
  echo "1/3 沿用現有的加密密碼"
else
  [ -t 0 ] || { echo "請在終端機執行，才能輸入密碼" >&2; exit 1; }
  echo "1/3 設定加密密碼（至少 16 個字元，輸入時不會顯示）"
  echo "    請同時存一份在 VM 以外的地方，例如密碼管理器。遺失後備份就無法解開。"
  IFS= read -r -s -p "    加密密碼：" first; echo
  IFS= read -r -s -p "    再輸入一次：" second; echo
  [ "$first" = "$second" ] || { echo "兩次輸入不同，請重新執行" >&2; exit 1; }
  [ "${#first}" -ge 16 ] || { echo "密碼太短，至少要 16 個字元" >&2; exit 1; }
  printf '%s\n' "$first" >"$CONFIG/passphrase"
fi

echo "2/3 上傳金鑰（只能存取 $REPO）"
if [ ! -f "$CONFIG/id_ed25519" ]; then
  ssh-keygen -q -t ed25519 -N '' -C finanalyzer-backup -f "$CONFIG/id_ed25519"
fi
public="$(cut -d' ' -f1,2 "$CONFIG/id_ed25519.pub")"
registered="$(gh api --paginate "repos/$REPO/keys" --jq '.[].key')"
if ! grep -qxF -- "$public" <<<"$registered"; then
  gh repo deploy-key add "$CONFIG/id_ed25519.pub" --repo "$REPO" --allow-write --title "FinAnalyzer VM"
fi

echo "3/3 上傳最新的每日備份"
# repo 檔存在就代表已啟用（deploy.sh 與 Makefile 依此決定要不要啟動服務）：
# 上傳失敗時恢復原本的內容，第一次設定就維持未啟用
previous="$(cat "$CONFIG/repo" 2>/dev/null || true)"
echo "git@github.com:$REPO.git" >"$CONFIG/repo"
if ! docker compose run --rm --no-deps -T backup-github once; then
  if [ -n "$previous" ]; then echo "$previous" >"$CONFIG/repo"; else rm -f "$CONFIG/repo"; fi
  echo "上傳失敗，設定沒有變更。稍後重新執行即可" >&2
  exit 1
fi
docker compose up -d --no-deps backup-github
echo "完成：之後每天自動上傳。下載還原用 make fetch-backup"
