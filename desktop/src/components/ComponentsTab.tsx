import {
  AlertTriangle, CheckCircle2, Download, FolderOpen, Loader2, Package, RefreshCw, XCircle,
} from "lucide-react";
import { DepsProgress, ToolStatus, api, fmtBytes, fmtEta } from "../lib/api";
import ProgressBar from "./ProgressBar";

interface Props {
  tools: ToolStatus[];
  versions: Record<string, string | null>;
  loadingVersions: boolean;
  binDir: string;
  installing: boolean;
  busy: boolean;
  progress: DepsProgress | null;
  error: string | null;
  onInstall: (force: boolean, tools?: string[]) => void;
  onRefresh: () => void;
}

const TOOL_DESC: Record<string, string> = {
  "yt-dlp": "Motor principal de análisis y descarga para YouTube, Instagram, TikTok y miles de webs.",
  ffmpeg: "Procesa, convierte y combina pistas de vídeo/audio, carátulas y metadatos.",
  spotdl: "Descarga pistas, álbumes y playlists de Spotify en alta calidad.",
};

export default function ComponentsTab({
  tools,
  versions,
  loadingVersions,
  binDir,
  installing,
  busy,
  progress,
  error,
  onInstall,
  onRefresh,
}: Props) {
  const missing = tools.filter((t) => !t.installed);
  const missingAuto = missing.filter((t) => t.can_auto_install);
  const anyAuto = tools.some((t) => t.can_auto_install);

  return (
    <div className="animate-fade-up flex flex-col gap-3">
      {/* Resumen y acciones globales */}
      <section className="glass rounded-2xl p-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="grad-bg grid h-10 w-10 shrink-0 place-items-center rounded-xl text-white">
              {installing ? <Loader2 size={18} className="animate-spin" /> : <Package size={18} />}
            </div>
            <div>
              <div className="text-sm font-semibold">
                {installing
                  ? progress?.phase || "Procesando componentes…"
                  : missing.length === 0 && tools.length > 0
                    ? "Todos los componentes listos"
                    : missing.length === 1
                      ? "Falta 1 componente"
                      : `Faltan ${missing.length} componentes`}
              </div>
              <div className="text-xs text-zinc-400">
                {installing && progress && progress.total > 0
                  ? `${fmtBytes(progress.downloaded)} / ${fmtBytes(progress.total)}  ·  ${fmtBytes(progress.speed)}/s${
                      progress.eta != null ? `  ·  ETA ${fmtEta(progress.eta)}` : ""
                    }`
                  : "Instala o mantén actualizados los motores de descarga"}
              </div>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              onClick={onRefresh}
              disabled={installing || loadingVersions}
              className="flex items-center gap-1.5 rounded-xl border border-white/10 bg-white/5 px-3 py-2 text-xs font-medium text-zinc-200 transition hover:bg-white/10 disabled:cursor-not-allowed disabled:opacity-40"
            >
              <RefreshCw size={13} className={loadingVersions ? "animate-spin" : ""} />
              Comprobar
            </button>
            {missingAuto.length > 0 && (
              <button
                onClick={() => onInstall(false)}
                disabled={installing || busy}
                className="grad-bg flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-semibold text-white shadow-lg transition hover:brightness-110 active:scale-95 disabled:cursor-not-allowed disabled:opacity-40"
              >
                <Download size={13} />
                Instalar faltantes
              </button>
            )}
            {anyAuto && (
              <button
                onClick={() => onInstall(true)}
                disabled={installing || busy}
                className="flex items-center gap-1.5 rounded-xl border border-white/15 bg-white/10 px-3.5 py-2 text-xs font-semibold text-white transition hover:bg-white/15 active:scale-95 disabled:cursor-not-allowed disabled:opacity-40"
              >
                <RefreshCw size={13} />
                Actualizar todos
              </button>
            )}
          </div>
        </div>

        {installing && (
          <div className="mt-3 flex items-center gap-3">
            <div className="flex-1">
              <ProgressBar percent={progress?.overall ?? null} />
            </div>
            <div className="w-12 text-right text-xs font-semibold tabular-nums text-zinc-300">
              {Math.round(progress?.overall ?? 0)}%
            </div>
          </div>
        )}

        {busy && !installing && (
          <div className="mt-3 flex items-center gap-2 rounded-xl border border-amber-400/20 bg-amber-400/10 px-3 py-2 text-xs text-amber-200">
            <AlertTriangle size={14} className="shrink-0" />
            Hay una descarga en curso; espera a que termine o cancélala para instalar o actualizar componentes.
          </div>
        )}

        {error && (
          <div className="mt-3 flex items-start gap-2 rounded-xl border border-red-500/25 bg-red-500/10 px-3 py-2 text-xs text-red-200">
            <XCircle size={14} className="mt-0.5 shrink-0" />
            <span className="selectable">{error}</span>
          </div>
        )}
      </section>

      {/* Tarjetas por componente */}
      <div className="flex flex-col gap-2.5">
        {tools.map((t) => {
          const ver = versions[t.name];
          const isActive = installing && progress?.tool === t.name;
          return (
            <div key={t.name} className="glass rounded-2xl p-4">
              <div className="flex items-start justify-between gap-4">
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-sm font-semibold text-white">{t.name}</span>

                    <span
                      className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-medium ${
                        t.installed
                          ? "border-emerald-400/20 bg-emerald-400/10 text-emerald-300"
                          : "border-amber-400/25 bg-amber-400/10 text-amber-300"
                      }`}
                    >
                      {t.installed ? <CheckCircle2 size={11} /> : <AlertTriangle size={11} />}
                      {t.installed ? "Instalado" : "No instalado"}
                    </span>

                    {t.installed && (
                      <span className="rounded-full border border-white/10 bg-white/5 px-2 py-0.5 text-[10px] font-medium text-zinc-400">
                        {t.managed ? "App" : "Sistema"}
                      </span>
                    )}

                    {t.installed && (
                      <span className="inline-flex items-center gap-1 rounded-full border border-white/10 bg-black/25 px-2 py-0.5 font-mono text-[11px] text-zinc-300">
                        {loadingVersions ? (
                          <>
                            <Loader2 size={10} className="animate-spin text-zinc-400" />
                            comprobando…
                          </>
                        ) : (
                          ver || "versión desconocida"
                        )}
                      </span>
                    )}
                  </div>

                  <p className="mt-1 text-xs text-zinc-400">{TOOL_DESC[t.name] ?? ""}</p>

                  {t.path ? (
                    <div className="selectable mt-1.5 truncate font-mono text-[11px] text-zinc-500" title={t.path}>
                      {t.path}
                    </div>
                  ) : !t.can_auto_install ? (
                    <div className="mt-1.5 font-mono text-[11px] text-amber-300/90">
                      Instálalo en Linux con: sudo apt install ffmpeg
                    </div>
                  ) : null}
                </div>

                <div className="shrink-0">
                  {!t.can_auto_install ? (
                    <span className="inline-flex items-center rounded-xl border border-white/10 bg-white/5 px-3 py-1.5 text-xs text-zinc-400">
                      Gestor del sistema
                    </span>
                  ) : t.installed ? (
                    <button
                      onClick={() => onInstall(true, [t.name])}
                      disabled={installing || busy}
                      className="flex items-center gap-1.5 rounded-xl border border-white/15 bg-white/10 px-3 py-1.5 text-xs font-medium text-zinc-100 transition hover:bg-white/15 active:scale-95 disabled:cursor-not-allowed disabled:opacity-40"
                    >
                      {isActive ? <Loader2 size={13} className="animate-spin" /> : <RefreshCw size={13} />}
                      Actualizar
                    </button>
                  ) : (
                    <button
                      onClick={() => onInstall(false, [t.name])}
                      disabled={installing || busy}
                      className="grad-bg flex items-center gap-1.5 rounded-xl px-3.5 py-1.5 text-xs font-semibold text-white shadow-lg transition hover:brightness-110 active:scale-95 disabled:cursor-not-allowed disabled:opacity-40"
                    >
                      {isActive ? <Loader2 size={13} className="animate-spin" /> : <Download size={13} />}
                      Instalar
                    </button>
                  )}
                </div>
              </div>
            </div>
          );
        })}
      </div>

      {/* Carpeta de binarios */}
      {binDir && (
        <div className="glass flex items-center justify-between gap-3 rounded-2xl px-4 py-3">
          <div className="min-w-0 flex-1">
            <div className="text-[10px] font-semibold uppercase tracking-wider text-zinc-500">
              Carpeta de componentes de la app
            </div>
            <div className="selectable truncate font-mono text-xs text-zinc-300" title={binDir}>
              {binDir}
            </div>
          </div>
          <button
            onClick={() => api.openFolder(binDir)}
            className="flex shrink-0 items-center gap-1.5 rounded-xl border border-white/10 bg-white/5 px-3 py-1.5 text-xs font-medium text-zinc-200 transition hover:bg-white/10"
          >
            <FolderOpen size={13} />
            Abrir carpeta
          </button>
        </div>
      )}
    </div>
  );
}
