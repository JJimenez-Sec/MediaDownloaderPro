import { open as pickDialog } from "@tauri-apps/plugin-dialog";
import {
  AlertTriangle, ArrowRightLeft, AudioLines, CheckCircle2, Clock, FileVideo, Folder,
  FolderOpen, Loader2, Plus, RotateCcw, Slash, Square, Trash2, Video, X, Zap,
} from "lucide-react";
import ProgressBar from "./ProgressBar";
import {
  AudioBitrate, AudioConvertFormat, CONVERT_AUDIO_FORMATS, CONVERT_VIDEO_FORMATS,
  COPY_COMPATIBLE_FORMATS, ConvertProgress, Mode, VideoConvertFormat, VideoQuality,
  VideoResolution, api, fmtBytes, fmtDuration,
} from "../lib/api";

export interface ConvertItem {
  id: string;
  path: string;
  name: string;
  size: number;
  duration: number | null;
  summary: string;
  status: "ready" | "pending" | "running" | "done" | "error" | "cancelled";
  error?: string;
  outPath?: string | null;
  outDir?: string;
  targetLabel?: string;
}

interface Props {
  items: ConvertItem[];
  ffmpegInstalled: boolean;
  installing: boolean;
  converting: boolean;
  currentId: string | null;
  progress: ConvertProgress | null;
  mode: Mode;
  videoFormat: VideoConvertFormat;
  audioFormat: AudioConvertFormat;
  videoQuality: VideoQuality;
  videoResolution: VideoResolution;
  audioBitrate: AudioBitrate;
  outDir: string;
  onAddFiles: (paths: string[]) => void;
  onRemoveItem: (id: string) => void;
  onClearFinished: () => void;
  onModeChange: (m: Mode) => void;
  onVideoFormatChange: (f: VideoConvertFormat) => void;
  onAudioFormatChange: (f: AudioConvertFormat) => void;
  onVideoQualityChange: (q: VideoQuality) => void;
  onVideoResolutionChange: (r: VideoResolution) => void;
  onAudioBitrateChange: (b: AudioBitrate) => void;
  onOutDirChange: (dir: string) => void;
  onStartConvert: () => void;
  onCancelConvert: () => void;
  onOpenComponents: () => void;
}

const VIDEO_QUALITIES: { value: VideoQuality; label: string }[] = [
  { value: "high", label: "Alta" },
  { value: "medium", label: "Equilibrada" },
  { value: "low", label: "Compacta" },
  { value: "copy", label: "Copia directa" },
];

const VIDEO_RESOLUTIONS: { value: VideoResolution; label: string }[] = [
  { value: "", label: "Original" },
  { value: "1080", label: "1080p" },
  { value: "720", label: "720p" },
  { value: "480", label: "480p" },
];

const AUDIO_BITRATES: AudioBitrate[] = ["320k", "192k", "128k"];

const statusIcon = (s: ConvertItem["status"]) => {
  switch (s) {
    case "running": return <Loader2 size={15} className="animate-spin text-white" />;
    case "done": return <CheckCircle2 size={15} className="text-emerald-400" />;
    case "error": return <AlertTriangle size={15} className="text-red-400" />;
    case "cancelled": return <Slash size={15} className="text-zinc-500" />;
    case "pending": return <Clock size={15} className="text-sky-300" />;
    default: return <FileVideo size={15} className="text-zinc-400" />;
  }
};

