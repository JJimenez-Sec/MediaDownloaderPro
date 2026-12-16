//! Análisis de archivos locales (ffprobe) y conversión de vídeo/audio (ffmpeg).
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::path::{Path, PathBuf};
use std::process::Stdio;
use std::sync::atomic::Ordering;
use std::time::{Duration, Instant};
use tauri::{AppHandle, Emitter, Manager};
use tokio::io::{AsyncRead, AsyncReadExt};
use tokio::sync::mpsc;

use crate::deps::find_tool;
use crate::util::{self, AppState};

#[derive(Serialize, Clone, Default)]
pub struct MediaFileInfo {
    pub path: String,
    pub name: String,
    pub size: u64,
    pub duration: Option<f64>,
    pub video_codec: String,
    pub audio_codec: String,
    pub width: Option<u32>,
    pub height: Option<u32>,
    pub has_video: bool,
    pub has_audio: bool,
}

#[derive(Deserialize, Clone)]
pub struct ConvertRequest {
    pub input_path: String,
    pub out_dir: String,
    /// "Video" | "Audio"
    pub mode: String,
    pub format: String,
    /// "high" | "medium" | "low" | "copy"
    pub video_quality: String,
    /// "" | "1080" | "720" | "480"
    pub video_resolution: String,
    /// "320k" | "192k" | "128k"
    pub audio_bitrate: String,
}

#[derive(Serialize, Clone, Default)]
pub struct ConvertProgress {
    pub percent: Option<f64>,
    pub speed: String,
    pub eta: String,
    pub phase: String,
}

#[derive(Serialize, Clone)]
pub struct ConvertDone {
    pub ok: bool,
    pub cancelled: bool,
    pub error: Option<String>,
    pub path: Option<String>,
    pub out_dir: String,
}

pub fn parse_hms_secs(s: &str) -> Option<f64> {
    let t = s.trim();
    if t.is_empty() || t.eq_ignore_ascii_case("N/A") || t.starts_with('-') {
        return None;
    }
    let parts: Vec<&str> = t.split(':').collect();
    if parts.len() != 3 {
        return None;
    }
    let h: f64 = parts[0].parse().ok()?;
    let m: f64 = parts[1].parse().ok()?;
    let sec: f64 = parts[2].parse().ok()?;
    if !h.is_finite() || !m.is_finite() || !sec.is_finite() || h < 0.0 || m < 0.0 || sec < 0.0 {
        return None;
    }
    Some(h * 3600.0 + m * 60.0 + sec)
}

pub fn parse_ffmpeg_duration(line: &str) -> Option<f64> {
    let idx = line.find("Duration:")?;
    let rest = line[idx + "Duration:".len()..].trim_start();
    let token = rest.split([',', ' ']).next()?;
    parse_hms_secs(token)
}

pub fn format_eta(secs: f64) -> String {
    if !secs.is_finite() || secs <= 0.0 {
        return String::new();
    }
    let total = secs.round() as u64;
    if total == 0 {
        return String::new();
    }
    let m = total / 60;
    let s = total % 60;
    if m >= 60 {
        let h = m / 60;
        let rm = m % 60;
        format!("{h}h {rm}m")
    } else if m > 0 {
        format!("{m}m {s}s")
    } else {
        format!("{s}s")
    }
}

pub fn resolve_output_path(input: &Path, out_dir: &str, ext: &str) -> PathBuf {
    let dir = if out_dir.trim().is_empty() {
        input
            .parent()
            .filter(|p| !p.as_os_str().is_empty())
            .map(Path::to_path_buf)
            .unwrap_or_else(|| PathBuf::from("."))
    } else {
        PathBuf::from(out_dir.trim())
    };
    let stem = input
        .file_stem()
        .and_then(|s| s.to_str())
        .filter(|s| !s.is_empty())
        .unwrap_or("output");
    let ext = ext.trim().trim_start_matches('.').to_lowercase();
    let candidate = dir.join(format!("{stem}.{ext}"));
    if candidate != input && !candidate.exists() {
        return candidate;
    }
    let first_alt = dir.join(format!("{stem}_convertido.{ext}"));
    if first_alt != input && !first_alt.exists() {
        return first_alt;
    }
    let mut n = 2u32;
    loop {
        let alt = dir.join(format!("{stem}_convertido_{n}.{ext}"));
        if alt != input && !alt.exists() {
            return alt;
        }
        n += 1;
    }
}

