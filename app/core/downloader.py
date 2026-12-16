"""Detección de motor, análisis de formatos y ejecución de descargas."""
from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import sys
import threading
import urllib.request
from dataclasses import dataclass, field
from typing import Callable, Optional
from urllib.parse import parse_qs, urlparse

from .dependencies import UA, http_open, env_with_bin, find_tool

ENGINE_YTDLP = "yt-dlp"
ENGINE_SPOTDL = "spotdl"

AUDIO_FORMATS = ["MP3", "FLAC", "M4A", "OPUS", "WAV"]
AUDIO_FORMATS_LOSSY = ["MP3", "OPUS", "M4A"]
AUDIO_FORMATS_LOSSLESS = ["FLAC", "WAV", "MP3", "OPUS", "M4A"]
THUMB_FORMATS = ("mp3", "m4a", "flac")      # formatos que admiten carátula incrustada
BROWSERS = ["", "chrome", "firefox", "edge", "brave", "opera", "vivaldi", "safari"]
CREATE_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


class DownloadError(Exception):
    """Error legible para el usuario."""


class DownloadCancelled(Exception):
    pass


# ---------------------------------------------------------------- URL / motor
def is_valid_url(url: str) -> bool:
    url = url.strip()
    try:
        p = urlparse(url)
    except ValueError:
        return False
    return p.scheme in ("http", "https") and bool(p.netloc) and "." in p.netloc and " " not in url


def detect_engine(url: str) -> Optional[str]:
    """None si la URL no es válida."""
    url = url.strip()
    if not is_valid_url(url):
        return None
    host = urlparse(url).netloc.lower().split(":")[0]
    if host == "open.spotify.com" or host.endswith(".spotify.com") or host == "spotify.link":
        return ENGINE_SPOTDL
    return ENGINE_YTDLP


def is_instagram_url(url: str) -> bool:
    url = url.strip()
    if not is_valid_url(url):
        return False
    host = urlparse(url).netloc.lower().split("@")[-1].split(":")[0]
    return host == "instagram.com" or host.endswith(".instagram.com")


def is_instagram_post(url: str) -> bool:
    if not is_instagram_url(url):
        return False
    path = urlparse(url.strip()).path
    return "/p/" in path or "/tv/" in path


def instagram_img_index(url: str) -> Optional[int]:
    if not is_instagram_url(url):
        return None
    vals = parse_qs(urlparse(url.strip()).query).get("img_index") or []
    for v in vals:
        if v.isdigit():
            n = int(v)
            if n >= 1:
                return n
    return None


def fetch_bytes(url: str, timeout: int = 10, limit: int = 3_000_000) -> bytes:
    req = urllib.request.Request(url, headers=UA)
    with http_open(req, timeout) as resp:
        return resp.read(limit)


# --------------------------------------------------------------------- análisis
@dataclass
class QualityOption:
    label: str
    selector: str          # -f para video; vacío para audio


@dataclass
class MediaInfo:
    title: str = ""
    uploader: str = ""
    duration: int = 0
    is_playlist: bool = False
    playlist_count: int = 0
    thumbnail: str = ""
    video_options: list[QualityOption] = field(default_factory=list)
    audio_options: list[QualityOption] = field(default_factory=list)
    audio_is_lossless: bool = False
    audio_best: str = ""    # descripción de la mejor pista de audio

    def summary(self) -> str:
        parts = [self.title or "(sin título)"]
        if self.uploader:
            parts.append(self.uploader)
        if self.duration:
            m, s = divmod(int(self.duration), 60)
            h, m = divmod(m, 60)
            parts.append(f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}")
        if self.is_playlist:
            parts.append(f"lista de {self.playlist_count or '?'} elementos")
        return "  ·  ".join(parts)


