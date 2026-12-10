import { useEffect, useRef, useState } from "react";
import { ChevronUp, Terminal, Trash2 } from "lucide-react";
import { LogLine } from "../lib/api";

const color: Record<string, string> = {
  error: "text-red-400",
  cmd: "text-sky-300",
  setup: "text-emerald-300",
  app: "text-violet-300",
};

export default function LogDrawer({ lines, onClear }: { lines: LogLine[]; onClear: () => void }) {
  const [open, setOpen] = useState(false);
  const end = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (open) end.current?.scrollIntoView({ block: "end" });
  }, [lines, open]);

  return (
    <div className="relative z-10 shrink-0 border-t border-white/5 bg-black/40 backdrop-blur-xl">
      <div className="flex h-9 items-center px-4">
        <button
          onClick={() => setOpen((o) => !o)}
          className="flex flex-1 items-center gap-2 text-xs font-medium text-zinc-400 transition hover:text-white"
        >
          <Terminal size={13} />
          Consola
          <span className="rounded-full bg-white/10 px-1.5 text-[10px] tabular-nums">{lines.length}</span>
          <ChevronUp size={14} className={`ml-1 transition-transform duration-300 ${open ? "rotate-180" : ""}`} />
        </button>
        {open && (
          <button onClick={onClear} className="text-zinc-500 transition hover:text-white" title="Limpiar">
            <Trash2 size={13} />
          </button>
        )}
      </div>
      <div
        className="overflow-hidden transition-[height] duration-300 ease-out"
        style={{ height: open ? 180 : 0 }}
      >
        <div className="selectable h-[180px] overflow-y-auto px-4 pb-3 font-mono text-[11px] leading-relaxed">
          {lines.length === 0 && <div className="text-zinc-600">Sin actividad todavía…</div>}
          {lines.map((l, i) => (
            <div key={i} className="whitespace-pre-wrap break-all text-zinc-400">
              <span className={color[l.source] ?? "text-zinc-500"}>[{l.source}]</span> {l.line}
            </div>
          ))}
          <div ref={end} />
        </div>
      </div>
    </div>
  );
}
