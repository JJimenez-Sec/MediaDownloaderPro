//! Detección e instalación automática de yt-dlp, ffmpeg y spotdl (sin Python ni pip).
use futures_util::StreamExt;
use serde::Serialize;
use std::path::{Path, PathBuf};
use std::time::{Duration, Instant};
use tauri::{AppHandle, Emitter};
use tokio::io::AsyncWriteExt;

use crate::{paths, util};

pub const TOOLS: [&str; 3] = ["yt-dlp", "ffmpeg", "spotdl"];

#[cfg(windows)]
const YTDLP_URL: &str = "https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe";
#[cfg(target_os = "macos")]
const YTDLP_URL: &str = "https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp_macos";
#[cfg(all(unix, not(target_os = "macos")))]
const YTDLP_URL: &str = "https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp_linux";

#[cfg(windows)]
const FFMPEG_ZIPS: [(&str, &str); 1] = [(
    "ffmpeg",
    "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip",
)];
// macOS: builds estáticos, un zip por binario
#[cfg(all(target_os = "macos", target_arch = "aarch64"))]
const FFMPEG_ZIPS: [(&str, &str); 2] = [
    ("ffmpeg", "https://ffmpeg.martin-riedl.de/redirect/latest/macos/arm64/release/ffmpeg.zip"),
    ("ffprobe", "https://ffmpeg.martin-riedl.de/redirect/latest/macos/arm64/release/ffprobe.zip"),
];
#[cfg(all(target_os = "macos", not(target_arch = "aarch64")))]
const FFMPEG_ZIPS: [(&str, &str); 2] = [
    ("ffmpeg", "https://ffmpeg.martin-riedl.de/redirect/latest/macos/amd64/release/ffmpeg.zip"),
    ("ffprobe", "https://ffmpeg.martin-riedl.de/redirect/latest/macos/amd64/release/ffprobe.zip"),
];
#[cfg(all(unix, not(target_os = "macos")))]
const FFMPEG_ZIPS: [(&str, &str); 0] = [];
const SPOTDL_API: &str = "https://api.github.com/repos/spotDL/spotify-downloader/releases/latest";
const SPOTDL_WEB: &str = "https://github.com/spotDL/spotify-downloader/releases/latest";
const UA: &str = "MediaDownloaderPro/3.0 (+https://github.com/JJimenez-Sec/MediaDownloaderPro)";

#[derive(Serialize, Clone)]
pub struct ToolStatus {
    pub name: String,
    pub installed: bool,
    pub path: Option<String>,
}

#[derive(Serialize, Clone)]
pub struct DepsProgress {
    pub tool: String,
    /// Progreso de la herramienta actual (None = indeterminado)
    pub percent: Option<f64>,
    /// Progreso global de la instalación 0..100
    pub overall: f64,
    pub downloaded: u64,
    pub total: u64,
    pub speed: f64,
    pub eta: Option<u64>,
    pub phase: String,
}

fn exe_name(tool: &str) -> String {
    if cfg!(windows) { format!("{tool}.exe") } else { tool.to_string() }
}

/// Marca el binario como ejecutable (no-op en Windows).
fn make_executable(_p: &Path) {
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        let _ = std::fs::set_permissions(_p, std::fs::Permissions::from_mode(0o755));
    }
}

/// Busca la herramienta en bin/ de la app y, si no, en el PATH del sistema.
pub fn find_tool(tool: &str) -> Option<PathBuf> {
    let local = paths::bin_dir().join(exe_name(tool));
    if local.is_file() {
        return Some(local);
    }
    let path = util::env_path();
    std::env::split_paths(&path)
        .map(|d| d.join(exe_name(tool)))
        .find(|p| p.is_file())
}

pub fn status() -> Vec<ToolStatus> {
    TOOLS
        .iter()
        .map(|t| {
            let p = find_tool(t);
            ToolStatus {
                name: (*t).to_string(),
                installed: p.is_some(),
                path: p.map(|p| p.to_string_lossy().into_owned()),
            }
        })
        .collect()
}

fn client() -> Result<reqwest::Client, String> {
    reqwest::Client::builder()
        .user_agent(UA)
        .connect_timeout(Duration::from_secs(20))
        .build()
        .map_err(|e| e.to_string())
}

