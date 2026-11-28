"""Historial de descargas (history.json)."""
from __future__ import annotations

import json
import threading
from datetime import datetime

from .paths import history_file

MAX_ENTRIES = 300


class History:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.entries: list[dict] = self._load()

    @staticmethod
    def _file():
        return history_file()

    def _load(self) -> list[dict]:
        try:
            with open(self._file(), "r", encoding="utf-8") as fh:
                data = json.load(fh)
            return [e for e in data if isinstance(e, dict)] if isinstance(data, list) else []
        except (OSError, ValueError):
            return []

    def _save(self) -> None:
        try:
            hf = self._file()
            hf.parent.mkdir(parents=True, exist_ok=True)
            with open(hf, "w", encoding="utf-8") as fh:
                json.dump(self.entries, fh, indent=1, ensure_ascii=False)
        except OSError:
            pass

    def add(self, *, title: str, url: str, mode: str, status: str, out_dir: str,
            filepath: str, request: dict) -> None:
        with self._lock:
            self.entries.insert(0, {
                "title": title, "url": url, "mode": mode, "status": status,
                "out_dir": out_dir, "filepath": filepath, "request": request,
                "date": datetime.now().strftime("%Y-%m-%d %H:%M"),
            })
            del self.entries[MAX_ENTRIES:]
            self._save()

    def clear(self) -> None:
        with self._lock:
            self.entries = []
            self._save()
