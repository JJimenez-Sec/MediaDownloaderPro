"""Registro en archivo (logs/app.log) con rotación."""
from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler

from .config import logs_dir

_logger: logging.Logger | None = None


def get_logger() -> logging.Logger:
    global _logger
    if _logger is not None:
        return _logger
    lg = logging.getLogger("mdp")
    lg.setLevel(logging.INFO)
    try:
        logs_dir().mkdir(parents=True, exist_ok=True)
        h = RotatingFileHandler(logs_dir() / "app.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8")
        h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        lg.addHandler(h)
    except OSError:
        lg.addHandler(logging.NullHandler())
    _logger = lg
    return lg