def _classify_error(text: str) -> str:
    low = text.lower()
    if any(k in low for k in ("getaddrinfo", "temporary failure in name", "network is unreachable",
                              "timed out", "connection", "urlopen error", "unable to download webpage")):
        return "Sin conexión a Internet o el sitio no responde."
    if "unsupported url" in low:
        return "URL no soportada por yt-dlp."
    if "429" in low or "too many requests" in low:
        return "Demasiadas peticiones (HTTP 429). Espera un rato o usa cookies del navegador."
    if any(k in low for k in ("no video formats found", "no video in this post",
                              "does not pass filter (format_id)")):
        return "Esta publicación o elemento no contiene vídeo (solo imagen)."
    if any(k in low for k in ("private video", "sign in", "login required", "confirm your age",
                              "empty media response", "redirected to the login page", "restricted video")):
        return "El contenido es privado o requiere iniciar sesión (prueba las cookies del navegador en Ajustes)."
    if "video unavailable" in low or "not available" in low:
        return "El contenido no está disponible."
    if "ffmpeg" in low and ("not found" in low or "not installed" in low):
        return "No se encuentra ffmpeg."
    if "permission denied" in low or "access is denied" in low:
        return "Sin permisos para escribir en la carpeta de destino."
    lines = [ln.strip() for ln in text.strip().splitlines() if ln.strip()]
    for ln in reversed(lines):
        if ln.lower().startswith("error:"):
            return ln[:300]
    return lines[-1][:300] if lines else "Error desconocido."


def analyze(url: str, cookies_browser: str = "") -> MediaInfo:
    ytdlp = find_tool("yt-dlp")
    if not ytdlp:
        raise DownloadError("yt-dlp no está disponible.")
    u = url.strip()
    cmd = [ytdlp, "-J", "--no-warnings", "--encoding", "utf-8"]
    img_idx = instagram_img_index(u)
    ig_post = is_instagram_post(u)
    if img_idx is not None:
        cmd += ["--playlist-items", str(img_idx)]
    elif ig_post:
        cmd += ["--ignore-no-formats-error", "--playlist-end", "20"]
    else:
        cmd += ["--playlist-items", "1"]
    if cookies_browser:
        cmd += ["--cookies-from-browser", cookies_browser]
    cmd.append(u)
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=120, env=env_with_bin(),
                              creationflags=CREATE_NO_WINDOW, encoding="utf-8", errors="replace")
    except subprocess.TimeoutExpired as exc:
        raise DownloadError("Tiempo de espera agotado al analizar la URL.") from exc
    except OSError as exc:
        raise DownloadError(f"No se pudo ejecutar yt-dlp: {exc}") from exc
    if proc.returncode != 0:
        raise DownloadError(_classify_error(proc.stderr or proc.stdout))
    try:
        data = json.loads(proc.stdout)
    except ValueError as exc:
        raise DownloadError("Respuesta de yt-dlp no válida.") from exc
    info = parse_info(data)
    if ig_post:
        if data.get("_type") == "playlist":
            entries = [e for e in (data.get("entries") or []) if e]
            video_count = sum(1 for e in entries if e.get("formats"))
            if video_count == 0:
                msg = ("No se encontró un vídeo en el elemento indicado de Instagram."
                       if img_idx is not None else
                       "Esta publicación de Instagram no contiene vídeo (solo imágenes).")
                raise DownloadError(msg)
            if img_idx is not None or video_count == 1:
                info.is_playlist = False
                info.playlist_count = 0
            else:
                info.is_playlist = True
                info.playlist_count = video_count
        elif not data.get("formats"):
            raise DownloadError("Esta publicación de Instagram no contiene vídeo (solo imagen).")
    return info


def parse_info(data: dict) -> MediaInfo:
    info = MediaInfo()
    if data.get("_type") == "playlist":
        info.is_playlist = True
        info.playlist_count = data.get("playlist_count") or len(data.get("entries") or [])
        info.title = data.get("title") or ""
        entries = [e for e in (data.get("entries") or []) if e]
        item = next((e for e in entries if e.get("formats")), entries[0] if entries else {})
    else:
        item = data
        info.title = data.get("title") or ""
    info.uploader = item.get("uploader") or item.get("channel") or data.get("uploader") or ""
    info.duration = int(item.get("duration") or 0)
    info.thumbnail = item.get("thumbnail") or data.get("thumbnail") or ""
    if info.is_playlist and not info.title:
        info.title = item.get("title") or ""
    formats = item.get("formats") or []
    info.video_options = _video_options(formats)
    info.audio_options, info.audio_is_lossless = _audio_options(formats)
    info.audio_best = _best_audio(formats)
    return info


