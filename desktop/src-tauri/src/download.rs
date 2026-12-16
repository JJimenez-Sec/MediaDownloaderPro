//! Detección de motor, análisis de calidad máxima y ejecución/cancelación de descargas.
use regex::Regex;
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::collections::BTreeMap;
use std::path::PathBuf;
use std::process::Stdio;
use std::sync::atomic::Ordering;
use std::sync::LazyLock;
use std::time::Duration;
use tauri::{AppHandle, Emitter, Manager};
use tokio::io::{AsyncRead, AsyncReadExt};
use tokio::sync::mpsc;

use crate::deps::find_tool;
use crate::util::{self, AppState};

pub const ENGINE_YTDLP: &str = "yt-dlp";
pub const ENGINE_SPOTDL: &str = "spotdl";

// ----------------------------------------------------------------- motor / URL
pub fn is_valid_url(url: &str) -> bool {
    let u = url.trim();
    let rest = match u.strip_prefix("https://").or_else(|| u.strip_prefix("http://")) {
        Some(r) => r,
        None => return false,
    };
    let host = rest.split(['/', '?', '#']).next().unwrap_or("");
    !u.contains(' ') && host.contains('.') && !host.starts_with('.') && !host.ends_with('.')
}

fn url_host(url: &str) -> Option<String> {
    if !is_valid_url(url) {
        return None;
    }
    let rest = url.trim().split("://").nth(1)?;
    let host = rest
        .split(['/', '?', '#'])
        .next()?
        .rsplit('@')
        .next()?
        .split(':')
        .next()?
        .to_lowercase();
    Some(host)
}

pub fn detect_engine(url: &str) -> Option<&'static str> {
    let host = url_host(url)?;
    if host == "open.spotify.com" || host.ends_with(".spotify.com") || host == "spotify.link" {
        Some(ENGINE_SPOTDL)
    } else {
        Some(ENGINE_YTDLP)
    }
}

pub fn is_instagram_url(url: &str) -> bool {
    url_host(url).is_some_and(|h| h == "instagram.com" || h.ends_with(".instagram.com"))
}

pub fn is_instagram_post(url: &str) -> bool {
    if !is_instagram_url(url) {
        return false;
    }
    let Some(rest) = url.trim().split("://").nth(1) else {
        return false;
    };
    let after_host = rest.split(['?', '#']).next().unwrap_or("");
    let path = match after_host.find('/') {
        Some(idx) => &after_host[idx..],
        None => "",
    };
    path.contains("/p/") || path.contains("/tv/")
}

pub fn instagram_img_index(url: &str) -> Option<u32> {
    if !is_instagram_url(url) {
        return None;
    }
    let without_frag = url.trim().split('#').next().unwrap_or("");
    let query = without_frag.split_once('?')?.1;
    for pair in query.split('&') {
        if let Some((k, v)) = pair.split_once('=') {
            if k == "img_index" {
                if let Ok(n) = v.parse::<u32>() {
                    if n >= 1 {
                        return Some(n);
                    }
                }
            }
        }
    }
    None
}

// -------------------------------------------------------------------- análisis
#[derive(Serialize, Clone)]
pub struct QualityOption {
    pub label: String,
    pub selector: String,
}

#[derive(Serialize, Default)]
pub struct MediaInfo {
    pub title: String,
    pub uploader: String,
    pub duration: u64,
    pub is_playlist: bool,
    pub playlist_count: u64,
    pub thumbnail: String,
    pub video_options: Vec<QualityOption>,
    pub audio_best: String,
    pub audio_lossless: bool,
}

fn s(v: &Value, k: &str) -> String {
    v[k].as_str().unwrap_or("").to_string()
}

fn codec_name(v: &str) -> String {
    let v = v.to_lowercase();
    for (k, n) in [("av01", "AV1"), ("vp09", "VP9"), ("vp9", "VP9"), ("avc1", "H.264"), ("h264", "H.264"), ("hev", "H.265"), ("hvc", "H.265")] {
        if v.starts_with(k) {
            return n.into();
        }
    }
    v.split('.').next().unwrap_or("?").to_uppercase()
}

