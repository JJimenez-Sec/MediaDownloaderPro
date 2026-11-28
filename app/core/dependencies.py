"""Detección e instalación automática de yt-dlp, ffmpeg y spotdl (Windows y macOS arm64)."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import ssl
import stat
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Callable, Optional

from .logger import get_logger
from .paths import bin_dir, cache_dir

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
SPOTDL_LATEST_WEB = "https://github.com/spotDL/spotify-downloader/releases/latest"

UA = {"User-Agent": "MediaDownloaderPro/2.1"}


def _ssl_context() -> ssl.SSLContext:
    """Contexto TLS que conserva los certificados del SO y añade el bundle de certifi."""
    ctx = ssl.create_default_context()
    try:
        import certifi
        ca = certifi.where()
        if ca and os.path.isfile(ca):
            ctx.load_verify_locations(cafile=ca)
    except Exception:  # noqa: BLE001
        pass
    return ctx


_SSL_CTX = _ssl_context()


def http_open(req, timeout: int = 30):
    return urllib.request.urlopen(req, timeout=timeout, context=_SSL_CTX)


ProgressCb = Callable[[Optional[float], str], None]   # fracción 0..1 o None (indeterminado), texto
LogCb = Callable[[str], None]


class InstallError(Exception):
    pass


class InstallCancelled(Exception):
    pass


def find_tool(name: str) -> Optional[str]:
    """Busca primero en bin_dir() y después en el PATH del sistema."""
    local = bin_dir() / f"{name}{EXE}"
    try:
        if local.is_file():
            return str(local)
    except OSError:
        pass
    path = os.environ.get("PATH", "")
    if EXTRA_PATH:
        path += os.pathsep + EXTRA_PATH
    return shutil.which(name, path=path)


def check_all() -> dict[str, Optional[str]]:
    return {t: find_tool(t) for t in TOOLS}


def env_with_bin() -> dict:
    """Entorno para subprocesos con bin_dir() al principio del PATH."""
    env = os.environ.copy()
    env["PATH"] = str(bin_dir()) + os.pathsep + env.get("PATH", "")
    if EXTRA_PATH:
        env["PATH"] += os.pathsep + EXTRA_PATH
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env.setdefault("NO_COLOR", "1")
    return env


def _atomic_replace(tmp: Path, dest: Path) -> None:
    """Reemplaza el archivo de destino reintentando si Defender/antivirus lo bloquea temporalmente."""
    last: Exception | None = None
    for attempt in range(5):
        try:
            os.replace(tmp, dest)
            return
        except PermissionError as exc:
            last = exc
            time.sleep(0.3)
        except OSError as exc:
            raise InstallError(f"Sin permisos para escribir {dest}: {exc}") from exc
    raise InstallError(f"No se pudo reemplazar {dest} (archivo en uso o bloqueado): {last}") from last


def _format_net_error(label: str, exc: Exception) -> str:
    reason = getattr(exc, "reason", exc)
    msg = str(reason)
    if "certificate" in msg.lower() or isinstance(reason, ssl.SSLError):
        return (f"Error de certificado SSL ({label}): {msg}. "
                "Comprueba la fecha/hora del sistema o si hay un proxy HTTPS.")
    return f"Sin conexión o servidor no disponible ({label}): {msg}"


def _download(url: str, dest: Path, label: str, progress: ProgressCb,
              cancel: Callable[[], bool], attempts: int = 3) -> None:
    """Descarga con reintentos (backoff) ante fallos de red o descargas truncadas."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    last: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            req = urllib.request.Request(url, headers=UA)
            with http_open(req) as resp, open(dest, "wb") as out:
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
                        frac = min(1.0, done / total)
                        progress(frac, f"Descargando {label}… {done/1e6:.1f} / {total/1e6:.1f} MB ({frac * 100:.0f}%)")
                    else:
                        progress(None, f"Descargando {label}… {done/1e6:.1f} MB")
                if total > 0 and done < total:
                    raise OSError(f"Descarga incompleta ({done}/{total} bytes)")
            return
        except InstallCancelled:
            raise
        except (urllib.error.URLError, OSError) as exc:
            last = exc
            if attempt < attempts:
                progress(None, f"Reintentando {label} ({attempt}/{attempts - 1})…")
                time.sleep(2 * attempt)
    assert last is not None
    raise InstallError(_format_net_error(label, last)) from last


