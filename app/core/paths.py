"""Rutas estándar de la aplicación para datos, binarios, logs y caché."""
from __future__ import annotations

import os
import sys
from pathlib import Path

DATA_NAME = "MediaDownloaderPro"


def app_dir() -> Path:
    """Carpeta de datos del usuario (bin, logs, cache, config, historial).

    - Windows: %LOCALAPPDATA%\\MediaDownloaderPro
    - macOS:   ~/Library/Application Support/MediaDownloaderPro
    - Linux:   ~/.local/share/MediaDownloaderPro
    Nunca escribe archivos junto al ejecutable.
    """
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share"))
    return base / DATA_NAME


def bin_dir() -> Path:
    return app_dir() / "bin"


def logs_dir() -> Path:
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Logs" / DATA_NAME
    return app_dir() / "logs"


def cache_dir() -> Path:
    return app_dir() / "cache"


def config_file() -> Path:
    return app_dir() / "config.json"


def history_file() -> Path:
    return app_dir() / "history.json"


def resource_path(relative: str) -> Path:
    """Ruta a un asset empaquetado (compatible con PyInstaller)."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base / relative


def ensure_app_dirs() -> None:
    """Crea automáticamente los directorios estándar de datos si no existen."""
    for d in (app_dir(), bin_dir(), logs_dir(), cache_dir()):
        try:
            d.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