def _codec_name(vcodec: str) -> str:
    v = (vcodec or "").lower()
    for key, name in (("av01", "AV1"), ("vp09", "VP9"), ("vp9", "VP9"), ("avc1", "H.264"),
                      ("h264", "H.264"), ("hev", "H.265"), ("hvc", "H.265")):
        if v.startswith(key):
            return name
    return v.split(".")[0].upper() or "?"


def _video_options(formats: list[dict]) -> list[QualityOption]:
    by_height: dict[int, dict] = {}
    for f in formats:
        if (f.get("vcodec") or "none") == "none" or not f.get("height"):
            continue
        h = int(f["height"])
        score = (float(f.get("fps") or 0), float(f.get("tbr") or 0))
        cur = by_height.get(h)
        if cur is None or score > cur["score"]:
            by_height[h] = {"score": score, "fmt": f}
    options: list[QualityOption] = []
    for i, h in enumerate(sorted(by_height, reverse=True)):
        f = by_height[h]["fmt"]
        fps = int(round(f.get("fps") or 0))
        label = f"{h}p · {_codec_name(f.get('vcodec'))}"
        if fps:
            label += f" · {fps} fps"
        if i == 0:
            label = "★ Máxima: " + label
            selector = "bestvideo+bestaudio/best"          # igual que el .bat original
        else:
            selector = f"bestvideo[height<={h}]+bestaudio/best[height<={h}]"
        options.append(QualityOption(label, selector))
    if not options:
        options.append(QualityOption("★ Máxima disponible", "bestvideo+bestaudio/best"))
    return options


def _audio_codec_info(acodec: str, ext: str = "") -> tuple[str, int, bool]:
    """Devuelve (nombre_visible, prioridad_códec, es_lossless)."""
    a = (acodec or "").lower()
    e = (ext or "").lower()
    if a.startswith("flac") or e == "flac":
        return "FLAC", 5, True
    if a.startswith("alac") or e == "alac":
        return "ALAC", 5, True
    if a.startswith(("pcm", "wav")) or e == "wav":
        return "WAV", 5, True
    if a.startswith("aiff") or e == "aiff":
        return "AIFF", 5, True
    if a.startswith(("ape", "wavpack", "wv")) or e in ("ape", "wv"):
        return (a.split(".")[0] or e).upper(), 5, True
    if a.startswith("opus"):
        return "OPUS", 4, False
    if a.startswith("vorbis"):
        return "OGG", 3, False
    if a.startswith(("mp4a", "aac")):
        return "AAC", 3, False
    if a.startswith("mp3"):
        return "MP3", 2, False
    return (a.split(".")[0].upper() or e.upper() or "AUDIO"), 1, False


def _audio_score(fmt: dict) -> tuple[int, float, int, int, float]:
    name, rank, lossless = _audio_codec_info(fmt.get("acodec") or "", fmt.get("ext") or "")
    abr = float(fmt.get("abr") or fmt.get("tbr") or 0)
    asr = int(fmt.get("asr") or 0)
    # Opus 125-128 kbps ofrece mayor ancho de banda/calidad que AAC ~129 kbps (como elige yt-dlp)
    eff = abr * (1.25 if name == "OPUS" else 1.0)
    return (1 if lossless else 0, eff, rank, asr, abr)


def _format_asr(asr: int) -> str:
    if not asr:
        return ""
    khz = asr / 1000.0
    return f"{int(khz)} kHz" if khz.is_integer() else f"{khz:.1f} kHz"


