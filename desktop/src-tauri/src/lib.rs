mod config;
mod deps;
mod download;
mod paths;
mod util;

use std::sync::atomic::Ordering;
use tauri::{AppHandle, Manager, State};
use util::AppState;

#[tauri::command]
fn get_config() -> config::Config {
    config::load()
}

#[tauri::command]
fn save_config(cfg: config::Config) -> Result<(), String> {
    config::save(&cfg)
}

#[tauri::command]
fn get_tools_status() -> Vec<deps::ToolStatus> {
    deps::status()
}

#[tauri::command]
async fn install_dependencies(app: AppHandle, state: State<'_, AppState>, force: Option<bool>) -> Result<(), String> {
    if state.installing.swap(true, Ordering::SeqCst) {
        return Err("Ya hay una instalación en curso.".into());
    }
    let res = deps::install(&app, force.unwrap_or(false)).await;
    state.installing.store(false, Ordering::SeqCst);
    if let Err(e) = &res {
        util::log(&app, "error", e);
    }
    res
}

#[tauri::command]
fn detect_engine(url: String) -> Option<String> {
    download::detect_engine(&url).map(String::from)
}

#[tauri::command]
async fn analyze_url(url: String) -> Result<download::MediaInfo, String> {
    download::analyze(&url).await
}

#[tauri::command]
fn start_download(app: AppHandle, state: State<'_, AppState>, req: download::DownloadRequest) -> Result<(), String> {
    if state.downloading.swap(true, Ordering::SeqCst) {
        return Err("Ya hay una descarga en curso.".into());
    }
    state.cancelled.store(false, Ordering::SeqCst);
    tauri::async_runtime::spawn(download::run(app, req));
    Ok(())
}

#[tauri::command]
fn cancel_download(state: State<'_, AppState>) {
    if let Some(pid) = *state.pid.lock().unwrap() {
        state.cancelled.store(true, Ordering::SeqCst);
        util::kill_tree(pid);
    }
}

/// Abre una carpeta, o selecciona el archivo en el Explorador si se pasa `file`.
#[tauri::command]
fn open_folder(dir: String, file: Option<String>) -> Result<(), String> {
    use std::os::windows::process::CommandExt;
    let mut cmd = std::process::Command::new("explorer.exe");
    match file.filter(|f| std::path::Path::new(f).exists()) {
        Some(f) => cmd.raw_arg(format!("/select,\"{}\"", f.replace('/', "\\"))),
        None => {
            let _ = std::fs::create_dir_all(&dir);
            cmd.arg(dir.replace('/', "\\"))
        }
    };
    cmd.spawn().map(|_| ()).map_err(|e| e.to_string())
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    paths::ensure_dirs();
    tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_clipboard_manager::init())
        .manage(AppState::default())
        .invoke_handler(tauri::generate_handler![
            get_config,
            save_config,
            get_tools_status,
            install_dependencies,
            detect_engine,
            analyze_url,
            start_download,
            cancel_download,
            open_folder,
        ])
        .on_window_event(|window, event| {
            // Al cerrar, mata cualquier descarga en curso
            if let tauri::WindowEvent::CloseRequested { .. } = event {
                let st = window.state::<AppState>();
                let pid = *st.pid.lock().unwrap();
                if let Some(pid) = pid {
                    util::kill_tree(pid);
                }
            }
        })
        .run(tauri::generate_context!())
        .expect("error al iniciar la aplicación");
}
