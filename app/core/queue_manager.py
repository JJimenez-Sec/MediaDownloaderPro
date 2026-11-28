"""Cola de descargas secuencial con hilo de trabajo."""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, replace
from typing import Callable, Optional

from .downloader import (DownloadCancelled, DownloadError, DownloadRequest, Downloader)
from .logger import get_logger

PENDING, RUNNING, DONE, ERROR, CANCELLED = "pending", "running", "done", "error", "cancelled"
FINISHED = (DONE, ERROR, CANCELLED)


@dataclass
class QueueItem:
    id: int
    request: DownloadRequest
    title: str
    status: str = PENDING
    pct: Optional[float] = 0.0
    text: str = ""
    error: str = ""
    filepath: str = ""


class QueueManager:
    """Ejecuta las descargas de una en una. Los callbacks se llaman desde el hilo de trabajo."""

    def __init__(self, on_update: Callable[[QueueItem], None], on_log: Callable[[str], None],
                 on_item_done: Callable[[QueueItem], None], on_idle: Callable[[], None],
                 downloader: Optional[Downloader] = None) -> None:
        self.items: list[QueueItem] = []
        self._on_update, self._on_log = on_update, on_log
        self._on_item_done, self._on_idle = on_item_done, on_idle
        self._dl = downloader or Downloader()
        self._lock = threading.Lock()
        self._worker: Optional[threading.Thread] = None
        self._next_id = 1
        self.current: Optional[QueueItem] = None
        self.batch_done = 0

    # ---- API
    def add(self, request: DownloadRequest, title: str) -> QueueItem:
        with self._lock:
            item = QueueItem(self._next_id, request, title or request.url, text="En espera")
            self._next_id += 1
            self.items.append(item)
            if self._worker is None or not self._worker.is_alive():
                self.batch_done = 0
                self._worker = threading.Thread(target=self._loop, daemon=True)
                self._worker.start()
        self._on_update(replace(item))
        return item

    def pending_count(self) -> int:
        return sum(1 for i in self.items if i.status == PENDING)

    def is_busy(self) -> bool:
        return self.current is not None or self.pending_count() > 0

    def remove(self, item_id: int) -> None:
        """Elimina un elemento; si está en curso, lo cancela."""
        with self._lock:
            item = next((i for i in self.items if i.id == item_id), None)
            if not item:
                return
            if item.status == RUNNING:
                pass
            else:
                self.items.remove(item)
                return
        self._dl.cancel()

    def cancel_current(self) -> None:
        if self.current:
            self._dl.cancel()

    def cancel_all(self) -> None:
        with self._lock:
            for i in self.items:
                if i.status == PENDING:
                    i.status, i.text = CANCELLED, "Cancelado"
        for i in list(self.items):
            self._on_update(replace(i))
        self.cancel_current()

    def clear_finished(self) -> None:
        with self._lock:
            self.items = [i for i in self.items if i.status not in FINISHED]

    def retry(self, item_id: int) -> None:
        with self._lock:
            item = next((i for i in self.items if i.id == item_id), None)
            if not item or item.status not in (ERROR, CANCELLED):
                return
            item.status, item.pct, item.text, item.error = PENDING, 0.0, "En espera", ""
            if self._worker is None or not self._worker.is_alive():
                self.batch_done = 0
                self._worker = threading.Thread(target=self._loop, daemon=True)
                self._worker.start()
        self._on_update(replace(item))

    # ---- hilo de trabajo
    def _next_pending(self) -> Optional[QueueItem]:
        with self._lock:
            item = next((i for i in self.items if i.status == PENDING), None)
            if item:
                item.status, item.pct, item.text = RUNNING, None, "Iniciando…"
                self.current = item
            else:
                self.current = None
                if self._worker is threading.current_thread():
                    self._worker = None     # evita la carrera con add(): el siguiente add crea otro hilo
            return item

    def _loop(self) -> None:
        log = get_logger()
        while True:
            item = self._next_pending()
            if item is None:
                break
            self._on_update(replace(item))
            last_t = [0.0]
            last_indet = [True]

            def progress(pct, text, item=item, last_t=last_t, last_indet=last_indet):
                now = time.monotonic()
                item.pct, item.text = pct, text
                indet = pct is None
                # Emitir inmediatamente al cambiar de modo o al completar, sin perder transiciones a ffmpeg
                force = (indet != last_indet[0]) or (pct is not None and pct >= 100.0)
                if force or (now - last_t[0]) >= 0.10:
                    last_t[0] = now
                    last_indet[0] = indet
                    self._on_update(replace(item))

            def logline(m, item=item):
                log.info("[%s] %s", item.id, m)
                self._on_log(m)

            try:
                item.filepath = self._dl.run(item.request, progress, logline)
                item.status, item.pct, item.text = DONE, 100.0, "Completado"
                self.batch_done += 1
            except DownloadCancelled:
                item.status, item.pct, item.text = CANCELLED, 0.0, "Cancelado"
            except DownloadError as exc:
                item.status, item.pct, item.error, item.text = ERROR, 0.0, str(exc), str(exc)
                log.error("Error en %s: %s", item.request.url, exc)
            except Exception as exc:  # noqa: BLE001
                item.status, item.pct, item.error, item.text = ERROR, 0.0, str(exc), f"Error inesperado: {exc}"
                log.exception("Error inesperado")
            snap = replace(item)
            self._on_update(snap)
            self._on_item_done(snap)
        with self._lock:
            idle = (self._worker is None and self.current is None
                    and not any(i.status == PENDING for i in self.items))
        if idle:
            self._on_idle()