def _audio_options(formats: list[dict]) -> tuple[list[QualityOption], bool]:
    """Lista las pistas de audio reales detectadas ordenadas de mayor a menor calidad."""
    dedup: dict[tuple[str, int, int], tuple[tuple[int, float, int, int, float], dict]] = {}
    any_lossless = False
    for f in formats:
        if (f.get("acodec") or "none") == "none" or (f.get("vcodec") or "none") != "none":
            continue
        name, _rank, lossless = _audio_codec_info(f.get("acodec") or "", f.get("ext") or "")
        any_lossless = any_lossless or lossless
        abr = int(round(float(f.get("abr") or f.get("tbr") or 0)))
        asr = int(f.get("asr") or 0)
        key = (name, abr, asr)
        score = _audio_score(f)
        cur = dedup.get(key)
        if cur is None or score > cur[0]:
            dedup[key] = (score, f)

    if not dedup:
        return [QualityOption("★ Máxima disponible", "bestaudio/best")], False

    ranked = sorted(dedup.values(), key=lambda x: x[0], reverse=True)
    options: list[QualityOption] = []
    for i, (score, f) in enumerate(ranked):
        name, _rank, lossless = _audio_codec_info(f.get("acodec") or "", f.get("ext") or "")
        abr = int(round(float(f.get("abr") or f.get("tbr") or 0)))
        asr_txt = _format_asr(int(f.get("asr") or 0))
        parts = ["Lossless" if lossless else (f"{abr} kbps" if abr else "Audio"), name]
        if asr_txt:
            parts.append(asr_txt)
        label = " · ".join(parts)
        if i == 0:
            label = "★ Máxima: " + label
        fmt_id = str(f.get("format_id") or "").strip()
        selector = f"{fmt_id}/bestaudio/best" if fmt_id else "bestaudio/best"
        options.append(QualityOption(label, selector))
    return options, any_lossless


def _best_audio(formats: list[dict]) -> str:
    audio_fmts = [
        f for f in formats
        if (f.get("acodec") or "none") != "none" and (f.get("vcodec") or "none") == "none"
    ]
    if not audio_fmts:
        return "Mejor audio disponible"
    f = max(audio_fmts, key=_audio_score)
    name, _rank, lossless = _audio_codec_info(f.get("acodec") or "", f.get("ext") or "")
    abr = int(round(float(f.get("abr") or f.get("tbr") or 0)))
    if lossless:
        return f"Lossless · {name}"
    return f"{abr} kbps · {name}" if abr else name


# -------------------------------------------------------------------- peticiones
@dataclass
class DownloadRequest:
    url: str
    engine: str
    mode: str                 # "Video" | "Audio"
    out_dir: str
    video_selector: str = "bestvideo+bestaudio/best"
    audio_selector: str = "bestaudio/best"
    audio_format: str = "MP3"
    audio_quality: str = "320"        # "320" | "vbr0" | "max" | "192" | "128"
    subs_mode: str = "none"           # none | embed | srt
    sub_langs: str = "es.*,en.*"
    embed_thumbnail: bool = True
    cookies_browser: str = ""
    rate_limit: str = ""
    template: str = "%(title)s.%(ext)s"
    playlist_mode: str = "single"     # single | all
    playlist_items: str = ""
    trim_start: str = ""
    trim_end: str = ""


_TIME_RE = re.compile(r"^(\d+:)?\d{1,2}:\d{2}(\.\d+)?$|^\d+(\.\d+)?$")
_RATE_RE = re.compile(r"^\d+(\.\d+)?[KkMmGg]?$")
_ITEMS_RE = re.compile(r"^[\d,\-: ]+$")


def validate_request(r: DownloadRequest) -> Optional[str]:
    """Devuelve un mensaje de error o None si la petición es válida."""
    if not is_valid_url(r.url):
        return "URL no válida."
    for label, v in (("inicio", r.trim_start), ("fin", r.trim_end)):
        if v and not _TIME_RE.match(v):
            return f"Tiempo de {label} no válido (usa mm:ss, hh:mm:ss o segundos)."
    if r.rate_limit and not _RATE_RE.match(r.rate_limit):
        return "Límite de velocidad no válido (ej. 500K, 2M)."
    if r.playlist_items and not _ITEMS_RE.match(r.playlist_items):
        return "Elementos de lista no válidos (ej. 1-5,8)."
    if ".." in r.template or os.path.isabs(r.template):
        return "La plantilla de nombre no puede ser una ruta absoluta ni contener '..'."
    return None