struct Reporter<'a> {
    app: &'a AppHandle,
    tool: &'a str,
    index: usize,
    count: usize,
}

impl Reporter<'_> {
    fn emit(&self, percent: Option<f64>, downloaded: u64, total: u64, speed: f64, phase: &str) {
        let eta = if speed > 1.0 && total > downloaded {
            Some(((total - downloaded) as f64 / speed) as u64)
        } else {
            None
        };
        let step = percent.unwrap_or(0.0) / 100.0;
        let overall = ((self.index as f64 + step) / self.count as f64 * 100.0).clamp(0.0, 100.0);
        let _ = self.app.emit(
            "deps-progress",
            DepsProgress {
                tool: self.tool.to_string(),
                percent,
                overall,
                downloaded,
                total,
                speed,
                eta,
                phase: phase.to_string(),
            },
        );
    }
}

/// Descarga en streaming por chunks, con porcentaje real (Content-Length), velocidad y ETA.
async fn download_file(
    client: &reqwest::Client,
    url: &str,
    dest: &Path,
    rep: &Reporter<'_>,
) -> Result<(), String> {
    let resp = client
        .get(url)
        .send()
        .await
        .and_then(|r| r.error_for_status())
        .map_err(|e| format!("No se pudo descargar {}: {e}", rep.tool))?;
    let total = resp.content_length().unwrap_or(0);
    let part = dest.with_extension("part");
    let mut file = tokio::fs::File::create(&part).await.map_err(|e| e.to_string())?;
    let mut stream = resp.bytes_stream();
    let (mut done, mut last_emit, started) = (0u64, Instant::now(), Instant::now());
    let phase = format!("Descargando {}…", rep.tool);
    while let Some(chunk) = stream.next().await {
        let chunk = chunk.map_err(|e| format!("Conexión interrumpida: {e}"))?;
        file.write_all(&chunk).await.map_err(|e| e.to_string())?;
        done += chunk.len() as u64;
        if last_emit.elapsed() >= Duration::from_millis(80) {
            last_emit = Instant::now();
            let speed = done as f64 / started.elapsed().as_secs_f64().max(0.001);
            let pct = (total > 0).then(|| done as f64 / total as f64 * 100.0);
            rep.emit(pct, done, total, speed, &phase);
        }
    }
    file.flush().await.map_err(|e| e.to_string())?;
    drop(file);
    tokio::fs::rename(&part, dest).await.map_err(|e| e.to_string())?;
    let speed = done as f64 / started.elapsed().as_secs_f64().max(0.001);
    rep.emit(Some(100.0), done, total.max(done), speed, &phase);
    Ok(())
}

async fn spotdl_url(client: &reqwest::Client) -> Result<String, String> {
    // 1) API de GitHub
    if let Ok(resp) = client.get(SPOTDL_API).send().await {
        if let Ok(json) = resp.json::<serde_json::Value>().await {
            if let Some(assets) = json["assets"].as_array() {
                let found = assets.iter().find_map(|a| {
                    let name = a["name"].as_str()?.to_lowercase();
                    let suffix = if cfg!(windows) { "win32.exe" } else if cfg!(target_os = "macos") { "darwin" } else { "linux" };
                    (name.starts_with("spotdl") && name.ends_with(suffix))
                        .then(|| a["browser_download_url"].as_str().map(String::from))
                        .flatten()
                });
                if let Some(u) = found {
                    return Ok(u);
                }
            }
        }
    }
    // 2) Fallback: resolver el tag por la redirección de /releases/latest
    let noredir = reqwest::Client::builder()
        .user_agent(UA)
        .redirect(reqwest::redirect::Policy::none())
        .build()
        .map_err(|e| e.to_string())?;
    let resp = noredir.get(SPOTDL_WEB).send().await.map_err(|e| e.to_string())?;
    let loc = resp
        .headers()
        .get("location")
        .and_then(|v| v.to_str().ok())
        .ok_or("No se pudo determinar la última versión de spotdl")?;
    let ver = loc.rsplit('/').next().unwrap_or("").trim_start_matches('v');
    if ver.is_empty() {
        return Err("No se pudo determinar la última versión de spotdl".into());
    }
    let suffix = if cfg!(windows) { "win32.exe" } else if cfg!(target_os = "macos") { "darwin" } else { "linux" };
    Ok(format!(
        "https://github.com/spotDL/spotify-downloader/releases/download/v{ver}/spotdl-{ver}-{suffix}"
    ))
}

