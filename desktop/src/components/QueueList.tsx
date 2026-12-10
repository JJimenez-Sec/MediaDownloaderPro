import { AlertTriangle, CheckCircle2, Clock, FolderOpen, Loader2, Slash, Trash2, X } from "lucide-react";
import { Engine, Mode, api } from "../lib/api";

export interface QueueItem {
  id: string;
  url: string;
  title: string;
  engine: Engine;
  mode: Mode;
  audio_format: string;
  video_selector: string;
  detail: string;
  out_dir: string;
  embed_thumbnail: boolean;
  status: "pending" | "running" | "done" | "error" | "cancelled";
  error?: string;
  path?: string | null;
}

interface Props {
  items: QueueItem[];
  onRemove: (id: string) => void;
  onClearFinished: () => void;
  onCancelAll: () => void;
}

const icon = (s: QueueItem["status"]) => {
  switch (s) {
    case "running": return <Loader2 size={15} className="animate-spin text-white" />;
    case "done": return <CheckCircle2 size={15} className="text-emerald-400" />;
    case "error": return <AlertTriangle size={15} className="text-red-400" />;
    case "cancelled": return <Slash size={15} className="text-zinc-500" />;
    default: return <Clock size={15} className="text-zinc-500" />;
  }
};

export default function QueueList({ items, onRemove, onClearFinished, onCancelAll }: Props) {
  if (items.length === 0) return null;
  const pending = items.filter((i) => i.status === "pending").length;
  const finished = items.some((i) => ["done", "error", "cancelled"].includes(i.status));

  return (
    <section className="glass animate-fade-up rounded-2xl p-3">
      <div className="mb-2 flex items-center justify-between px-1">
        <div className="text-xs font-semibold uppercase tracking-wider text-zinc-400">
          Cola <span className="ml-1 rounded-full bg-white/10 px-1.5 text-[10px] tabular-nums">{items.length}</span>
        </div>
        <div className="flex gap-3 text-xs">
          {pending > 0 && (
            <button onClick={onCancelAll} className="text-zinc-500 transition hover:text-red-300">Cancelar todo</button>
          )}
          {finished && (
            <button onClick={onClearFinished} className="flex items-center gap-1 text-zinc-500 transition hover:text-white">
              <Trash2 size={12} /> Limpiar terminadas
            </button>
          )}
        </div>
      </div>
      <div className="flex max-h-48 flex-col gap-1 overflow-y-auto">
        {items.map((it) => (
          <div key={it.id} className={`flex items-center gap-3 rounded-xl px-3 py-2 ${it.status === "running" ? "bg-white/[0.07]" : "bg-white/[0.02]"}`}>
            {icon(it.status)}
            <div className="min-w-0 flex-1">
              <div className="selectable truncate text-[13px] text-zinc-100">{it.title}</div>
              <div className="truncate text-[11px] text-zinc-500">
                {it.status === "error" ? <span className="text-red-300">{it.error}</span> : it.detail}
              </div>
            </div>
            {it.status === "done" && (
              <button onClick={() => api.openFolder(it.out_dir, it.path)} title="Abrir carpeta"
                className="grid h-7 w-7 place-items-center rounded-lg text-zinc-400 transition hover:bg-white/10 hover:text-white">
                <FolderOpen size={14} />
              </button>
            )}
            {it.status === "pending" && (
              <button onClick={() => onRemove(it.id)} title="Quitar de la cola"
                className="grid h-7 w-7 place-items-center rounded-lg text-zinc-500 transition hover:bg-white/10 hover:text-white">
                <X size={14} />
              </button>
            )}
          </div>
        ))}
      </div>
    </section>
  );
}
