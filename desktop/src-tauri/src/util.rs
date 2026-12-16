//! Utilidades compartidas: logging en vivo, ejecución sin ventana y estado global.
use serde::Serialize;
use std::io::Write;
use std::sync::atomic::AtomicBool;
use std::sync::Mutex;
use tauri::{AppHandle, Emitter};

use crate::paths;

#[derive(Default)]
pub struct AppState {
    pub installing: AtomicBool,
    pub downloading: AtomicBool,
    pub cancelled: AtomicBool,
    pub pid: Mutex<Option<u32>>,
    pub converting: AtomicBool,
    pub convert_cancelled: AtomicBool,
    pub convert_pid: Mutex<Option<u32>>,
}

#[derive(Serialize, Clone)]
pub struct LogLine {
    pub source: String,
    pub line: String,
}

/// Emite una línea de log al frontend y la añade a logs/app.log.
pub fn log(app: &AppHandle, source: &str, line: &str) {
    let _ = app.emit(
        "log-line",
        LogLine { source: source.to_string(), line: line.to_string() },
    );
    if let Ok(mut f) = std::fs::OpenOptions::new()
        .create(true)
        .append(true)
        .open(paths::logs_dir().join("app.log"))
    {
        let _ = writeln!(f, "[{source}] {line}");
    }
}

/// PATH con la carpeta bin de la app por delante (para que spotdl encuentre ffmpeg).
pub fn env_path() -> std::ffi::OsString {
    let mut parts = vec![paths::bin_dir()];
    if cfg!(target_os = "macos") {
        // Las apps GUI de macOS no heredan el PATH de la terminal (Homebrew)
        parts.push("/opt/homebrew/bin".into());
        parts.push("/usr/local/bin".into());
    }
    if let Some(p) = std::env::var_os("PATH") {
        parts.extend(std::env::split_paths(&p));
    }
    std::env::join_paths(parts).unwrap_or_default()
}

pub fn new_command(program: &std::path::Path) -> tokio::process::Command {
    let mut cmd = tokio::process::Command::new(program);
    cmd.env("PATH", env_path())
        .env("PYTHONIOENCODING", "utf-8")
        .stdin(std::process::Stdio::null())
        .kill_on_drop(true);
    #[cfg(windows)]
    cmd.creation_flags(0x0800_0000); // CREATE_NO_WINDOW
    #[cfg(unix)]
    cmd.process_group(0); // grupo propio para poder matar el árbol completo
    cmd
}

/// Mata un proceso y todo su árbol de hijos (yt-dlp -> ffmpeg).
pub fn kill_tree(pid: u32) {
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        let _ = std::process::Command::new("taskkill")
            .args(["/F", "/T", "/PID", &pid.to_string()])
            .creation_flags(0x0800_0000)
            .output();
    }
    #[cfg(not(windows))]
    {
        // pid negativo = todo el grupo de procesos (yt-dlp + ffmpeg)
        let _ = std::process::Command::new("kill").args(["-9", "--", &format!("-{pid}")]).output();
        let _ = std::process::Command::new("kill").args(["-9", &pid.to_string()]).output();
    }
}