/// Extrae del zip los ficheros cuyo nombre (sin carpetas) esté en `names`.
fn extract_ffmpeg(zip_path: PathBuf, bin: PathBuf, names: Vec<String>) -> Result<(), String> {
    let file = std::fs::File::open(&zip_path).map_err(|e| e.to_string())?;
    let mut zip = zip::ZipArchive::new(file).map_err(|e| e.to_string())?;
    let mut found = 0;
    for i in 0..zip.len() {
        let mut entry = zip.by_index(i).map_err(|e| e.to_string())?;
        let name = entry.name().replace('\\', "/");
        if entry.is_dir() {
            continue;
        }
        let file_name = name.rsplit('/').next().unwrap_or("").to_string();
        for exe in names.iter().map(String::as_str) {
            if file_name == exe {
                let dest = bin.join(exe);
                let tmp = bin.join(format!("{exe}.part"));
                let mut out = std::fs::File::create(&tmp).map_err(|e| e.to_string())?;
                std::io::copy(&mut entry, &mut out).map_err(|e| e.to_string())?;
                drop(out);
                std::fs::rename(&tmp, &dest).map_err(|e| e.to_string())?;
                make_executable(&dest);
                found += 1;
            }
        }
    }
    let _ = std::fs::remove_file(&zip_path);
    if found == 0 {
        return Err("El zip de ffmpeg no contiene los binarios esperados".into());
    }
    Ok(())
}

/// Instala las herramientas que falten (o todas si `force`).
pub async fn install(app: &AppHandle, force: bool) -> Result<(), String> {
    paths::ensure_dirs();
    let client = client()?;
    let bin = paths::bin_dir();
    let missing: Vec<&str> = TOOLS
        .iter()
        .copied()
        .filter(|t| force || !bin.join(exe_name(t)).is_file() && find_tool(t).is_none())
        .collect();
    let count = missing.len().max(1);
    for (index, tool) in missing.iter().enumerate() {
        let rep = Reporter { app, tool, index, count };
        util::log(app, "setup", &format!("Instalando {tool}…"));
        rep.emit(None, 0, 0, 0.0, &format!("Preparando {tool}…"));
        match *tool {
            "yt-dlp" => {
                let dest = bin.join(exe_name("yt-dlp"));
                download_file(&client, YTDLP_URL, &dest, &rep).await?;
                make_executable(&dest);
            }
            "spotdl" => {
                let url = spotdl_url(&client).await?;
                util::log(app, "setup", &format!("spotdl: {url}"));
                let dest = bin.join(exe_name("spotdl"));
                download_file(&client, &url, &dest, &rep).await?;
                make_executable(&dest);
            }
            "ffmpeg" => {
                if FFMPEG_ZIPS.is_empty() {
                    // Linux: ffmpeg viene del gestor de paquetes (el .deb lo declara como dependencia)
                    util::log(app, "setup", "ffmpeg no se instala automáticamente en Linux: sudo apt install ffmpeg");
                    continue;
                }
                for (name, url) in FFMPEG_ZIPS {
                    let zip = bin.join(format!("{name}.zip"));
                    download_file(&client, url, &zip, &rep).await?;
                    rep.emit(None, 0, 0, 0.0, "Extrayendo ffmpeg…");
                    let b = bin.clone();
                    let wanted = if cfg!(windows) {
                        vec!["ffmpeg.exe".to_string(), "ffprobe.exe".to_string()]
                    } else {
                        vec![name.to_string()]
                    };
                    tokio::task::spawn_blocking(move || extract_ffmpeg(zip, b, wanted))
                        .await
                        .map_err(|e| e.to_string())??;
                }
            }
            _ => {}
        }
        rep.emit(Some(100.0), 0, 0, 0.0, &format!("{tool} instalado"));
        util::log(app, "setup", &format!("{tool} instalado correctamente"));
    }
    let _ = app.emit(
        "deps-progress",
        DepsProgress {
            tool: String::new(),
            percent: Some(100.0),
            overall: 100.0,
            downloaded: 0,
            total: 0,
            speed: 0.0,
            eta: None,
            phase: "Todo listo".into(),
        },
    );
    Ok(())
}
