//! Rutas de datos de la app.
//! - Windows: %LOCALAPPDATA%\MediaDownloaderPro\{bin,logs,config.json}
//! - macOS:   ~/Library/Application Support/MediaDownloaderPro (logs en ~/Library/Logs)
//! - Linux:   ~/.local/share/MediaDownloaderPro
use std::path::PathBuf;

pub const APP_NAME: &str = "MediaDownloaderPro";

fn home() -> PathBuf {
    std::env::var_os(if cfg!(windows) { "USERPROFILE" } else { "HOME" })
        .map(PathBuf::from)
        .unwrap_or_else(std::env::temp_dir)
}

pub fn app_dir() -> PathBuf {
    let base = if cfg!(windows) {
        std::env::var_os("LOCALAPPDATA")
            .map(PathBuf::from)
            .unwrap_or_else(|| home().join("AppData").join("Local"))
    } else if cfg!(target_os = "macos") {
        home().join("Library").join("Application Support")
    } else {
        std::env::var_os("XDG_DATA_HOME")
            .map(PathBuf::from)
            .unwrap_or_else(|| home().join(".local").join("share"))
    };
    base.join(APP_NAME)
}

pub fn bin_dir() -> PathBuf {
    app_dir().join("bin")
}

pub fn logs_dir() -> PathBuf {
    if cfg!(target_os = "macos") {
        home().join("Library").join("Logs").join(APP_NAME)
    } else {
        app_dir().join("logs")
    }
}

pub fn config_file() -> PathBuf {
    app_dir().join("config.json")
}

pub fn default_output_dir() -> PathBuf {
    home().join("Downloads").join(APP_NAME)
}

pub fn ensure_dirs() {
    for d in [app_dir(), bin_dir(), logs_dir()] {
        let _ = std::fs::create_dir_all(d);
    }
}