def build_ytdlp_cmd(r: DownloadRequest, exe: str, ffmpeg: Optional[str]) -> list[str]:
    url = r.url.strip()
    template = r.template.strip() or "%(title)s.%(ext)s"
    if "%(ext)s" not in template:
        template += ".%(ext)s"
    if (is_instagram_url(url) and "%(id)s" not in template
            and "%(playlist_index)s" not in template and template == "%(title)s.%(ext)s"):
        template = "%(title)s [%(id)s].%(ext)s"
    cmd = [exe, "--newline", "--color", "never", "--encoding", "utf-8",
           "--retries", "10", "--fragment-retries", "10", "--concurrent-fragments", "4",
           "--progress-template",
           "download:[PROG]%(progress._percent_str)s|%(progress._speed_str)s|%(progress._eta_str)s",
           "-o", os.path.join(r.out_dir, template)]
    if ffmpeg:
        cmd += ["--ffmpeg-location", ffmpeg]
    if r.playlist_mode == "single":
        img_idx = instagram_img_index(url)
        if img_idx is not None:
            cmd += ["--playlist-items", str(img_idx)]
        elif is_instagram_post(url):
            cmd += ["--ignore-no-formats-error", "--match-filter", "format_id"]
        else:
            cmd.append("--no-playlist")
    else:
        cmd.append("--yes-playlist")
        if r.playlist_items:
            cmd += ["--playlist-items", r.playlist_items.replace(" ", "")]
        if is_instagram_post(url):
            cmd += ["--ignore-no-formats-error", "--match-filter", "format_id"]
    if r.cookies_browser:
        cmd += ["--cookies-from-browser", r.cookies_browser]
    if r.rate_limit:
        cmd += ["-r", r.rate_limit]
    if r.trim_start or r.trim_end:
        cmd += ["--download-sections", f"*{r.trim_start or '0'}-{r.trim_end or 'inf'}",
                "--force-keyframes-at-cuts"]

    if r.mode == "Video":
        cmd += ["-f", r.video_selector, "--merge-output-format", "mp4",
                "--embed-metadata", "--embed-chapters"]
        if r.subs_mode in ("embed", "srt") and r.sub_langs:
            cmd += ["--write-subs", "--write-auto-subs", "--sub-langs", r.sub_langs]
            cmd += ["--embed-subs"] if r.subs_mode == "embed" else ["--convert-subs", "srt"]
        if r.embed_thumbnail:
            cmd += ["--embed-thumbnail", "--convert-thumbnails", "jpg"]
    else:
        fmt = r.audio_format.lower()
        if r.audio_selector:
            cmd += ["-f", r.audio_selector]
        cmd += ["-x", "--audio-format", fmt]
        if fmt not in ("flac", "wav"):
            q = {"320": "320K", "vbr0": "0", "max": "0", "192": "192K", "128": "128K"}.get(r.audio_quality, "320K")
            cmd += ["--audio-quality", q]
        cmd += ["--embed-metadata"]
        if r.embed_thumbnail and fmt in THUMB_FORMATS:
            cmd += ["--embed-thumbnail", "--convert-thumbnails", "jpg"]
    cmd.append(url)
    return cmd


def build_spotdl_cmd(r: DownloadRequest, exe: str, ffmpeg: Optional[str]) -> list[str]:
    fmt = r.audio_format.lower()
    cmd = [exe, "download", r.url, "--simple-tui", "--output",
           os.path.join(r.out_dir, "{artists} - {title}.{output-ext}"), "--format", fmt]
    if fmt in ("mp3", "m4a", "opus"):
        q = {"320": "320k", "vbr0": "320k", "max": "320k", "192": "192k", "128": "128k"}.get(r.audio_quality, "320k")
        cmd += ["--bitrate", q]
    if ffmpeg:
        cmd += ["--ffmpeg", ffmpeg]
    return cmd