pub fn build_ffmpeg_args(r: &ConvertRequest, output: &Path) -> Result<Vec<String>, String> {
    let mut args = vec![
        "-hide_banner".into(),
        "-y".into(),
        "-i".into(),
        r.input_path.clone(),
        "-progress".into(),
        "pipe:1".into(),
        "-nostats".into(),
    ];

    let fmt = r.format.trim().to_lowercase();
    let abr = match r.audio_bitrate.trim().to_lowercase().as_str() {
        "320k" => "320k",
        "128k" => "128k",
        _ => "192k",
    };

    if r.mode == "Video" {
        if !matches!(fmt.as_str(), "mp4" | "mkv" | "webm" | "mov" | "avi" | "gif") {
            return Err(format!("Formato de vídeo no soportado: {}", r.format));
        }
        if r.video_quality == "copy" && matches!(fmt.as_str(), "mp4" | "mkv" | "mov") {
            args.extend(["-c".into(), "copy".into()]);
            if matches!(fmt.as_str(), "mp4" | "mov") {
                args.extend(["-movflags".into(), "+faststart".into()]);
            }
        } else if fmt == "gif" {
            let (fps, max_w) = match r.video_quality.as_str() {
                "low" => (10, 420),
                "medium" => (12, 540),
                _ => (15, 720),
            };
            let vf = format!(
                "fps={fps},scale='min({max_w},iw)':-1:flags=lanczos,split[s0][s1];[s0]palettegen[p];[s1][p]paletteuse"
            );
            args.extend(["-an".into(), "-vf".into(), vf, "-loop".into(), "0".into()]);
        } else {
            let vf = match r.video_resolution.trim() {
                "1080" | "720" | "480" => format!("scale=-2:'min({},ih)'", r.video_resolution.trim()),
                _ => "scale=trunc(iw/2)*2:trunc(ih/2)*2".to_string(),
            };
            if fmt == "webm" {
                let crf = match r.video_quality.as_str() {
                    "low" => "36",
                    "medium" => "31",
                    _ => "24",
                };
                args.extend(
                    ["-vf", &vf, "-c:v", "libvpx-vp9", "-crf", crf, "-b:v", "0", "-row-mt", "1", "-c:a", "libopus", "-b:a", abr]
                        .map(String::from),
                );
            } else if fmt == "avi" {
                let (crf, preset) = match r.video_quality.as_str() {
                    "low" => ("28", "fast"),
                    "medium" => ("23", "medium"),
                    _ => ("18", "medium"),
                };
                args.extend(
                    ["-vf", &vf, "-c:v", "libx264", "-preset", preset, "-crf", crf, "-pix_fmt", "yuv420p", "-c:a", "libmp3lame", "-b:a", abr]
                        .map(String::from),
                );
            } else {
                let (crf, preset) = match r.video_quality.as_str() {
                    "low" => ("28", "fast"),
                    "medium" => ("23", "medium"),
                    _ => ("18", "medium"),
                };
                args.extend(
                    ["-vf", &vf, "-c:v", "libx264", "-preset", preset, "-crf", crf, "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", abr]
                        .map(String::from),
                );
                if matches!(fmt.as_str(), "mp4" | "mov") {
                    args.extend(["-movflags".into(), "+faststart".into()]);
                }
            }
        }
    } else if r.mode == "Audio" {
        args.push("-vn".into());
        match fmt.as_str() {
            "mp3" => args.extend(["-c:a", "libmp3lame", "-b:a", abr].map(String::from)),
            "wav" => args.extend(["-c:a", "pcm_s16le"].map(String::from)),
            "flac" => args.extend(["-c:a", "flac"].map(String::from)),
            "m4a" => args.extend(["-c:a", "aac", "-b:a", abr].map(String::from)),
            "opus" => args.extend(["-c:a", "libopus", "-b:a", abr].map(String::from)),
            "ogg" => args.extend(["-c:a", "libvorbis", "-b:a", abr].map(String::from)),
            _ => return Err(format!("Formato de audio no soportado: {}", r.format)),
        }
    } else {
        return Err(format!("Modo de conversión no válido: {}", r.mode));
    }

    args.push(output.to_string_lossy().into_owned());
    Ok(args)
}

