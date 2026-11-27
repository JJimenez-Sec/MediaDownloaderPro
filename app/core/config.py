"""Rutas de la aplicación y persistencia de config.json."""
from __future__ import annotations

import json
import sys
from pathlib import Path

APP_NAME = "Media Downloader Pro"
APP_VERSION = "2.1.0"
GITHUB_REPO = "JJimenez-Sec/MediaDownloaderPro"

DEFAULT_CONFIG = {
    "output_dir": str(Path.home() / "Downloads" / "MediaDownloaderPro"),
    "mode": "Video",
    "audio_format": "MP3",
    "cookies_browser": "",
    "rate_limit": "",
    "template": "%(title)s.%(ext)s",
    "subs_mode": "none",          # none | embed | srt
    "sub_langs": "es.*,en.*",
    "embed_thumbnail": True,
    "notify": True,
    "check_updates": True,
}


def app_dir() -> Path:
    """Carpeta de datos: junto al .exe (o raíz del proyecto en desarrollo)."""
    if getattr(sys, "frozen", False):
        if sys.platform == "darwin":
            # dentro del .app no se puede escribir: usar Application Support
            d = Path.home() / "Library" / "Application Support" / "MediaDownloaderPro"
            d.mkdir(parents=True, exist_ok=True)
            return d
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def bin_dir() -> Path:
    return app_dir() / "bin"


def logs_dir() -> Path:
    return app_dir() / "logs"


def resource_path(relative: str) -> Path:
    """Ruta a un asset empaquetado (compatible con PyInstaller)."""
    base = Path(getattr(sys, "_MEIPASS", app_dir()))
    return base / relative


def _config_file() -> Path:
    return app_dir() / "config.json"


def load_config() -> dict:
    cfg = dict(DEFAULT_CONFIG)
    try:
        with open(_config_file(), "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if isinstance(data, dict):
            for k, v in data.items():
                if k in DEFAULT_CONFIG and isinstance(v, type(DEFAULT_CONFIG[k])):
                    cfg[k] = v
    except (OSError, ValueError):
        pass
    return cfg


def save_config(cfg: dict) -> None:
    try:
        with open(_config_file(), "w", encoding="utf-8") as fh:
            json.dump(cfg, fh, indent=2, ensure_ascii=False)
    except OSError:
        pass  # carpeta de solo lectura: no es crítico
