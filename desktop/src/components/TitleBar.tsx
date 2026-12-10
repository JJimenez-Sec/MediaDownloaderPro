import { getCurrentWindow } from "@tauri-apps/api/window";
import { Minus, Square, X, Download } from "lucide-react";

const btn =
  "h-full w-12 grid place-items-center text-zinc-400 hover:text-white transition-colors";

export default function TitleBar() {
  const w = getCurrentWindow();
  return (
    <div className="relative z-20 flex h-10 shrink-0 items-center border-b border-white/5 bg-black/20 backdrop-blur-xl">
      <div data-tauri-drag-region className="flex h-full flex-1 items-center gap-2.5 pl-4">
        <div className="grad-bg grid h-5 w-5 place-items-center rounded-md pointer-events-none">
          <Download size={12} strokeWidth={3} className="text-white" />
        </div>
        <span data-tauri-drag-region className="text-[12px] font-medium tracking-wide text-zinc-300">
          Media Downloader <span className="grad-text font-semibold">Pro</span>
        </span>
      </div>
      <div className="flex h-full">
        <button className={`${btn} hover:bg-white/10`} onClick={() => w.minimize()} aria-label="Minimizar">
          <Minus size={15} />
        </button>
        <button className={`${btn} hover:bg-white/10`} onClick={() => w.toggleMaximize()} aria-label="Maximizar">
          <Square size={11} />
        </button>
        <button className={`${btn} hover:bg-red-500`} onClick={() => w.close()} aria-label="Cerrar">
          <X size={16} />
        </button>
      </div>
    </div>
  );
}