pub fn classify_ffmpeg_error(text: &str) -> String {
    let low = text.to_lowercase();
    let table = [
        ("invalid data found", "El archivo de entrada no es válido o está dañado."),
        ("no such file", "No se encontró el archivo de entrada."),
        ("permission denied", "Sin permisos para leer o escribir en la carpeta."),
        ("matches no streams", "El archivo no contiene pistas compatibles para este formato."),
        ("does not contain any stream", "El archivo no contiene pistas compatibles para este formato."),
        ("unknown encoder", "Tu versión de ffmpeg no incluye el códec necesario."),
        ("could not write header", "El formato elegido no es compatible con las pistas del archivo (prueba sin «Copia directa»)."),
        ("codec not currently supported in container", "El formato elegido no es compatible con las pistas del archivo (prueba sin «Copia directa»)."),
        ("no space left", "No queda espacio suficiente en el disco."),
    ];
    for (k, msg) in table {
        if low.contains(k) {
            return msg.into();
        }
    }
    text.lines()
        .rev()
        .map(str::trim)
        .find(|l| !l.is_empty())
        .map(|l| l.chars().take(300).collect())
        .unwrap_or_else(|| "Error desconocido al convertir el archivo.".into())
}

pub async fn probe(path: &str) -> Result<MediaFileInfo, String> {
    let p = Path::new(path);
    let meta = std::fs::metadata(p).map_err(|e| format!("No se puede leer el archivo: {e}"))?;
    if !meta.is_file() {
        return Err("La ruta seleccionada no es un archivo.".into());
    }
    let name = p
        .file_name()
        .and_then(|n| n.to_str())
        .unwrap_or("archivo")
        .to_string();
    let mut info = MediaFileInfo {
        path: path.to_string(),
        name,
        size: meta.len(),
        ..Default::default()
    };

    let Some(ffprobe) = find_tool("ffprobe") else {
        return Ok(info);
    };
    let mut cmd = util::new_command(&ffprobe);
    cmd.args(["-v", "quiet", "-print_format", "json", "-show_format", "-show_streams", path])
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    let Ok(Ok(out)) = tokio::time::timeout(Duration::from_secs(15), cmd.output()).await else {
        return Ok(info);
    };
    if !out.status.success() {
        return Ok(info);
    }
    let Ok(json) = serde_json::from_slice::<Value>(&out.stdout) else {
        return Ok(info);
    };

    info.duration = json["format"]["duration"]
        .as_str()
        .and_then(|s| s.parse::<f64>().ok())
        .or_else(|| json["format"]["duration"].as_f64())
        .filter(|d| d.is_finite() && *d > 0.0);

    if let Some(streams) = json["streams"].as_array() {
        for st in streams {
            match st["codec_type"].as_str() {
                Some("video") if !info.has_video => {
                    info.has_video = true;
                    info.video_codec = st["codec_name"].as_str().unwrap_or("").to_uppercase();
                    info.width = st["width"].as_u64().map(|w| w as u32);
                    info.height = st["height"].as_u64().map(|h| h as u32);
                }
                Some("audio") if !info.has_audio => {
                    info.has_audio = true;
                    info.audio_codec = st["codec_name"].as_str().unwrap_or("").to_uppercase();
                }
                _ => {}
            }
        }
    }
    Ok(info)
}