# -------------------------------------------------------------------- descarga
ProgressFn = Callable[[Optional[float], str], None]   # porcentaje 0-100 o None (indeterminado), texto

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
_PROG_RE = re.compile(r"\[PROG\]\s*([^|]*)\|([^|]*)\|(.*)")
_DL_FALLBACK_RE = re.compile(
    r"^\[download\]\s+~?\s*([\d.]+)%(?:\s+of\s+[^a-zA-Z]*\S+)?(?:\s+at\s+(\S+))?(?:\s+ETA\s+(\S+))?"
)
_ITEM_RE = re.compile(r"Downloading item (\d+) of (\d+)")
_POSTPROC_PREFIXES = (
    "[Merger]", "[ExtractAudio]", "[VideoConvertor]", "[Metadata]",
    "[EmbedThumbnail]", "[EmbedSubtitle]", "[Fixup", "[ModifyChapters]", "[MoveFiles]",
)
_SPOTDL_FOUND_RE = re.compile(r"Found\s+(\d+)\s+songs?", re.IGNORECASE)
_SPOTDL_DONE_RE = re.compile(r"^(?:Downloaded|Skipping)\b", re.IGNORECASE)
_FILE_RES = [
    re.compile(r"^\[download\] Destination: (.+)$"),
    re.compile(r'^\[Merger\] Merging formats into "(.+)"$'),
    re.compile(r"^\[ExtractAudio\] Destination: (.+)$"),
    re.compile(r"^\[download\] (.+) has already been downloaded"),
    re.compile(r"^\[VideoConvertor\] Converting video from \w+ to \w+; Destination: (.+)$"),
]
_SKIP_EXT = (".vtt", ".srt", ".ass", ".jpg", ".jpeg", ".png", ".webp", ".part", ".json",
             ".ytdl", ".description")


def strip_ansi(text: str) -> str:
    return _ANSI_RE.sub("", text)


def _clean_metric(val: str) -> str:
    v = val.strip()
    return "" if v.upper() in ("", "N/A", "NA", "UNKNOWN", "~", "NONE") else v


def parse_ytdlp_progress(line: str, item_txt: str = "") -> Optional[tuple[Optional[float], str]]:
    """Extrae (porcentaje 0..100 o None si indeterminado, texto) de una línea de yt-dlp."""
    m = _PROG_RE.search(line)
    if m:
        pct_raw = m.group(1).strip().lstrip("~").rstrip("%").strip()
        speed = _clean_metric(m.group(2))
        eta = _clean_metric(m.group(3))
        try:
            pct: Optional[float] = max(0.0, min(100.0, float(pct_raw)))
        except ValueError:
            pct = None
        if pct is None:
            parts = [f"{item_txt}Descargando…"]
            if speed:
                parts.append(speed)
            return None, "  ·  ".join(parts)
        parts = [f"{item_txt}{pct:.1f}%"]
        if speed:
            parts.append(speed)
        if eta:
            parts.append(f"ETA {eta}")
        return pct, "  ·  ".join(parts)

    mf = _DL_FALLBACK_RE.match(line)
    if mf:
        pct = max(0.0, min(100.0, float(mf.group(1))))
        speed = _clean_metric(mf.group(2) or "")
        eta = _clean_metric(mf.group(3) or "")
        parts = [f"{item_txt}{pct:.1f}%"]
        if speed:
            parts.append(speed)
        if eta:
            parts.append(f"ETA {eta}")
        return pct, "  ·  ".join(parts)

    if line.startswith(_POSTPROC_PREFIXES):
        return None, f"{item_txt}Procesando audio/video con ffmpeg…"
    return None


def parse_spotdl_line(line: str, state: dict) -> Optional[tuple[Optional[float], str]]:
    """Extrae progreso de spotdl sin confundir porcentajes en títulos de canciones."""
    clean = strip_ansi(line).strip()
    if not clean:
        return None
    mf = _SPOTDL_FOUND_RE.search(clean)
    if mf:
        total = int(mf.group(1))
        state["total"] = total
        if total > 1:
            return 0.0, f"Encontradas {total} canciones…"
        return None, "Buscando y descargando audio…"
    if _SPOTDL_DONE_RE.match(clean):
        state["done"] = state.get("done", 0) + 1
        done = state["done"]
        total = state.get("total", 0)
        if total > 1:
            pct = min(99.0, done / total * 100.0)
            return pct, f"Descargadas {done}/{total} canciones ({pct:.0f}%)"
        return None, "Finalizando descarga…"
    low = clean.lower()
    if "converting" in low or "ffmpeg" in low:
        return None, "Procesando audio con ffmpeg…"
    if "processing query" in low or "searching" in low:
        return None, "Buscando coincidencia…"
    return None


