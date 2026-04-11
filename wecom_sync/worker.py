from __future__ import annotations

import logging
import threading

from wecom_sync.services import SyncService


class SyncWorker:
    def __init__(self, sync_service: SyncService, interval_seconds: int) -> None:
        self.sync_service = sync_service
        self.interval_seconds = max(5, int(interval_seconds))
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self.logger = logging.getLogger(__name__)

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run_loop, name="wecom-sync-worker", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=5)

    def _run_loop(self) -> None:
        while not self._stop_event.wait(self.interval_seconds):
            try:
                result = self.sync_service.run_cycle()
                self.logger.info("sync cycle completed: %s", result)
            except Exception:  # noqa: BLE001
                self.logger.exception("sync cycle failed")