/// (nombre, prioridad, lossless)
fn audio_codec_info(acodec: &str, ext: &str) -> (String, u8, bool) {
    let (a, e) = (acodec.to_lowercase(), ext.to_lowercase());
    if a.starts_with("flac") || e == "flac" {
        ("FLAC".into(), 5, true)
    } else if a.starts_with("alac") {
        ("ALAC".into(), 5, true)
    } else if a.starts_with("pcm") || a.starts_with("wav") || e == "wav" {
        ("WAV".into(), 5, true)
    } else if a.starts_with("opus") {
        ("OPUS".into(), 4, false)
    } else if a.starts_with("vorbis") {
        ("OGG".into(), 3, false)
    } else if a.starts_with("mp4a") || a.starts_with("aac") {
        ("AAC".into(), 3, false)
    } else if a.starts_with("mp3") {
        ("MP3".into(), 2, false)
    } else {
        (a.split('.').next().unwrap_or("").to_uppercase(), 1, false)
    }
}

fn video_options(formats: &[Value]) -> Vec<QualityOption> {
    // altura -> (fps, tbr, formato)
    let mut by_h: BTreeMap<u64, (f64, f64, &Value)> = BTreeMap::new();
    for f in formats {
        let vc = f["vcodec"].as_str().unwrap_or("none");
        let Some(h) = f["height"].as_u64() else { continue };
        if vc == "none" {
            continue;
        }
        let score = (f["fps"].as_f64().unwrap_or(0.0), f["tbr"].as_f64().unwrap_or(0.0));
        let better = by_h.get(&h).map_or(true, |c| score > (c.0, c.1));
        if better {
            by_h.insert(h, (score.0, score.1, f));
        }
    }
    let mut out = Vec::new();
    for (i, (h, (fps, _, f))) in by_h.iter().rev().enumerate() {
        let mut label = format!("{h}p · {}", codec_name(f["vcodec"].as_str().unwrap_or("")));
        if *fps > 0.0 {
            label += &format!(" · {} fps", fps.round() as u32);
        }
        let selector = if i == 0 {
            "bestvideo+bestaudio/best".to_string()
        } else {
            format!("bestvideo[height<={h}]+bestaudio/best[height<={h}]")
        };
        out.push(QualityOption { label, selector });
    }
    if out.is_empty() {
        out.push(QualityOption { label: "Máxima disponible".into(), selector: "bestvideo+bestaudio/best".into() });
    }
    out
}

fn best_audio(formats: &[Value]) -> (String, bool) {
    let mut best: Option<((u8, i64, i64), String, bool)> = None;
    for f in formats {
        if f["acodec"].as_str().unwrap_or("none") == "none" || f["vcodec"].as_str().unwrap_or("none") != "none" {
            continue;
        }
        let (name, rank, lossless) = audio_codec_info(f["acodec"].as_str().unwrap_or(""), f["ext"].as_str().unwrap_or(""));
        let abr = f["abr"].as_f64().or(f["tbr"].as_f64()).unwrap_or(0.0);
        let key = (rank, abr as i64, f["asr"].as_i64().unwrap_or(0));
        if best.as_ref().map_or(true, |b| key > b.0) {
            let desc = if abr > 0.0 { format!("{name} · {} kbps", abr.round() as u32) } else { name };
            best = Some((key, desc, lossless));
        }
    }
    best.map(|b| (b.1, b.2)).unwrap_or_else(|| ("Mejor audio disponible".into(), false))
}

