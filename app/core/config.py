"""Configuración de la aplicación y persistencia de config.json."""
from __future__ import annotations

import json
from pathlib import Path

from .paths import (
    DATA_NAME,
    app_dir,
    bin_dir,
    cache_dir,
    config_file,
    ensure_app_dirs,
    history_file,
    logs_dir,
    resource_path,
)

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


def load_config() -> dict:
    cfg = dict(DEFAULT_CONFIG)
    try:
        with open(config_file(), "r", encoding="utf-8") as fh:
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
        cf = config_file()
        cf.parent.mkdir(parents=True, exist_ok=True)
        with open(cf, "w", encoding="utf-8") as fh:
            json.dump(cfg, fh, indent=2, ensure_ascii=False)
    except OSError:
        pass  # carpeta de solo lectura: no es crítico
