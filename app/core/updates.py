"""Comprobación de versiones: yt-dlp y la propia aplicación (GitHub Releases)."""
from __future__ import annotations

import json
import re
import subprocess
import urllib.request
from typing import Optional

from .config import APP_VERSION, GITHUB_REPO
from .dependencies import UA, env_with_bin, find_tool

CREATE_NO_WINDOW = 0x08000000


def _get_json(url: str) -> dict:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.load(resp)


def ytdlp_local_version() -> Optional[str]:
    exe = find_tool("yt-dlp")
    if not exe:
        return None
    try:
        out = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=30,
                             env=env_with_bin(), creationflags=CREATE_NO_WINDOW if _is_win() else 0)
        return out.stdout.strip() or None
    except (OSError, subprocess.TimeoutExpired):
        return None


def _is_win() -> bool:
    import sys
    return sys.platform == "win32"


def ytdlp_latest_version() -> Optional[str]:
    try:
        return _get_json("https://api.github.com/repos/yt-dlp/yt-dlp/releases/latest").get("tag_name")
    except Exception:  # noqa: BLE001
        return None


def ytdlp_update_available() -> Optional[tuple[str, str]]:
    """(local, latest) si hay una versión más nueva; None en caso contrario o sin conexión."""
    local, latest = ytdlp_local_version(), ytdlp_latest_version()
    if local and latest and latest != local and latest > local:   # formato AAAA.MM.DD
        return local, latest
    return None


def _ver_tuple(v: str) -> tuple[int, ...]:
    return tuple(int(x) for x in re.findall(r"\d+", v))


def app_update_available() -> Optional[tuple[str, str]]:
    """(tag, url) de una release más nueva de la app, o None."""
    try:
        data = _get_json(f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest")
        tag = data.get("tag_name", "")
        if tag and _ver_tuple(tag) > _ver_tuple(APP_VERSION):
            return tag, data.get("html_url", f"https://github.com/{GITHUB_REPO}/releases")
    except Exception:  # noqa: BLE001
        pass
    return None
