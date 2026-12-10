//! Rutas de datos de la app: %LOCALAPPDATA%\MediaDownloaderPro\{bin,logs,config.json}
use std::path::PathBuf;

pub const APP_NAME: &str = "MediaDownloaderPro";

pub fn app_dir() -> PathBuf {
    let base = std::env::var_os("LOCALAPPDATA")
        .map(PathBuf::from)
        .or_else(|| std::env::var_os("USERPROFILE").map(|p| PathBuf::from(p).join("AppData").join("Local")))
        .unwrap_or_else(std::env::temp_dir);
    base.join(APP_NAME)
}

pub fn bin_dir() -> PathBuf {
    app_dir().join("bin")
}

pub fn logs_dir() -> PathBuf {
    app_dir().join("logs")
}

pub fn config_file() -> PathBuf {
    app_dir().join("config.json")
}

pub fn default_output_dir() -> PathBuf {
    std::env::var_os("USERPROFILE")
        .map(PathBuf::from)
        .unwrap_or_else(std::env::temp_dir)
        .join("Downloads")
        .join(APP_NAME)
}

pub fn ensure_dirs() {
    for d in [app_dir(), bin_dir(), logs_dir()] {
        let _ = std::fs::create_dir_all(d);
    }
}
