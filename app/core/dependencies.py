"""Detección e instalación automática de yt-dlp, ffmpeg y spotdl (Windows y macOS arm64)."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Callable, Optional

from .config import bin_dir

TOOLS = ("yt-dlp", "ffmpeg", "spotdl")

IS_WIN = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"
EXE = ".exe" if IS_WIN else ""
# Las apps GUI de macOS no heredan el PATH de la terminal (Homebrew)
EXTRA_PATH = "" if IS_WIN else os.pathsep.join(["/opt/homebrew/bin", "/usr/local/bin"])

YTDLP_ASSET = "yt-dlp.exe" if IS_WIN else "yt-dlp_macos"
YTDLP_URL = f"https://github.com/yt-dlp/yt-dlp/releases/latest/download/{YTDLP_ASSET}"
YTDLP_SUMS_URL = "https://github.com/yt-dlp/yt-dlp/releases/latest/download/SHA2-256SUMS"
FFMPEG_URL = ("https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/"
              "ffmpeg-master-latest-win64-gpl.zip")
# macOS Apple Silicon: builds estáticos arm64
FFMPEG_MAC_URLS = {
    "ffmpeg": "https://ffmpeg.martin-riedl.de/redirect/latest/macos/arm64/release/ffmpeg.zip",
    "ffprobe": "https://ffmpeg.martin-riedl.de/redirect/latest/macos/arm64/release/ffprobe.zip",
}
SPOTDL_API = "https://api.github.com/repos/spotDL/spotify-downloader/releases/latest"

UA = {"User-Agent": "MediaDownloaderPro/2.1"}

ProgressCb = Callable[[float, str], None]   # fracción 0..1, texto
LogCb = Callable[[str], None]


class InstallError(Exception):
    pass


class InstallCancelled(Exception):
    pass


def find_tool(name: str) -> Optional[str]:
    """Busca primero en ./bin y después en el PATH del sistema."""
    local = bin_dir() / f"{name}{EXE}"
    if local.is_file():
        return str(local)
    path = os.environ.get("PATH", "")
    if EXTRA_PATH:
        path += os.pathsep + EXTRA_PATH
    return shutil.which(name, path=path)


def check_all() -> dict[str, Optional[str]]:
    return {t: find_tool(t) for t in TOOLS}


def env_with_bin() -> dict:
    """Entorno para subprocesos con ./bin al principio del PATH."""
    env = os.environ.copy()
    env["PATH"] = str(bin_dir()) + os.pathsep + env.get("PATH", "")
    if EXTRA_PATH:
        env["PATH"] += os.pathsep + EXTRA_PATH
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def _download(url: str, dest: Path, label: str, progress: ProgressCb,
              cancel: Callable[[], bool], attempts: int = 3) -> None:
    """Descarga con reintentos (backoff) ante fallos de red."""
    last: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=30) as resp, open(dest, "wb") as out:
                total = int(resp.headers.get("Content-Length") or 0)
                done = 0
                while True:
                    if cancel():
                        raise InstallCancelled()
                    chunk = resp.read(256 * 1024)
                    if not chunk:
                        break
                    out.write(chunk)
                    done += len(chunk)
                    if total:
                        progress(done / total, f"Descargando {label}… {done/1e6:.1f}/{total/1e6:.1f} MB")
                    else:
                        progress(0, f"Descargando {label}… {done/1e6:.1f} MB")
            return
        except InstallCancelled:
            raise
        except (urllib.error.URLError, OSError) as exc:
            last = exc
            if attempt < attempts:
                progress(0, f"Reintentando {label} ({attempt}/{attempts - 1})…")
                time.sleep(2 * attempt)
    reason = getattr(last, "reason", last)
    raise InstallError(f"Sin conexión o servidor no disponible ({label}): {reason}") from last


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _verify_ytdlp(path: Path, log: LogCb) -> None:
    """Comprueba SHA-256 contra el fichero oficial SHA2-256SUMS (si se puede obtener)."""
    try:
        req = urllib.request.Request(YTDLP_SUMS_URL, headers=UA)
        with urllib.request.urlopen(req, timeout=30) as resp:
            text = resp.read().decode("utf-8", "replace")
    except (urllib.error.URLError, OSError):
        log("[setup] No se pudo obtener SHA2-256SUMS; se omite la verificación")
        return
    for line in text.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1].lstrip("*") == YTDLP_ASSET:
            if _sha256(path) != parts[0].lower():
                raise InstallError("La suma SHA-256 de yt-dlp no coincide: descarga corrupta o alterada")
            log("[setup] SHA-256 de yt-dlp verificado ✔")
            return


def _install_single_exe(url: str, name: str, progress: ProgressCb, cancel: Callable[[], bool],
                        log: LogCb, verify: bool = False) -> None:
    dest = bin_dir() / f"{name}{EXE}"
    tmp = bin_dir() / f"{name}.part"
    try:
        _download(url, tmp, name, progress, cancel)
        if verify:
            _verify_ytdlp(tmp, log)
        os.replace(tmp, dest)
        if not IS_WIN:
            dest.chmod(dest.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    finally:
        if tmp.exists():
            tmp.unlink(missing_ok=True)


def _install_ffmpeg_mac(progress: ProgressCb, cancel: Callable[[], bool]) -> None:
    for name, url in FFMPEG_MAC_URLS.items():
        with tempfile.TemporaryDirectory() as td:
            zpath = Path(td) / f"{name}.zip"
            _download(url, zpath, name, progress, cancel)
            try:
                with zipfile.ZipFile(zpath) as zf:
                    member = next((m for m in zf.namelist() if m.rsplit("/", 1)[-1] == name), None)
                    if not member:
                        raise InstallError(f"El ZIP de {name} no contiene el binario")
                    dest = bin_dir() / name
                    with zf.open(member) as src, open(dest, "wb") as dst:
                        shutil.copyfileobj(src, dst)
                    dest.chmod(0o755)
            except zipfile.BadZipFile as exc:
                raise InstallError(f"El archivo de {name} descargado está corrupto") from exc


def _install_ffmpeg(progress: ProgressCb, cancel: Callable[[], bool]) -> None:
    if not IS_WIN:
        return _install_ffmpeg_mac(progress, cancel)
    with tempfile.TemporaryDirectory() as td:
        zpath = Path(td) / "ffmpeg.zip"
        _download(FFMPEG_URL, zpath, "ffmpeg", progress, cancel)
        progress(1, "Extrayendo ffmpeg…")
        try:
            with zipfile.ZipFile(zpath) as zf:
                found = 0
                for member in zf.namelist():
                    base = member.rsplit("/", 1)[-1].lower()
                    if "/bin/" in member and base in ("ffmpeg.exe", "ffprobe.exe"):
                        with zf.open(member) as src, open(bin_dir() / base, "wb") as dst:
                            shutil.copyfileobj(src, dst)
                        found += 1
                if not found:
                    raise InstallError("El ZIP de ffmpeg no contiene ffmpeg.exe")
        except zipfile.BadZipFile as exc:
            raise InstallError("El archivo de ffmpeg descargado está corrupto") from exc


def _install_spotdl(progress: ProgressCb, cancel: Callable[[], bool], log: LogCb) -> None:
    try:
        req = urllib.request.Request(SPOTDL_API, headers=UA)
        with urllib.request.urlopen(req, timeout=30) as resp:
            release = json.load(resp)
    except (urllib.error.URLError, ValueError, OSError) as exc:
        raise InstallError(f"No se pudo consultar la última versión de spotdl: {exc}") from exc
    suffix = "win32.exe" if IS_WIN else "darwin"
    asset = next((a for a in release.get("assets", []) if a["name"].lower().endswith(suffix)), None)
    if not asset:
        raise InstallError("No hay binario para este sistema en la última release de spotdl "
                           "(alternativa: pip install spotdl)")
    _install_single_exe(asset["browser_download_url"], "spotdl", progress, cancel, log)


def install_missing(missing: list[str], progress: ProgressCb, log: LogCb,
                    cancel: Callable[[], bool] = lambda: False) -> list[str]:
    """Instala (o reinstala/actualiza) las herramientas indicadas en ./bin. Devuelve errores."""
    errors: list[str] = []
    try:
        bin_dir().mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return [f"No se puede crear {bin_dir()}: {exc}"]

    installers = {
        "yt-dlp": lambda: _install_single_exe(YTDLP_URL, "yt-dlp", progress, cancel, log, verify=True),
        "ffmpeg": lambda: _install_ffmpeg(progress, cancel),
        "spotdl": lambda: _install_spotdl(progress, cancel, log),
    }
    for name in missing:
        log(f"[setup] Instalando {name}…")
        try:
            installers[name]()
            log(f"[setup] {name} instalado en {bin_dir()}")
        except InstallCancelled:
            errors.append("Instalación cancelada")
            break
        except InstallError as exc:
            log(f"[setup] ERROR: {exc}")
            errors.append(str(exc))
        except Exception as exc:  # noqa: BLE001
            log(f"[setup] ERROR inesperado en {name}: {exc}")
            errors.append(f"{name}: {exc}")
    return errors
