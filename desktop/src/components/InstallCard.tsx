import { CheckCircle2, Loader2, PackageOpen, XCircle } from "lucide-react";
import { DepsProgress, ToolStatus, fmtBytes, fmtEta } from "../lib/api";
import ProgressBar from "./ProgressBar";

interface Props {
  tools: ToolStatus[];
  installing: boolean;
  progress: DepsProgress | null;
  onInstall: () => void;
  error: string | null;
  binDir?: string;
}

export function ToolPills({ tools, onClick }: { tools: ToolStatus[]; onClick?: () => void }) {
  const pills = tools.map((t) => (
    <div
      key={t.name}
      title={t.path ?? "No instalado"}
      className={`flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-medium transition-colors ${
        t.installed
          ? "border-emerald-400/20 bg-emerald-400/[0.07] text-emerald-300"
          : "border-amber-400/25 bg-amber-400/[0.07] text-amber-300"
      }`}
    >
      <span
        className={`h-1.5 w-1.5 rounded-full ${t.installed ? "bg-emerald-400" : "bg-amber-400"}`}
        style={t.installed ? undefined : { animation: "pulseDot 1.4s infinite" }}
      />
      {t.name}
    </div>
  ));

  if (onClick) {
    return (
      <button
        type="button"
        onClick={onClick}
        title="Gestionar componentes"
        className="flex items-center gap-2 rounded-full transition hover:brightness-110 active:scale-[.98]"
      >
        {pills}
      </button>
    );
  }
  return <div className="flex items-center gap-2">{pills}</div>;
}

export default function InstallCard({ tools, installing, progress, onInstall, error, binDir }: Props) {
  const missing = tools.filter((t) => !t.installed).map((t) => t.name);
  if (missing.length === 0 && !installing) return null;

  return (
    <div className="glass animate-fade-up rounded-2xl p-4">
      <div className="flex items-center gap-4">
        <div className="grad-bg grid h-11 w-11 shrink-0 place-items-center rounded-xl">
          {installing ? <Loader2 className="animate-spin" size={20} /> : <PackageOpen size={20} />}
        </div>
        <div className="min-w-0 flex-1">
          <div className="text-sm font-semibold">
            {installing ? progress?.phase || "Preparando instalación…" : "Faltan componentes necesarios"}
          </div>
          <div className="truncate text-xs text-zinc-400">
            {installing
              ? progress && progress.total > 0
                ? `${fmtBytes(progress.downloaded)} / ${fmtBytes(progress.total)}  ·  ${fmtBytes(progress.speed)}/s${
                    progress.eta != null ? `  ·  ETA ${fmtEta(progress.eta)}` : ""
                  }`
                : binDir
                  ? `Descargando en ${binDir}`
                  : "Descargando componentes…"
              : `Se instalarán automáticamente: ${missing.join(", ")}`}
          </div>
        </div>
        {!installing && (
          <button
            onClick={onInstall}
            className="grad-bg rounded-xl px-4 py-2 text-sm font-semibold text-white shadow-lg transition hover:brightness-110 active:scale-95"
          >
            Instalar ahora
          </button>
        )}
        {installing && (
          <div className="w-14 text-right text-lg font-semibold tabular-nums">
            {Math.round(progress?.overall ?? 0)}%
          </div>
        )}
      </div>
      {installing && (
        <div className="mt-3">
          <ProgressBar percent={progress?.overall ?? null} />
        </div>
      )}
      {error && (
        <div className="mt-3 flex items-center gap-2 text-xs text-red-300">
          <XCircle size={14} /> {error}
        </div>
      )}
      {!installing && !error && missing.length === 0 && (
        <div className="mt-2 flex items-center gap-2 text-xs text-emerald-300">
          <CheckCircle2 size={14} /> Todo instalado
        </div>
      )}
    </div>
  );
}