pub fn parse_info(data: &Value) -> MediaInfo {
    let mut info = MediaInfo::default();
    let item: Value;
    if data["_type"] == "playlist" {
        info.is_playlist = true;
        let entries = data["entries"].as_array().cloned().unwrap_or_default();
        info.playlist_count = data["playlist_count"].as_u64().unwrap_or(entries.len() as u64);
        info.title = s(data, "title");
        item = entries
            .iter()
            .find(|e| !e.is_null() && e["formats"].as_array().is_some_and(|f| !f.is_empty()))
            .or_else(|| entries.iter().find(|e| !e.is_null()))
            .cloned()
            .unwrap_or(Value::Null);
    } else {
        info.title = s(data, "title");
        item = data.clone();
    }
    info.uploader = [s(&item, "uploader"), s(&item, "channel"), s(data, "uploader")]
        .into_iter()
        .find(|x| !x.is_empty())
        .unwrap_or_default();
    info.duration = item["duration"].as_f64().unwrap_or(0.0) as u64;
    info.thumbnail = [s(&item, "thumbnail"), s(data, "thumbnail")].into_iter().find(|x| !x.is_empty()).unwrap_or_default();
    if info.title.is_empty() {
        info.title = s(&item, "title");
    }
    let formats = item["formats"].as_array().cloned().unwrap_or_default();
    info.video_options = video_options(&formats);
    let (ab, lossless) = best_audio(&formats);
    info.audio_best = ab;
    info.audio_lossless = lossless;
    info
}

static ANSI_RE: LazyLock<Regex> = LazyLock::new(|| Regex::new(r"\x1b\[[0-9;]*[A-Za-z]").unwrap());

fn classify_error(text: &str) -> String {
    let low = text.to_lowercase();
    let table = [
        ("unsupported url", "URL no compatible con yt-dlp."),
        ("private video", "El vídeo es privado."),
        ("video unavailable", "El vídeo no está disponible."),
        ("sign in to confirm", "YouTube pide iniciar sesión (anti-bot). Actualiza yt-dlp."),
        ("http error 403", "Acceso denegado (HTTP 403). Prueba a actualizar yt-dlp."),
        ("http error 429", "Demasiadas peticiones (HTTP 429). Espera unos minutos."),
        ("getaddrinfo failed", "Sin conexión a Internet."),
        ("ffmpeg not found", "ffmpeg no está disponible."),
        ("no video formats found", "Esta publicación o elemento no contiene vídeo (solo imagen)."),
        ("no video in this post", "Esta publicación no contiene vídeo (solo imagen)."),
        ("does not pass filter (format_id)", "Esta publicación o elemento no contiene vídeo (solo imagen)."),
        ("empty media response", "Instagram bloqueó la respuesta o requiere iniciar sesión."),
        ("redirected to the login page", "Instagram requiere iniciar sesión (límite anónimo alcanzado)."),
        ("login required", "Este contenido requiere iniciar sesión."),
        ("restricted video", "Vídeo restringido: requiere iniciar sesión."),
        ("geo", "Contenido no disponible en tu región."),
    ];
    for (k, msg) in table {
        if low.contains(k) {
            return msg.into();
        }
    }
    text.lines()
        .rev()
        .map(str::trim)
        .find(|l| l.get(..6).is_some_and(|p| p.eq_ignore_ascii_case("error:")))
        .or_else(|| text.lines().rev().map(str::trim).find(|l| !l.is_empty()))
        .map(|l| l.chars().take(300).collect())
        .unwrap_or_else(|| "Error desconocido.".into())
}

fn build_analyze_args(url: &str) -> Vec<String> {
    let u = url.trim();
    let mut args = vec![
        "-J".into(),
        "--no-warnings".into(),
        "--encoding".into(),
        "utf-8".into(),
    ];
    if let Some(idx) = instagram_img_index(u) {
        args.extend(["--playlist-items".into(), idx.to_string()]);
    } else if is_instagram_post(u) {
        args.extend([
            "--ignore-no-formats-error".into(),
            "--playlist-end".into(),
            "20".into(),
        ]);
    } else {
        args.extend(["--playlist-items".into(), "1".into()]);
    }
    args.push(u.to_string());
    args
}

