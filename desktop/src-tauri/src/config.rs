//! Persistencia de config.json
use crate::paths;
use serde::{Deserialize, Serialize};

#[derive(Serialize, Deserialize, Clone, Debug)]
#[serde(default)]
pub struct Config {
    pub output_dir: String,
    /// "Video" | "Audio"
    pub mode: String,
    /// MP3 | FLAC | M4A | OPUS | WAV
    pub audio_format: String,
    /// Selector de yt-dlp preferido ("" = máxima calidad)
    pub video_quality: String,
    pub embed_thumbnail: bool,
}

impl Default for Config {
    fn default() -> Self {
        Self {
            output_dir: paths::default_output_dir().to_string_lossy().into_owned(),
            mode: "Video".into(),
            audio_format: "MP3".into(),
            video_quality: String::new(),
            embed_thumbnail: true,
        }
    }
}

pub fn load() -> Config {
    std::fs::read_to_string(paths::config_file())
        .ok()
        .and_then(|s| serde_json::from_str(&s).ok())
        .unwrap_or_default()
}

pub fn save(cfg: &Config) -> Result<(), String> {
    paths::ensure_dirs();
    let json = serde_json::to_string_pretty(cfg).map_err(|e| e.to_string())?;
    std::fs::write(paths::config_file(), json).map_err(|e| e.to_string())
}