enum PipeLine {
    Out(String),
    Err(String),
}

async fn pump_tagged<R: AsyncRead + Unpin>(
    mut r: R,
    tx: mpsc::UnboundedSender<PipeLine>,
    is_err: bool,
) {
    let (mut buf, mut cur) = ([0u8; 4096], Vec::<u8>::new());
    loop {
        match r.read(&mut buf).await {
            Ok(0) | Err(_) => break,
            Ok(n) => {
                for &b in &buf[..n] {
                    if b == b'\n' || b == b'\r' {
                        if !cur.is_empty() {
                            let s = String::from_utf8_lossy(&cur).into_owned();
                            let _ = tx.send(if is_err { PipeLine::Err(s) } else { PipeLine::Out(s) });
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
        let s = String::from_utf8_lossy(&cur).into_owned();
        let _ = tx.send(if is_err { PipeLine::Err(s) } else { PipeLine::Out(s) });
    }
}

fn finish(app: &AppHandle, done: ConvertDone) {
    let st = app.state::<AppState>();
    *st.convert_pid.lock().unwrap() = None;
    st.converting.store(false, Ordering::SeqCst);
    let _ = app.emit("convert-done", done);
}

pub async fn run(app: AppHandle, r: ConvertRequest) {
    let input_path = PathBuf::from(&r.input_path);
    let fallback_dir = if r.out_dir.trim().is_empty() {
        input_path
            .parent()
            .map(|p| p.to_string_lossy().into_owned())
            .unwrap_or_default()
    } else {
        r.out_dir.trim().to_string()
    };
    let fail = |app: &AppHandle, msg: String, dir: String| {
        util::log(app, "error", &msg);
        finish(app, ConvertDone { ok: false, cancelled: false, error: Some(msg), path: None, out_dir: dir });
    };

    if !input_path.is_file() {
        return fail(&app, "No se encontró el archivo de entrada.".into(), fallback_dir);
    }
    let Some(ffmpeg) = find_tool("ffmpeg") else {
        return fail(&app, "ffmpeg no está instalado.".into(), fallback_dir);
    };

    let output = resolve_output_path(&input_path, &r.out_dir, &r.format);
    let out_dir = output
        .parent()
        .map(|p| p.to_string_lossy().into_owned())
        .unwrap_or(fallback_dir);
    if let Err(e) = std::fs::create_dir_all(&out_dir) {
        return fail(&app, format!("No se puede crear la carpeta de destino: {e}"), out_dir);
    }

    let args = match build_ffmpeg_args(&r, &output) {
        Ok(a) => a,
        Err(e) => return fail(&app, e, out_dir),
    };

    let mut duration = probe(&r.input_path).await.ok().and_then(|m| m.duration);
    util::log(&app, "cmd", &format!("{} {}", ffmpeg.display(), args.join(" ")));

    let mut cmd = util::new_command(&ffmpeg);
    cmd.args(&args).stdout(Stdio::piped()).stderr(Stdio::piped());
    let mut child = match cmd.spawn() {
        Ok(c) => c,
        Err(e) => return fail(&app, format!("No se pudo iniciar ffmpeg: {e}"), out_dir),
    };
    *app.state::<AppState>().convert_pid.lock().unwrap() = child.id();

    let mut prog = ConvertProgress {
        percent: None,
        speed: String::new(),
        eta: String::new(),
        phase: "Iniciando conversión…".into(),
    };
    let _ = app.emit("convert-progress", prog.clone());

    let (tx, mut rx) = mpsc::unbounded_channel::<PipeLine>();
    tokio::spawn(pump_tagged(child.stdout.take().unwrap(), tx.clone(), false));
    tokio::spawn(pump_tagged(child.stderr.take().unwrap(), tx, true));

    let mut tail = Vec::<String>::new();
    let mut cur_secs: Option<f64> = None;
    let mut cur_speed = String::new();
    let mut last_emit = Instant::now();

    while let Some(msg) = rx.recv().await {
        match msg {
            PipeLine::Err(line) => {
                let line = line.trim().to_string();
                if line.is_empty() {
                    continue;
                }
                if duration.is_none() {
                    if let Some(d) = parse_ffmpeg_duration(&line) {
                        duration = Some(d);
                    }
                }
                util::log(&app, "ffmpeg", &line);
                tail.push(line);
                if tail.len() > 30 {
                    tail.remove(0);
                }
            }
            PipeLine::Out(line) => {
                let Some((k, v)) = line.split_once('=') else { continue };
                let (k, v) = (k.trim(), v.trim());
                match k {
                    "out_time" => {
                        if let Some(t) = parse_hms_secs(v) {
                            cur_secs = Some(t);
                        }
                    }
                    "out_time_us" => {
                        if cur_secs.is_none() {
                            if let Ok(us) = v.parse::<i64>() {
                                if us >= 0 {
                                    cur_secs = Some(us as f64 / 1_000_000.0);
                                }
                            }
                        }
                    }
                    "speed" => {
                        cur_speed = if v.is_empty() || v.eq_ignore_ascii_case("N/A") {
                            String::new()
                        } else {
                            v.to_string()
                        };
                    }
                    "progress" => {
                        let is_end = v == "end";
                        if is_end || last_emit.elapsed() >= Duration::from_millis(80) {
                            last_emit = Instant::now();
                            prog.phase = if is_end { "Finalizando…".into() } else { "Convirtiendo…".into() };
                            prog.speed = cur_speed.clone();
                            prog.percent = if is_end {
                                Some(100.0)
                            } else {
                                duration.and_then(|d| {
                                    (d > 0.0).then(|| cur_secs.map(|c| (c / d * 100.0).clamp(0.0, 99.9))).flatten()
                                })
                            };
                            prog.eta = if is_end {
                                String::new()
                            } else if let (Some(d), Some(c)) = (duration, cur_secs) {
                                let mult = cur_speed
                                    .trim_end_matches('x')
                                    .parse::<f64>()
                                    .ok()
                                    .filter(|&x| x > 0.05)
                                    .unwrap_or(1.0);
                                format_eta((d - c).max(0.0) / mult)
                            } else {
                                String::new()
                            };
                            let _ = app.emit("convert-progress", prog.clone());
                        }
                    }
                    _ => {}
                }
            }
        }
    }

    let status = child.wait().await;
    let st = app.state::<AppState>();
    if st.convert_cancelled.swap(false, Ordering::SeqCst) {
        if output != input_path {
            let _ = std::fs::remove_file(&output);
        }
        util::log(&app, "app", "Conversión cancelada.");
        return finish(&app, ConvertDone { ok: false, cancelled: true, error: None, path: None, out_dir });
    }
    let ok = status.map(|s| s.success()).unwrap_or(false);
    if !ok {
        if output != input_path {
            let _ = std::fs::remove_file(&output);
        }
        return fail(&app, classify_ffmpeg_error(&tail.join("\n")), out_dir);
    }

    util::log(&app, "app", "Conversión completada.");
    finish(
        &app,
        ConvertDone {
            ok: true,
            cancelled: false,
            error: None,
            path: Some(output.to_string_lossy().into_owned()),
            out_dir,
        },
    );
}

#[cfg(test)]
mod tests {
    use super::*;

    fn req(mode: &str, format: &str) -> ConvertRequest {
        ConvertRequest {
            input_path: "/tmp/video.mp4".into(),
            out_dir: "/tmp/out".into(),
            mode: mode.into(),
            format: format.into(),
            video_quality: "high".into(),
            video_resolution: String::new(),
            audio_bitrate: "192k".into(),
        }
    }

    #[test]
    fn test_time_and_eta_parsing() {
        assert_eq!(parse_hms_secs("00:01:30.500000"), Some(90.5));
        assert_eq!(parse_hms_secs("N/A"), None);
        assert_eq!(parse_hms_secs("-00:00:01.00"), None);
        assert_eq!(
            parse_ffmpeg_duration("  Duration: 00:02:15.25, start: 0.000000, bitrate: 1200 kb/s"),
            Some(135.25)
        );
        assert_eq!(format_eta(45.2), "45s");
        assert_eq!(format_eta(125.0), "2m 5s");
        assert_eq!(format_eta(0.0), "");
    }

    #[test]
    fn test_resolve_output_path_avoids_overwrite() {
        let inp = Path::new("/nonexistent_dir_xyz/clip.mp4");
        assert_eq!(
            resolve_output_path(inp, "", "mp4"),
            PathBuf::from("/nonexistent_dir_xyz/clip_convertido.mp4")
        );
        assert_eq!(
            resolve_output_path(inp, "", "mkv"),
            PathBuf::from("/nonexistent_dir_xyz/clip.mkv")
        );
        assert_eq!(
            resolve_output_path(inp, "/nonexistent_out_xyz", "mp3"),
            PathBuf::from("/nonexistent_out_xyz/clip.mp3")
        );
    }

    #[test]
    fn test_build_ffmpeg_args_video_and_audio() {
        let out = Path::new("/tmp/out/video.mp4");
        let mut r = req("Video", "MP4");
        let args = build_ffmpeg_args(&r, out).unwrap();
        assert!(args.windows(2).any(|w| w == ["-c:v", "libx264"]));
        assert!(args.windows(2).any(|w| w == ["-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2"]));
        assert!(args.windows(2).any(|w| w == ["-movflags", "+faststart"]));

        r.video_resolution = "720".into();
        let args_720 = build_ffmpeg_args(&r, out).unwrap();
        assert!(args_720.windows(2).any(|w| w == ["-vf", "scale=-2:'min(720,ih)'"]));

        r.video_quality = "copy".into();
        let args_copy = build_ffmpeg_args(&r, out).unwrap();
        assert!(args_copy.windows(2).any(|w| w == ["-c", "copy"]));
        assert!(!args_copy.contains(&"-vf".to_string()));

        r.format = "WEBM".into();
        r.video_quality = "medium".into();
        r.video_resolution = String::new();
        let args_webm = build_ffmpeg_args(&r, Path::new("/tmp/out/video.webm")).unwrap();
        assert!(args_webm.windows(2).any(|w| w == ["-c:v", "libvpx-vp9"]));
        assert!(args_webm.windows(2).any(|w| w == ["-c:a", "libopus"]));

        r.format = "GIF".into();
        r.video_quality = "low".into();
        let args_gif = build_ffmpeg_args(&r, Path::new("/tmp/out/video.gif")).unwrap();
        assert!(args_gif.contains(&"-an".to_string()));
        assert!(args_gif.iter().any(|a| a.contains("paletteuse")));

        let mut a = req("Audio", "MP3");
        a.audio_bitrate = "320k".into();
        let args_mp3 = build_ffmpeg_args(&a, Path::new("/tmp/out/video.mp3")).unwrap();
        assert!(args_mp3.contains(&"-vn".to_string()));
        assert!(args_mp3.windows(2).any(|w| w == ["-c:a", "libmp3lame"]));
        assert!(args_mp3.windows(2).any(|w| w == ["-b:a", "320k"]));

        a.format = "FLAC".into();
        let args_flac = build_ffmpeg_args(&a, Path::new("/tmp/out/video.flac")).unwrap();
        assert!(args_flac.windows(2).any(|w| w == ["-c:a", "flac"]));

        a.format = "INVALID".into();
        assert!(build_ffmpeg_args(&a, out).is_err());
    }

    #[test]
    fn test_classify_ffmpeg_error() {
        assert!(classify_ffmpeg_error("Invalid data found when processing input").contains("dañado"));
        assert!(classify_ffmpeg_error("Output file #0 does not contain any stream").contains("pistas compatibles"));
        assert_eq!(classify_ffmpeg_error("línea 1\náéíóú fallo"), "áéíóú fallo");
    }
}