pub async fn analyze(url: &str) -> Result<MediaInfo, String> {
    let ytdlp = find_tool("yt-dlp").ok_or("yt-dlp no está instalado.")?;
    let mut cmd = util::new_command(&ytdlp);
    cmd.args(build_analyze_args(url))
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    let out = tokio::time::timeout(Duration::from_secs(120), cmd.output())
        .await
        .map_err(|_| "Tiempo de espera agotado al analizar la URL.".to_string())?
        .map_err(|e| format!("No se pudo ejecutar yt-dlp: {e}"))?;
    if !out.status.success() {
        return Err(classify_error(&String::from_utf8_lossy(&out.stderr)));
    }
    let data: Value = serde_json::from_slice(&out.stdout).map_err(|_| "Respuesta de yt-dlp no válida.".to_string())?;
    let mut info = parse_info(&data);
    if is_instagram_post(url) {
        if data["_type"] == "playlist" {
            let video_count = data["entries"]
                .as_array()
                .map(|entries| {
                    entries
                        .iter()
                        .filter(|e| !e.is_null() && e["formats"].as_array().is_some_and(|f| !f.is_empty()))
                        .count()
                })
                .unwrap_or(0);
            if video_count == 0 {
                let msg = if instagram_img_index(url).is_some() {
                    "No se encontró un vídeo en el elemento indicado de Instagram."
                } else {
                    "Esta publicación de Instagram no contiene vídeo (solo imágenes)."
                };
                return Err(msg.into());
            }
            if instagram_img_index(url).is_some() || video_count == 1 {
                info.is_playlist = false;
                info.playlist_count = 0;
            } else {
                info.is_playlist = true;
                info.playlist_count = video_count as u64;
            }
        } else if !data["formats"].as_array().is_some_and(|f| !f.is_empty()) {
            return Err("Esta publicación de Instagram no contiene vídeo (solo imagen).".into());
        }
    }
    Ok(info)
}

// -------------------------------------------------------------------- descarga
#[derive(Deserialize, Clone)]
pub struct DownloadRequest {
    pub url: String,
    /// "Video" | "Audio"
    pub mode: String,
    pub audio_format: String,
    /// selector -f de yt-dlp ("" = máxima calidad)
    pub video_selector: String,
    pub out_dir: String,
    pub embed_thumbnail: bool,
}

#[derive(Serialize, Clone, Default)]
pub struct DownloadProgress {
    /// None = indeterminado
    pub percent: Option<f64>,
    pub speed: String,
    pub eta: String,
    pub phase: String,
    /// connecting | downloading | processing
    pub stage: String,
    pub item: String,
}

#[derive(Serialize, Clone)]
pub struct DownloadDone {
    pub ok: bool,
    pub cancelled: bool,
    pub error: Option<String>,
    pub path: Option<String>,
    pub out_dir: String,
}

fn build_ytdlp_cmd(r: &DownloadRequest, ffmpeg: &std::path::Path) -> Vec<String> {
    let url = r.url.trim();
    let template = if is_instagram_url(url) {
        "%(title)s [%(id)s].%(ext)s"
    } else {
        "%(title)s.%(ext)s"
    };
    let out = PathBuf::from(&r.out_dir).join(template);
    let mut c: Vec<String> = [
        "--newline", "--color", "never", "--encoding", "utf-8", "--retries", "10",
        "--fragment-retries", "10", "--concurrent-fragments", "4",
    ]
    .iter()
    .map(|s| s.to_string())
    .collect();
    if let Some(idx) = instagram_img_index(url) {
        c.extend(["--playlist-items".into(), idx.to_string()]);
    } else if is_instagram_post(url) {
        c.extend([
            "--ignore-no-formats-error".into(),
            "--match-filter".into(),
            "format_id".into(),
        ]);
    } else {
        c.push("--no-playlist".into());
    }
    c.extend([
        "--progress-template".into(),
        "download:[PROG]%(progress._percent_str)s|%(progress._speed_str)s|%(progress._eta_str)s".into(),
    ]);
    c.extend(["-o".into(), out.to_string_lossy().into_owned()]);
    c.extend(["--ffmpeg-location".into(), ffmpeg.to_string_lossy().into_owned()]);
    if r.mode == "Video" {
        let sel = if r.video_selector.trim().is_empty() { "bestvideo+bestaudio/best" } else { r.video_selector.trim() };
        c.extend(["-f", sel, "--merge-output-format", "mp4", "--embed-metadata", "--embed-chapters"].map(String::from));
        if r.embed_thumbnail {
            c.extend(["--embed-thumbnail", "--convert-thumbnails", "jpg"].map(String::from));
        }
    } else {
        let fmt = r.audio_format.to_lowercase();
        c.extend(["-f", "bestaudio/best", "-x", "--audio-format", &fmt].map(String::from));
        if fmt != "flac" && fmt != "wav" {
            c.extend(["--audio-quality", "0"].map(String::from));
        }
        c.push("--embed-metadata".into());
        if r.embed_thumbnail && matches!(fmt.as_str(), "mp3" | "m4a" | "flac") {
            c.extend(["--embed-thumbnail", "--convert-thumbnails", "jpg"].map(String::from));
        }
    }
    c.push(url.to_string());
    c
}