def _fetch_json(url: str, attempts: int = 3) -> dict:
    last: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            req = urllib.request.Request(url, headers=UA)
            with http_open(req, timeout=30) as resp:
                return json.load(resp)
        except urllib.error.HTTPError as exc:
            if exc.code in (403, 404):
                raise
            last = exc
        except (urllib.error.URLError, ValueError, OSError) as exc:
            last = exc
        if attempt < attempts:
            time.sleep(2 * attempt)
    assert last is not None
    raise last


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
        with http_open(req) as resp:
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
    bin_dir().mkdir(parents=True, exist_ok=True)
    dest = bin_dir() / f"{name}{EXE}"
    tmp = bin_dir() / f"{name}.part"
    try:
        _download(url, tmp, name, progress, cancel)
        if not tmp.exists() or tmp.stat().st_size == 0:
            raise InstallError(f"El archivo descargado de {name} está vacío")
        if verify:
            progress(None, f"Verificando {name} (SHA-256)…")
            _verify_ytdlp(tmp, log)
        _atomic_replace(tmp, dest)
        if not IS_WIN:
            dest.chmod(dest.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    finally:
        if tmp.exists():
            tmp.unlink(missing_ok=True)


def _extract_zip_binaries(zpath: Path, targets: set[str], required: str,
                          cancel: Callable[[], bool], require_bin_parent: bool = False) -> None:
    """Extrae binarios de un ZIP de forma atómica en bin_dir() usando archivos .part."""
    bin_dir().mkdir(parents=True, exist_ok=True)
    extracted: set[str] = set()
    try:
        with zipfile.ZipFile(zpath) as zf:
            for member in zf.namelist():
                if cancel():
                    raise InstallCancelled()
                norm = member.replace("\\", "/")
                if norm.endswith("/"):
                    continue
                if require_bin_parent and "/bin/" not in norm:
                    continue
                base = norm.rsplit("/", 1)[-1].lower()
                if base not in targets:
                    continue
                dest = bin_dir() / base
                tmp = bin_dir() / f"{base}.part"
                try:
                    with zf.open(member) as src, open(tmp, "wb") as dst:
                        while True:
                            if cancel():
                                raise InstallCancelled()
                            buf = src.read(256 * 1024)
                            if not buf:
                                break
                            dst.write(buf)
                    if not tmp.exists() or tmp.stat().st_size == 0:
                        raise InstallError(f"El binario extraído {base} está vacío")
                    _atomic_replace(tmp, dest)
                    if not IS_WIN:
                        dest.chmod(0o755)
                    extracted.add(base)
                finally:
                    if tmp.exists():
                        tmp.unlink(missing_ok=True)
        if required not in extracted:
            raise InstallError(f"El archivo ZIP no contiene {required}")
    except zipfile.BadZipFile as exc:
        raise InstallError("El archivo ZIP de ffmpeg descargado está corrupto") from exc
    except OSError as exc:
        raise InstallError(f"Error de disco al extraer ffmpeg: {exc}") from exc


def _install_ffmpeg_mac(progress: ProgressCb, cancel: Callable[[], bool]) -> None:
    cache_dir().mkdir(parents=True, exist_ok=True)
    for name, url in FFMPEG_MAC_URLS.items():
        with tempfile.TemporaryDirectory(dir=cache_dir()) as td:
            zpath = Path(td) / f"{name}.zip"
            _download(url, zpath, name, progress, cancel)
            progress(None, f"Extrayendo {name}…")
            _extract_zip_binaries(zpath, {name}, name, cancel, require_bin_parent=False)


def _install_ffmpeg(progress: ProgressCb, cancel: Callable[[], bool]) -> None:
    if not IS_WIN:
        return _install_ffmpeg_mac(progress, cancel)
    cache_dir().mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=cache_dir()) as td:
        zpath = Path(td) / "ffmpeg.zip"
        _download(FFMPEG_URL, zpath, "ffmpeg", progress, cancel)
        progress(None, "Extrayendo ffmpeg…")
        _extract_zip_binaries(zpath, {"ffmpeg.exe", "ffprobe.exe"}, "ffmpeg.exe",
                              cancel, require_bin_parent=True)