def extract_filepath(line: str) -> Optional[str]:
    for rx in _FILE_RES:
        m = rx.match(line)
        if m:
            p = m.group(1).strip()
            return None if p.lower().endswith(_SKIP_EXT) else p
    return None


class Downloader:
    def __init__(self) -> None:
        self._proc: Optional[subprocess.Popen] = None
        self._cancelled = threading.Event()
        self._lock = threading.Lock()

    def cancel(self) -> None:
        self._cancelled.set()
        with self._lock:
            proc = self._proc
        if proc and proc.poll() is None:
            # mata también a ffmpeg y otros procesos hijos
            if sys.platform == "win32":
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                               capture_output=True, creationflags=CREATE_NO_WINDOW)
            else:
                try:
                    os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
                except (ProcessLookupError, PermissionError):
                    proc.kill()

    def run(self, r: DownloadRequest, on_progress: ProgressFn,
            on_log: Callable[[str], None]) -> str:
        """Ejecuta la descarga (bloqueante). Devuelve la ruta del archivo final si se conoce."""
        self._cancelled.clear()
        err = validate_request(r)
        if err:
            raise DownloadError(err)
        try:
            os.makedirs(r.out_dir, exist_ok=True)
        except OSError as exc:
            raise DownloadError(f"No se puede crear/escribir en la carpeta de destino: {exc}") from exc
        ffmpeg = find_tool("ffmpeg")
        if not ffmpeg:
            raise DownloadError("ffmpeg no está disponible.")
        exe = find_tool(r.engine)
        if not exe:
            raise DownloadError(f"{r.engine} no está disponible.")

        cmd = build_ytdlp_cmd(r, exe, ffmpeg) if r.engine == ENGINE_YTDLP else build_spotdl_cmd(r, exe, ffmpeg)
        on_log("$ " + subprocess.list2cmdline(cmd))
        try:
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    stdin=subprocess.DEVNULL, env=env_with_bin(),
                                    creationflags=CREATE_NO_WINDOW, encoding="utf-8",
                                    errors="replace", bufsize=1,
                                    start_new_session=(sys.platform != "win32"))
        except OSError as exc:
            raise DownloadError(f"No se pudo iniciar el proceso: {exc}") from exc
        with self._lock:
            self._proc = proc
        on_progress(None, "Conectando…")

        tail: list[str] = []
        item_txt = ""
        spotdl_state: dict[str, int] = {"total": 0, "done": 0}
        filepath = ""
        assert proc.stdout is not None
        try:
            for raw in proc.stdout:
                line = strip_ansi(raw).rstrip()
                if not line:
                    continue
                if r.engine == ENGINE_YTDLP and "[PROG]" in line:
                    parsed = parse_ytdlp_progress(line, item_txt)
                    if parsed:
                        on_progress(*parsed)
                    continue
                on_log(line)
                tail.append(line)
                tail = tail[-30:]
                if r.engine == ENGINE_YTDLP:
                    fp = extract_filepath(line)
                    if fp:
                        filepath = fp
                    mi = _ITEM_RE.search(line)
                    if mi:
                        item_txt = f"[{mi.group(1)}/{mi.group(2)}] "
                    else:
                        parsed = parse_ytdlp_progress(line, item_txt)
                        if parsed:
                            on_progress(*parsed)
                else:
                    parsed = parse_spotdl_line(line, spotdl_state)
                    if parsed:
                        on_progress(*parsed)
            code = proc.wait()
        finally:
            with self._lock:
                self._proc = None
            if proc.poll() is None:
                proc.kill()

        if self._cancelled.is_set():
            raise DownloadCancelled()
        tail_txt = "\n".join(tail)
        if code != 0:
            raise DownloadError(_classify_error(tail_txt))
        if r.engine == ENGINE_YTDLP and not filepath and any(
                k in tail_txt.lower() for k in ("no video formats found", "no video in this post", "does not pass filter")):
            raise DownloadError(_classify_error(tail_txt))
        if r.engine == ENGINE_SPOTDL and spotdl_state["done"] == 0 and any(
                "error" in t.lower() or "lookuperror" in t.lower() for t in tail):
            raise DownloadError(_classify_error(tail_txt))
        return filepath