fn build_spotdl_cmd(r: &DownloadRequest, ffmpeg: &std::path::Path) -> Vec<String> {
    let fmt = r.audio_format.to_lowercase();
    let out = PathBuf::from(&r.out_dir).join("{artists} - {title}.{output-ext}");
    let mut c: Vec<String> = vec![
        "download".into(), r.url.clone(), "--simple-tui".into(),
        "--output".into(), out.to_string_lossy().into_owned(),
        "--format".into(), fmt.clone(),
    ];
    if matches!(fmt.as_str(), "mp3" | "m4a" | "opus") {
        c.extend(["--bitrate".into(), "320k".into()]);
    }
    c.extend(["--ffmpeg".into(), ffmpeg.to_string_lossy().into_owned()]);
    c
}

static PROG_RE: LazyLock<Regex> = LazyLock::new(|| Regex::new(r"\[PROG\]\s*([^|]*)\|([^|]*)\|(.*)").unwrap());
static ITEM_RE: LazyLock<Regex> = LazyLock::new(|| Regex::new(r"Downloading item (\d+) of (\d+)").unwrap());
static FOUND_RE: LazyLock<Regex> = LazyLock::new(|| Regex::new(r"(?i)Found\s+(\d+)\s+songs?").unwrap());
static DONE_RE: LazyLock<Regex> = LazyLock::new(|| Regex::new(r"(?i)^(?:Downloaded|Skipping)\b").unwrap());
static FILE_RES: LazyLock<Vec<Regex>> = LazyLock::new(|| {
    [
        r"^\[download\] Destination: (.+)$",
        r#"^\[Merger\] Merging formats into "(.+)""#,
        r"^\[ExtractAudio\] Destination: (.+)$",
        r"^\[download\] (.+) has already been downloaded",
    ]
    .iter()
    .map(|p| Regex::new(p).unwrap())
    .collect()
});
const SKIP_EXT: [&str; 11] = [".vtt", ".srt", ".ass", ".jpg", ".jpeg", ".png", ".webp", ".part", ".json", ".ytdl", ".description"];
const POST_PREFIXES: [&str; 9] = [
    "[Merger]", "[ExtractAudio]", "[VideoConvertor]", "[Metadata]", "[EmbedThumbnail]",
    "[EmbedSubtitle]", "[Fixup", "[ModifyChapters]", "[MoveFiles]",
];

fn clean_metric(v: &str) -> String {
    let t = v.trim();
    if matches!(t.to_uppercase().as_str(), "" | "N/A" | "NA" | "UNKNOWN" | "~" | "NONE") { String::new() } else { t.to_string() }
}

async fn pump<R: AsyncRead + Unpin>(mut r: R, tx: mpsc::UnboundedSender<String>) {
    let (mut buf, mut cur) = ([0u8; 4096], Vec::<u8>::new());
    loop {
        match r.read(&mut buf).await {
            Ok(0) | Err(_) => break,
            Ok(n) => {
                for &b in &buf[..n] {
                    if b == b'\n' || b == b'\r' {
                        if !cur.is_empty() {
                            let _ = tx.send(String::from_utf8_lossy(&cur).into_owned());
                            cur.clear();
                        }
                    } else {
                        cur.push(b);
                    }
                }
            }
        }
    }
    if !cur.is_empty() {
        let _ = tx.send(String::from_utf8_lossy(&cur).into_owned());
    }
}

fn emit_progress(app: &AppHandle, p: &DownloadProgress) {
    let _ = app.emit("download-progress", p.clone());
}