export default function ConvertTab({
  items,
  ffmpegInstalled,
  installing,
  converting,
  currentId,
  progress,
  mode,
  videoFormat,
  audioFormat,
  videoQuality,
  videoResolution,
  audioBitrate,
  outDir,
  onAddFiles,
  onRemoveItem,
  onClearFinished,
  onModeChange,
  onVideoFormatChange,
  onAudioFormatChange,
  onVideoQualityChange,
  onVideoResolutionChange,
  onAudioBitrateChange,
  onOutDirChange,
  onStartConvert,
  onCancelConvert,
  onOpenComponents,
}: Props) {
  const readyCount = items.filter((i) => i.status === "ready").length;
  const pendingCount = items.filter((i) => i.status === "pending").length;
  const finished = items.some((i) => ["done", "error", "cancelled"].includes(i.status));
  const current = items.find((i) => i.id === currentId) ?? null;

  const canCopy = COPY_COMPATIBLE_FORMATS.has(videoFormat);
  const effQuality: VideoQuality = videoQuality === "copy" && !canCopy ? "high" : videoQuality;
  const showResolution = mode === "Video" && videoFormat !== "GIF" && effQuality !== "copy";
  const isLosslessAudio = audioFormat === "WAV" || audioFormat === "FLAC";
  const targetFmt = mode === "Video" ? videoFormat : audioFormat;

  const pickFiles = async () => {
    const picked = await pickDialog({
      multiple: true,
      filters: [
        {
          name: "Vídeo y audio",
          extensions: [
            "mp4", "mkv", "webm", "mov", "avi", "flv", "wmv", "m4v", "ts", "mts",
            "mp3", "wav", "flac", "m4a", "aac", "opus", "ogg", "wma", "aiff",
          ],
        },
      ],
    });
    const paths = Array.isArray(picked) ? picked : picked ? [picked] : [];
    if (paths.length > 0) onAddFiles(paths);
  };

  const chooseFolder = async () => {
    const dir = await pickDialog({ directory: true, defaultPath: outDir || undefined });
    if (typeof dir === "string") onOutDirChange(dir);
  };

  const canStart = ffmpegInstalled && !installing && !converting && readyCount > 0;

  return (
    <div className="animate-fade-up flex flex-1 flex-col gap-4">
      {!ffmpegInstalled && (
        <div className="glass flex items-center justify-between gap-3 rounded-2xl border border-amber-400/25 bg-amber-400/10 px-4 py-3 text-xs text-amber-200">
          <div className="flex items-center gap-2.5">
            <AlertTriangle size={16} className="shrink-0 text-amber-300" />
            <span>FFmpeg es necesario para convertir archivos de vídeo y audio.</span>
          </div>
          <button
            onClick={onOpenComponents}
            className="shrink-0 rounded-xl bg-amber-400/20 px-3 py-1.5 font-semibold text-amber-100 transition hover:bg-amber-400/30"
          >
            Ir a Componentes
          </button>
        </div>
      )}

      {/* Selector de archivos + cola */}
      <section className="glass rounded-2xl p-4">
        <div className="flex items-center justify-between gap-3">
          <div>
            <div className="text-sm font-semibold text-white">Archivos a convertir</div>
            <div className="text-xs text-zinc-400">
              Selecciona uno o varios archivos locales de vídeo o audio
            </div>
          </div>
          <div className="flex items-center gap-2">
            {finished && (
              <button
                onClick={onClearFinished}
                className="flex items-center gap-1 rounded-xl border border-white/10 bg-white/5 px-2.5 py-2 text-xs text-zinc-400 transition hover:bg-white/10 hover:text-white"
              >
                <Trash2 size={12} /> Limpiar
              </button>
            )}
            <button
              onClick={pickFiles}
              className="flex items-center gap-1.5 rounded-xl bg-white/10 px-3.5 py-2 text-xs font-semibold text-zinc-100 transition hover:bg-white/15 active:scale-95"
            >
              <Plus size={14} /> Seleccionar archivos
            </button>
          </div>
        </div>

        {items.length > 0 ? (
          <div className="mt-3 flex max-h-48 flex-col gap-1.5 overflow-y-auto">
            {items.map((it) => (
              <div
                key={it.id}
                className={`flex items-center gap-3 rounded-xl px-3 py-2 ${
                  it.status === "running" ? "bg-white/[0.07]" : "bg-white/[0.02]"
                }`}
              >
                {statusIcon(it.status)}
                <div className="min-w-0 flex-1">
                  <div className="selectable truncate text-[13px] text-zinc-100">{it.name}</div>
                  <div className="truncate text-[11px] text-zinc-500">
                    {it.status === "error" ? (
                      <span className="text-red-300">{it.error}</span>
                    ) : it.status === "done" && it.outPath ? (
                      <span className="text-emerald-300/90">
                        Convertido{it.targetLabel ? ` (${it.targetLabel})` : ""}
                      </span>
                    ) : (
                      [
                        it.summary,
                        it.duration ? fmtDuration(Math.round(it.duration)) : "",
                        fmtBytes(it.size),
                      ]
                        .filter(Boolean)
                        .join("  ·  ")
                    )}
                  </div>
                </div>

                {it.status === "done" && it.outDir && (
                  <button
                    onClick={() => api.openFolder(it.outDir!, it.outPath)}
                    title="Abrir carpeta"
                    className="grid h-7 w-7 place-items-center rounded-lg text-zinc-400 transition hover:bg-white/10 hover:text-white"
                  >
                    <FolderOpen size={14} />
                  </button>
                )}
                {(it.status === "ready" || it.status === "pending" || it.status === "done" || it.status === "error" || it.status === "cancelled") && (
                  <button
                    onClick={() => onRemoveItem(it.id)}
                    title="Quitar"
                    className="grid h-7 w-7 place-items-center rounded-lg text-zinc-500 transition hover:bg-white/10 hover:text-white"
                  >
                    <X size={14} />
                  </button>
                )}
              </div>
            ))}
          </div>
        ) : (
          <button
            onClick={pickFiles}
            className="mt-3 flex w-full flex-col items-center justify-center gap-1.5 rounded-xl border border-dashed border-white/10 bg-black/20 py-5 text-xs text-zinc-400 transition hover:border-white/25 hover:text-zinc-200"
          >
            <ArrowRightLeft size={18} className="text-zinc-500" />
            <span>Haz clic para elegir archivos (MP4, MKV, MOV, WEBM, MP3, WAV, FLAC…)</span>
          </button>
        )}
      </section>

      {/* Modo y formato de salida */}
      <section className="glass rounded-2xl p-4">
        <div className="relative grid grid-cols-2 rounded-xl bg-black/30 p-1">
          <div
            className="grad-bg absolute inset-y-1 w-[calc(50%-4px)] rounded-lg shadow-lg transition-transform duration-300 ease-[cubic-bezier(.3,1.3,.5,1)]"
            style={{ transform: mode === "Audio" ? "translateX(100%)" : "translateX(0)", left: 4 }}
          />
          {(["Video", "Audio"] as Mode[]).map((m) => (
            <button
              key={m}
              onClick={() => onModeChange(m)}
              className={`relative z-10 flex items-center justify-center gap-2 py-2.5 text-sm font-semibold transition-colors ${
                mode === m ? "text-white" : "text-zinc-400 hover:text-zinc-200"
              }`}
            >
              {m === "Video" ? <Video size={16} /> : <AudioLines size={16} />} {m}
            </button>
          ))}
        </div>

        {/* Formatos */}
        <div className="mt-3.5">
          <div className="mb-1.5 text-[10px] font-semibold uppercase tracking-wider text-zinc-500">
            Formato de salida
          </div>
          <div className="flex flex-wrap gap-1.5">
            {mode === "Video"
              ? CONVERT_VIDEO_FORMATS.map((f) => (
                  <button
                    key={f}
                    onClick={() => onVideoFormatChange(f)}
                    className={`rounded-lg border px-3 py-1 text-xs font-medium transition ${
                      videoFormat === f
                        ? "border-transparent bg-white/15 text-white"
                        : "border-white/10 text-zinc-400 hover:border-white/25 hover:text-zinc-200"
                    }`}
                  >
                    {f}
                  </button>
                ))
              : CONVERT_AUDIO_FORMATS.map((f) => (
                  <button
                    key={f}
                    onClick={() => onAudioFormatChange(f)}
                    className={`rounded-lg border px-3 py-1 text-xs font-medium transition ${
                      audioFormat === f
                        ? "border-transparent bg-white/15 text-white"
                        : "border-white/10 text-zinc-400 hover:border-white/25 hover:text-zinc-200"
                    }`}
                  >
                    {f}
                  </button>
                ))}
          </div>
        </div>

        {/* Calidad / Bitrate */}
        {mode === "Video" ? (
          <div className="mt-3 flex flex-wrap gap-4">
            <div>
              <div className="mb-1.5 text-[10px] font-semibold uppercase tracking-wider text-zinc-500">
                Calidad
              </div>
              <div className="flex flex-wrap gap-1.5">
                {VIDEO_QUALITIES.filter((q) => q.value !== "copy" || canCopy).map((q) => (
                  <button
                    key={q.value}
                    onClick={() => onVideoQualityChange(q.value)}
                    className={`rounded-lg border px-2.5 py-1 text-xs transition ${
                      effQuality === q.value
                        ? "border-transparent bg-white/15 text-white"
                        : "border-white/10 text-zinc-400 hover:border-white/25 hover:text-zinc-200"
                    }`}
                  >
                    {q.label}
                  </button>
                ))}
              </div>
            </div>

            {showResolution && (
              <div>
                <div className="mb-1.5 text-[10px] font-semibold uppercase tracking-wider text-zinc-500">
                  Resolución máx.
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {VIDEO_RESOLUTIONS.map((res) => (
                    <button
                      key={res.value || "orig"}
                      onClick={() => onVideoResolutionChange(res.value)}
                      className={`rounded-lg border px-2.5 py-1 text-xs transition ${
                        videoResolution === res.value
                          ? "border-transparent bg-white/15 text-white"
                          : "border-white/10 text-zinc-400 hover:border-white/25 hover:text-zinc-200"
                      }`}
                    >
                      {res.label}
                    </button>
                  ))}
                </div>
              </div>
            )}
          </div>
        ) : (
          <div className="mt-3">
            <div className="mb-1.5 text-[10px] font-semibold uppercase tracking-wider text-zinc-500">
              Calidad de audio
            </div>
            {isLosslessAudio ? (
              <div className="text-xs text-zinc-300">
                Sin pérdida (lossless · {audioFormat === "WAV" ? "PCM 16-bit" : "FLAC"})
              </div>
            ) : (
              <div className="flex flex-wrap gap-1.5">
                {AUDIO_BITRATES.map((b) => (
                  <button
                    key={b}
                    onClick={() => onAudioBitrateChange(b)}
                    className={`rounded-lg border px-2.5 py-1 text-xs transition ${
                      audioBitrate === b
                        ? "border-transparent bg-white/15 text-white"
                        : "border-white/10 text-zinc-400 hover:border-white/25 hover:text-zinc-200"
                    }`}
                  >
                    {b.replace("k", " kbps")}
                  </button>
                ))}
              </div>
            )}
          </div>
        )}
      </section>

      {/* Carpeta destino */}
      <div className="glass flex items-center gap-3 rounded-2xl px-4 py-3">
        <Folder size={18} className="shrink-0 text-zinc-400" />
        <button onClick={chooseFolder} className="min-w-0 flex-1 text-left">
          <div className="text-[10px] font-semibold uppercase tracking-wider text-zinc-500">
            Guardar en
          </div>
          <div className="selectable truncate text-sm text-zinc-200">
            {outDir || "Misma carpeta que el archivo original"}
          </div>
        </button>
        {outDir && (
          <button
            onClick={() => onOutDirChange("")}
            title="Usar carpeta del archivo original"
            className="flex items-center gap-1 rounded-lg px-2 py-1 text-xs text-zinc-400 transition hover:bg-white/10 hover:text-white"
          >
            <RotateCcw size={12} /> Original
          </button>
        )}
        <button
          onClick={chooseFolder}
          className="text-xs text-zinc-400 transition hover:text-white"
        >
          Cambiar
        </button>
      </div>

      {/* Progreso de conversión activa */}
      {converting && (
        <section className="glass animate-fade-up rounded-2xl p-4">
          <div className="mb-1 truncate text-xs text-zinc-500">
            {current?.name}
            {pendingCount > 0 ? `  ·  ${pendingCount} en cola` : ""}
          </div>
          <div className="mb-2 flex items-end justify-between">
            <div className="flex items-center gap-2 text-sm font-medium">
              <Loader2 size={16} className="animate-spin" />
              {progress?.phase || "Convirtiendo…"}
            </div>
            <div className="grad-text text-2xl font-bold tabular-nums">
              {progress?.percent != null ? `${progress.percent.toFixed(1)}%` : "…"}
            </div>
          </div>
          <ProgressBar percent={progress?.percent ?? null} active />
          <div className="mt-2 flex items-center justify-between text-xs text-zinc-400">
            <div className="flex gap-4">
              {progress?.speed && (
                <span className="flex items-center gap-1">
                  <Zap size={12} /> {progress.speed}
                </span>
              )}
              {progress?.eta && <span>ETA {progress.eta}</span>}
            </div>
            <button
              onClick={onCancelConvert}
              className="flex items-center gap-1.5 rounded-lg border border-red-400/30 bg-red-500/10 px-2.5 py-1 font-medium text-red-200 transition hover:bg-red-500/20"
            >
              <Square size={10} fill="currentColor" /> Cancelar
            </button>
          </div>
        </section>
      )}

      {/* Botón principal */}
      <div className="mt-auto flex gap-3 pt-1">
        {converting ? (
          <button
            onClick={onCancelConvert}
            className="flex h-14 flex-1 items-center justify-center gap-2 rounded-2xl border border-red-400/30 bg-red-500/15 text-[15px] font-semibold text-red-100 transition hover:bg-red-500/25 active:scale-[.98]"
          >
            <Square size={14} fill="currentColor" />
            Cancelar conversión
          </button>
        ) : (
          <button
            disabled={!canStart}
            onClick={onStartConvert}
            className="grad-bg group relative flex h-14 flex-1 items-center justify-center gap-2.5 overflow-hidden rounded-2xl text-[15px] font-semibold text-white shadow-[0_10px_40px_-10px_var(--a1)] transition hover:brightness-110 active:scale-[.98] disabled:cursor-not-allowed disabled:opacity-35 disabled:shadow-none"
          >
            <ArrowRightLeft size={18} />
            {!ffmpegInstalled
              ? "Instala FFmpeg en Componentes"
              : readyCount === 0
                ? "Añade archivos para convertir"
                : readyCount === 1
                  ? `Convertir a ${targetFmt}`
                  : `Convertir ${readyCount} archivos a ${targetFmt}`}
          </button>
        )}
      </div>
    </div>
  );
}
