# FinAnalyzer 資料庫備份

由 FinAnalyzer 的 `backup-github` 服務自動上傳，只保留最近 7 份。檔名中的時間是 UTC。

檔案以 GPG（AES-256）加密，需要設定時輸入的加密密碼才能解開。**密碼遺失就無法還原。**

## 還原

在 FinAnalyzer 的部署目錄執行：

```bash
make fetch-backup                       # 下載並解密最新一份，放到 backups/
make restore FILE=backups/github-….dump # 用上一步顯示的檔名還原
```

在新的機器上，先依 FinAnalyzer 的 README 完成安裝並啟動，再執行：

```bash
gh auth login && gh auth setup-git
make fetch-backup REPO=https://github.com/<帳號>/<這個倉庫>.git
```

## 手動解密

```bash
gpg --output backup.dump --decrypt daily-….dump.gpg
```

解開後是 PostgreSQL 16 的 `pg_dump` custom 格式，可用 `pg_restore` 還原。