fn finish(app: &AppHandle, done: DownloadDone) {
    let st = app.state::<AppState>();
    *st.pid.lock().unwrap() = None;
    st.downloading.store(false, Ordering::SeqCst);
    let _ = app.emit("download-done", done);
}

pub async fn run(app: AppHandle, r: DownloadRequest) {
    let out_dir = r.out_dir.clone();
    let fail = |app: &AppHandle, msg: String| {
        util::log(app, "error", &msg);
        finish(app, DownloadDone { ok: false, cancelled: false, error: Some(msg), path: None, out_dir: out_dir.clone() });
    };
    let Some(engine) = detect_engine(&r.url) else { return fail(&app, "La URL no es válida.".into()) };
    if let Err(e) = std::fs::create_dir_all(&r.out_dir) {
        return fail(&app, format!("No se puede crear la carpeta de destino: {e}"));
    }
    let Some(ffmpeg) = find_tool("ffmpeg") else { return fail(&app, "ffmpeg no está disponible.".into()) };
    let Some(exe) = find_tool(engine) else { return fail(&app, format!("{engine} no está disponible.")) };
    let args = if engine == ENGINE_YTDLP { build_ytdlp_cmd(&r, &ffmpeg) } else { build_spotdl_cmd(&r, &ffmpeg) };
    util::log(&app, "cmd", &format!("{} {}", exe.display(), args.join(" ")));

    let mut cmd = util::new_command(&exe);
    cmd.args(&args).stdout(Stdio::piped()).stderr(Stdio::piped());
    let mut child = match cmd.spawn() {
        Ok(c) => c,
        Err(e) => return fail(&app, format!("No se pudo iniciar el proceso: {e}")),
    };
    *app.state::<AppState>().pid.lock().unwrap() = child.id();

    let mut prog = DownloadProgress { phase: "Conectando…".into(), stage: "connecting".into(), ..Default::default() };
    emit_progress(&app, &prog);

    let (tx, mut rx) = mpsc::unbounded_channel::<String>();
    tokio::spawn(pump(child.stdout.take().unwrap(), tx.clone()));
    tokio::spawn(pump(child.stderr.take().unwrap(), tx));

    let (mut tail, mut filepath) = (Vec::<String>::new(), String::new());
    let (mut total, mut done_n) = (0u32, 0u32);
    while let Some(raw) = rx.recv().await {
        let line = ANSI_RE.replace_all(&raw, "").trim().to_string();
        if line.is_empty() {
            continue;
        }
        if engine == ENGINE_YTDLP {
            if let Some(m) = PROG_RE.captures(&line) {
                let pct = m[1].trim().trim_start_matches('~').trim_end_matches('%').trim().parse::<f64>().ok();
                prog.percent = pct.map(|p| p.clamp(0.0, 100.0));
                prog.speed = clean_metric(&m[2]);
                prog.eta = clean_metric(&m[3]);
                prog.stage = "downloading".into();
                prog.phase = "Descargando…".into();
                emit_progress(&app, &prog);
                continue;
            }
            util::log(&app, "yt-dlp", &line);
            tail.push(line.clone());
            if let Some(m) = ITEM_RE.captures(&line) {
                prog.item = format!("{}/{}", &m[1], &m[2]);
            }
            for re in FILE_RES.iter() {
                if let Some(m) = re.captures(&line) {
                    let p = m[1].trim().to_string();
                    if !SKIP_EXT.iter().any(|e| p.to_lowercase().ends_with(e)) {
                        filepath = p;
                    }
                }
            }
            if POST_PREFIXES.iter().any(|p| line.starts_with(p)) {
                prog.stage = "processing".into();
                prog.phase = "Procesando con FFmpeg…".into();
                prog.percent = Some(100.0);
                prog.speed.clear();
                prog.eta.clear();
                emit_progress(&app, &prog);
            }
        } else {
            util::log(&app, "spotdl", &line);
            tail.push(line.clone());
            let low = line.to_lowercase();
            if let Some(m) = FOUND_RE.captures(&line) {
                total = m[1].parse().unwrap_or(0);
                prog.item = format!("0/{total}");
            }
            if DONE_RE.is_match(&line) {
                done_n += 1;
                prog.percent = (total > 0).then(|| (done_n as f64 / total as f64 * 100.0).min(100.0));
                prog.item = format!("{done_n}/{total}");
            }
            if low.contains("converting") || low.contains("ffmpeg") {
                prog.stage = "processing".into();
                prog.phase = "Procesando con FFmpeg…".into();
            } else if low.contains("processing query") || low.contains("searching") {
                prog.stage = "connecting".into();
                prog.phase = "Buscando coincidencia…".into();
            } else {
                prog.stage = "downloading".into();
                prog.phase = "Descargando…".into();
            }
            emit_progress(&app, &prog);
        }
        if tail.len() > 30 {
            tail.remove(0);
        }
    }

    let status = child.wait().await;
    let st = app.state::<AppState>();
    if st.cancelled.swap(false, Ordering::SeqCst) {
        util::log(&app, "app", "Descarga cancelada.");
        return finish(&app, DownloadDone { ok: false, cancelled: true, error: None, path: None, out_dir });
    }
    let ok = status.map(|s| s.success()).unwrap_or(false);
    let tail_txt = tail.join("\n");
    let spot_failed = engine == ENGINE_SPOTDL
        && done_n == 0
        && tail.iter().any(|t| t.to_lowercase().contains("error") || t.to_lowercase().contains("lookuperror"));
    let ytdlp_no_video = engine == ENGINE_YTDLP
        && ok
        && filepath.is_empty()
        && {
            let low = tail_txt.to_lowercase();
            low.contains("no video formats found")
                || low.contains("no video in this post")
                || low.contains("does not pass filter")
        };
    if !ok || spot_failed || ytdlp_no_video {
        return fail(&app, classify_error(&tail_txt));
    }
    util::log(&app, "app", "Descarga completada.");
    finish(
        &app,
        DownloadDone { ok: true, cancelled: false, error: None, path: (!filepath.is_empty()).then_some(filepath), out_dir },
    );
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;
    use std::path::Path;

    fn req(url: &str) -> DownloadRequest {
        DownloadRequest {
            url: url.into(),
            mode: "Video".into(),
            audio_format: "MP3".into(),
            video_selector: String::new(),
            out_dir: "out".into(),
            embed_thumbnail: true,
        }
    }

    #[test]
    fn test_instagram_url_helpers() {
        let carousel = "https://www.instagram.com/p/DWWTnQqDQ0d/?img_index=2&gwpx=MW8wMHFjeHV2aG16NQ==";
        assert!(is_instagram_url(carousel));
        assert!(is_instagram_post(carousel));
        assert_eq!(instagram_img_index(carousel), Some(2));

        let user_post = "https://instagram.com/trending.estudio/p/DWWTnQqDQ0d/?img_index=3#frag";
        assert!(is_instagram_url(user_post));
        assert!(is_instagram_post(user_post));
        assert_eq!(instagram_img_index(user_post), Some(3));

        let tv = "https://www.instagram.com/tv/BkfuX9UB-eK/";
        assert!(is_instagram_url(tv));
        assert!(is_instagram_post(tv));
        assert_eq!(instagram_img_index(tv), None);

        let reel = "https://www.instagram.com/reel/Chunk8-jurw/?img_index=0";
        assert!(is_instagram_url(reel));
        assert!(!is_instagram_post(reel));
        assert_eq!(instagram_img_index(reel), None);

        let spoofed = "https://evil-instagram.com/p/ABC/?img_index=2";
        assert!(!is_instagram_url(spoofed));
        assert!(!is_instagram_post(spoofed));
        assert_eq!(instagram_img_index(spoofed), None);
    }

    #[test]
    fn test_build_analyze_args() {
        let with_idx = build_analyze_args("https://www.instagram.com/p/DWWTnQqDQ0d/?img_index=2&gwpx=abc");
        assert!(with_idx.windows(2).any(|w| w == ["--playlist-items", "2"]));
        assert!(!with_idx.contains(&"--ignore-no-formats-error".to_string()));

        let post_no_idx = build_analyze_args("https://www.instagram.com/p/DWWTnQqDQ0d/");
        assert!(post_no_idx.contains(&"--ignore-no-formats-error".to_string()));
        assert!(post_no_idx.windows(2).any(|w| w == ["--playlist-end", "20"]));

        let yt = build_analyze_args("https://www.youtube.com/watch?v=123");
        assert!(yt.windows(2).any(|w| w == ["--playlist-items", "1"]));
        assert!(!yt.contains(&"--ignore-no-formats-error".to_string()));
    }

    #[test]
    fn test_build_ytdlp_cmd_instagram_and_youtube() {
        let ff = Path::new("ffmpeg");

        let ig_idx = build_ytdlp_cmd(&req("https://www.instagram.com/p/DWWTnQqDQ0d/?img_index=2&gwpx=abc"), ff);
        assert!(ig_idx.windows(2).any(|w| w == ["--playlist-items", "2"]));
        assert!(!ig_idx.contains(&"--no-playlist".to_string()));
        let o_pos = ig_idx.iter().position(|x| x == "-o").unwrap();
        assert!(ig_idx[o_pos + 1].ends_with("%(title)s [%(id)s].%(ext)s"));

        let ig_post = build_ytdlp_cmd(&req("https://www.instagram.com/p/DWWTnQqDQ0d/"), ff);
        assert!(ig_post.contains(&"--ignore-no-formats-error".to_string()));
        assert!(ig_post.windows(2).any(|w| w == ["--match-filter", "format_id"]));
        assert!(!ig_post.contains(&"--no-playlist".to_string()));

        let ig_reel = build_ytdlp_cmd(&req("https://www.instagram.com/reel/Chunk8-jurw/"), ff);
        assert!(ig_reel.contains(&"--no-playlist".to_string()));
        let o_reel = ig_reel.iter().position(|x| x == "-o").unwrap();
        assert!(ig_reel[o_reel + 1].ends_with("%(title)s [%(id)s].%(ext)s"));

        let yt = build_ytdlp_cmd(&req("https://www.youtube.com/watch?v=123"), ff);
        assert!(yt.contains(&"--no-playlist".to_string()));
        let o_yt = yt.iter().position(|x| x == "-o").unwrap();
        assert!(yt[o_yt + 1].ends_with("%(title)s.%(ext)s"));
    }

    #[test]
    fn test_parse_info_skips_photo_entries() {
        let data = json!({
            "_type": "playlist",
            "title": "Post by trending.estudio",
            "entries": [
                {"id": "photo1", "title": "Photo 1", "formats": []},
                {
                    "id": "vid2",
                    "title": "Video 2",
                    "uploader": "trending.estudio",
                    "thumbnail": "https://cdn.example/v2.jpg",
                    "formats": [{"vcodec": "avc1.64", "acodec": "mp4a.40", "height": 1080, "fps": 30.0, "tbr": 2000.0}]
                }
            ]
        });
        let info = parse_info(&data);
        assert_eq!(info.thumbnail, "https://cdn.example/v2.jpg");
        assert!(info.video_options[0].label.starts_with("1080p"));
    }

    #[test]
    fn test_classify_error_instagram_and_error_priority() {
        let log = "\
[download] Downloading item 5 of 5\n\
ERROR: [Instagram] DWWTjfyDXwF: No video formats found!; please report this issue\n\
[download] Finished downloading playlist: Post by trending.estudio";
        assert_eq!(
            classify_error(log),
            "Esta publicación o elemento no contiene vídeo (solo imagen)."
        );

        let generic_with_error = "\
[download] Downloading item 1 of 1\n\
ERROR: algo salió mal con el servidor\n\
[download] Finished downloading playlist: Post";
        assert_eq!(classify_error(generic_with_error), "ERROR: algo salió mal con el servidor");

        let multibyte_short = "áé\nERROR: fallo";
        assert_eq!(classify_error(multibyte_short), "ERROR: fallo");

        assert_eq!(
            classify_error("ERROR: [Instagram] empty media response"),
            "Instagram bloqueó la respuesta o requiere iniciar sesión."
        );
    }
}