def _match_spotdl_asset(assets: list[dict], is_win: bool = IS_WIN) -> Optional[dict]:
    """Selecciona el binario standalone adecuado de la lista de assets de spotdl."""
    if is_win:
        for a in assets:
            if a.get("name", "").lower().endswith("win32.exe"):
                return a
        for a in assets:
            n = a.get("name", "").lower()
            if n.endswith(".exe") and "sha" not in n:
                return a
        return None
    for suffix in ("darwin", "macos"):
        for a in assets:
            if a.get("name", "").lower().endswith(suffix):
                return a
    return None


def _spotdl_fallback_url() -> str:
    """Resuelve el tag de la última release de spotdl vía redirección web (sin usar la API)."""
    req = urllib.request.Request(SPOTDL_LATEST_WEB, headers=UA)
    with http_open(req, timeout=30) as resp:
        final_url = resp.geturl()
    m = re.search(r"/releases/tag/v?([^/?#]+)$", final_url)
    if not m:
        raise InstallError("No se pudo determinar la última versión de spotdl desde GitHub")
    ver = m.group(1)
    suffix = "win32.exe" if IS_WIN else "darwin"
    return f"https://github.com/spotDL/spotify-downloader/releases/download/v{ver}/spotdl-{ver}-{suffix}"


def _install_spotdl(progress: ProgressCb, cancel: Callable[[], bool], log: LogCb) -> None:
    progress(None, "Consultando última versión de spotdl…")
    url: Optional[str] = None
    try:
        release = _fetch_json(SPOTDL_API)
        asset = _match_spotdl_asset(release.get("assets", []))
        if asset:
            url = asset["browser_download_url"]
    except (urllib.error.URLError, ValueError, OSError) as exc:
        log(f"[setup] Aviso consultando API de GitHub para spotdl ({exc}); usando ruta directa…")
    if not url:
        try:
            url = _spotdl_fallback_url()
        except (urllib.error.URLError, OSError) as exc:
            raise InstallError(_format_net_error("spotdl", exc)) from exc
    _install_single_exe(url, "spotdl", progress, cancel, log)


def install_missing(missing: list[str], progress: ProgressCb, log: LogCb,
                    cancel: Callable[[], bool] = lambda: False) -> list[str]:
    """Instala (o reinstala/actualiza) las herramientas indicadas en bin_dir(). Devuelve errores."""
    errors: list[str] = []
    app_log = get_logger()
    try:
        bin_dir().mkdir(parents=True, exist_ok=True)
        cache_dir().mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        msg = f"No se pueden crear los directorios de datos ({bin_dir()}): {exc}"
        app_log.error(msg)
        return [msg]

    total = len(missing)
    last_t = [0.0]
    last_indet = [None]

    for idx, name in enumerate(missing, 1):
        prefix = f"[{idx}/{total}] " if total > 1 else ""

        def step_progress(frac: Optional[float], text: str, prefix=prefix) -> None:
            now = time.monotonic()
            indet = frac is None
            force = (indet or indet != last_indet[0] or frac == 0.0 or (frac is not None and frac >= 1.0))
            if not force and (now - last_t[0]) < 0.08:
                return
            last_t[0] = now
            last_indet[0] = indet
            progress(frac, f"{prefix}{text}")

        installers = {
            "yt-dlp": lambda: _install_single_exe(YTDLP_URL, "yt-dlp", step_progress, cancel, log, verify=True),
            "ffmpeg": lambda: _install_ffmpeg(step_progress, cancel),
            "spotdl": lambda: _install_spotdl(step_progress, cancel, log),
        }
        msg = f"[setup] Instalando {name}…"
        log(msg)
        app_log.info(msg)
        step_progress(None, f"Preparando {name}…")
        try:
            installers[name]()
            ok_msg = f"[setup] {name} instalado en {bin_dir()}"
            log(ok_msg)
            app_log.info(ok_msg)
        except InstallCancelled:
            errors.append("Instalación cancelada")
            break
        except InstallError as exc:
            err_msg = f"[setup] ERROR: {exc}"
            log(err_msg)
            app_log.error(err_msg)
            errors.append(str(exc))
        except Exception as exc:  # noqa: BLE001
            err_msg = f"[setup] ERROR inesperado en {name}: {exc}"
            log(err_msg)
            app_log.exception("Error inesperado instalando %s", name)
            errors.append(f"{name}: {exc}")
    return errors
