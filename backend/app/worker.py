"""爬蟲排程程式：docker compose 的 crawler 服務執行 `python -m app.worker`。"""

import logging
import signal
import threading

from app.config import get_settings
from app.crawler import jobs
from app.database import SessionLocal

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("worker")
stop = threading.Event()


def main() -> None:
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    interval = get_settings().crawl_interval_minutes * 60
    logger.info("爬蟲排程啟動，每 %d 分鐘執行一次", interval // 60)
    while not stop.is_set():
        try:
            with SessionLocal() as db:
                jobs.run_all(db)
        except Exception:
            logger.exception("本輪爬蟲發生未預期錯誤")
        stop.wait(interval)
    logger.info("爬蟲排程結束")


if __name__ == "__main__":
    main()
