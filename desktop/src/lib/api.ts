import { invoke } from "@tauri-apps/api/core";
import { listen, UnlistenFn } from "@tauri-apps/api/event";

export type Engine = "yt-dlp" | "spotdl";
export type Mode = "Video" | "Audio";

export interface Config {
  output_dir: string;
  mode: Mode;
  audio_format: string;
  video_quality: string;
  embed_thumbnail: boolean;
}

export interface ToolStatus {
  name: string;
  installed: boolean;
  path: string | null;
}

export interface DepsProgress {
  tool: string;
  percent: number | null;
  overall: number;
  downloaded: number;
  total: number;
  speed: number;
  eta: number | null;
  phase: string;
}

export interface QualityOption {
  label: string;
  selector: string;
}

export interface MediaInfo {
  title: string;
  uploader: string;
  duration: number;
  is_playlist: boolean;
  playlist_count: number;
  thumbnail: string;
  video_options: QualityOption[];
  audio_best: string;
  audio_lossless: boolean;
}

export interface DownloadProgress {
  percent: number | null;
  speed: string;
  eta: string;
  phase: string;
  stage: "connecting" | "downloading" | "processing";
  item: string;
}

export interface DownloadDone {
  ok: boolean;
  cancelled: boolean;
  error: string | null;
  path: string | null;
  out_dir: string;
}

export interface DownloadRequest {
  url: string;
  mode: Mode;
  audio_format: string;
  video_selector: string;
  out_dir: string;
  embed_thumbnail: boolean;
}

export interface LogLine {
  source: string;
  line: string;
}

export const api = {
  getConfig: () => invoke<Config>("get_config"),
  saveConfig: (cfg: Config) => invoke<void>("save_config", { cfg }),
  toolsStatus: () => invoke<ToolStatus[]>("get_tools_status"),
  install: (force = false) => invoke<void>("install_dependencies", { force }),
  detectEngine: (url: string) => invoke<Engine | null>("detect_engine", { url }),
  analyze: (url: string) => invoke<MediaInfo>("analyze_url", { url }),
  start: (req: DownloadRequest) => invoke<void>("start_download", { req }),
  cancel: () => invoke<void>("cancel_download"),
  openFolder: (dir: string, file?: string | null) =>
    invoke<void>("open_folder", { dir, file: file ?? null }),
};

export const on = <T,>(event: string, cb: (p: T) => void): Promise<UnlistenFn> =>
  listen<T>(event, (e) => cb(e.payload));

export const AUDIO_FORMATS = ["MP3", "FLAC", "M4A", "OPUS", "WAV"] as const;

export function fmtBytes(n: number): string {
  if (n < 1024) return `${n} B`;
  const u = ["KB", "MB", "GB"];
  let v = n / 1024;
  let i = 0;
  while (v >= 1024 && i < u.length - 1) {
    v /= 1024;
    i++;
  }
  return `${v.toFixed(v >= 100 ? 0 : 1)} ${u[i]}`;
}

export function fmtEta(s: number | null): string {
  if (s == null) return "";
  const m = Math.floor(s / 60);
  return m > 0 ? `${m}m ${s % 60}s` : `${s}s`;
}

export function fmtDuration(sec: number): string {
  const h = Math.floor(sec / 3600);
  const m = Math.floor((sec % 3600) / 60);
  const s = sec % 60;
  return h ? `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}` : `${m}:${String(s).padStart(2, "0")}`;
}
