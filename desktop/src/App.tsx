import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { open as pickFolder } from "@tauri-apps/plugin-dialog";
import { readText } from "@tauri-apps/plugin-clipboard-manager";
import {
  AlertTriangle, ArrowRightLeft, AudioLines, ClipboardPaste, Disc3, Globe, Link2, ListPlus,
  Loader2, Package, Sparkles, Square, Video, X, Zap, Download, Folder,
} from "lucide-react";
import QueueList, { QueueItem } from "./components/QueueList";
import TitleBar from "./components/TitleBar";
import InstallCard, { ToolPills } from "./components/InstallCard";
import ComponentsTab from "./components/ComponentsTab";
import ConvertTab, { ConvertItem } from "./components/ConvertTab";
import ProgressBar from "./components/ProgressBar";
import LogDrawer from "./components/LogDrawer";
import {
  AUDIO_FORMATS, AudioBitrate, AudioConvertFormat, COPY_COMPATIBLE_FORMATS, Config, ConvertDone,
  ConvertProgress, ConvertRequest, DepsProgress, DownloadDone, DownloadProgress, Engine, LogLine,
  MediaInfo, Mode, ToolStatus, VideoConvertFormat, VideoQuality, VideoResolution, api, fmtDuration, on,
} from "./lib/api";

type Phase = "idle" | "analyzing" | "ready" | "error";
type RunPhase = "idle" | "downloading" | "processing";
type Tab = "download" | "convert" | "components";

const DEFAULT_CFG: Config = {
  output_dir: "", mode: "Video", audio_format: "MP3", video_quality: "", embed_thumbnail: true,
};

export default function App() {
  const [tab, setTab] = useState<Tab>("download");
  const [cfg, setCfg] = useState<Config>(DEFAULT_CFG);
  const [tools, setTools] = useState<ToolStatus[]>([]);
  const [versions, setVersions] = useState<Record<string, string | null>>({});
  const [loadingVersions, setLoadingVersions] = useState(false);
  const [binDir, setBinDir] = useState("");
  const [installing, setInstalling] = useState(false);
  const [depsProg, setDepsProg] = useState<DepsProgress | null>(null);
  const [depsErr, setDepsErr] = useState<string | null>(null);

  const [url, setUrl] = useState("");
  const [engine, setEngine] = useState<Engine | null>(null);
  const [info, setInfo] = useState<MediaInfo | null>(null);
  const [phase, setPhase] = useState<Phase>("idle");
  const [prog, setProg] = useState<DownloadProgress | null>(null);
  const [queue, setQueue] = useState<QueueItem[]>([]);
  const [runPhase, setRunPhase] = useState<RunPhase>("idle");
  const [currentId, setCurrentId] = useState<string | null>(null);
  const currentRef = useRef<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [logs, setLogs] = useState<LogLine[]>([]);
  const cfgLoaded = useRef(false);

  // ---- estado del convertidor
  const [convertItems, setConvertItems] = useState<ConvertItem[]>([]);
  const [converting, setConverting] = useState(false);
  const [convertCurrentId, setConvertCurrentId] = useState<string | null>(null);
  const convertCurrentRef = useRef<string | null>(null);
  const convertReqRef = useRef<Record<string, ConvertRequest>>({});
  const [convertProg, setConvertProg] = useState<ConvertProgress | null>(null);
  const [convertMode, setConvertMode] = useState<Mode>("Video");
  const [convertVideoFmt, setConvertVideoFmt] = useState<VideoConvertFormat>("MP4");
  const [convertAudioFmt, setConvertAudioFmt] = useState<AudioConvertFormat>("MP3");
  const [convertVideoQuality, setConvertVideoQuality] = useState<VideoQuality>("high");
  const [convertVideoRes, setConvertVideoRes] = useState<VideoResolution>("");
  const [convertAudioBitrate, setConvertAudioBitrate] = useState<AudioBitrate>("192k");
  const [convertOutDir, setConvertOutDir] = useState("");

  const toolsOk = tools.length > 0 && tools.every((t) => t.installed);
  const ffmpegInstalled = !!tools.find((t) => t.name === "ffmpeg")?.installed;
  const missingCount = tools.filter((t) => !t.installed).length;
  const spotify = engine === "spotdl";
  const mode: Mode = spotify ? "Audio" : cfg.mode;
  const busy = runPhase !== "idle";
  const current = queue.find((q) => q.id === currentId) ?? null;
  const pendingCount = queue.filter((q) => q.status === "pending").length;

  const refreshTools = useCallback(async () => setTools(await api.toolsStatus()), []);
  const refreshVersions = useCallback(async () => {
    setLoadingVersions(true);
    try {
      setVersions(await api.toolsVersions());
    } catch {
      /* ignorar error al consultar versiones */
    } finally {
      setLoadingVersions(false);
    }
  }, []);

  // ---- carga inicial + eventos
  useEffect(() => {
    api.getConfig().then((c) => { setCfg(c); cfgLoaded.current = true; });
    api.binDir().then(setBinDir).catch(() => {});
    refreshTools();
    const un = [
      on<DepsProgress>("deps-progress", setDepsProg),
      on<LogLine>("log-line", (l) => setLogs((p) => [...p.slice(-499), l])),
      on<DownloadProgress>("download-progress", (p) => {
        setProg(p);
        setRunPhase(p.stage === "processing" ? "processing" : "downloading");
      }),
      on<DownloadDone>("download-done", (d) => {
        const id = currentRef.current;
        currentRef.current = null;
        setQueue((q) => q.map((it) => it.id !== id ? it : {
          ...it,
          status: d.ok ? "done" : d.cancelled ? "cancelled" : "error",
          error: d.error ?? undefined,
          path: d.path,
          out_dir: d.out_dir,
        }));
        setProg(null);
        setRunPhase("idle");
        setCurrentId(null);
      }),
      on<ConvertProgress>("convert-progress", setConvertProg),
      on<ConvertDone>("convert-done", (d) => {
        const id = convertCurrentRef.current;
        convertCurrentRef.current = null;
        setConvertItems((prev) =>
          prev.map((it) =>
            it.id !== id
              ? it
              : {
                  ...it,
                  status: d.ok ? "done" : d.cancelled ? "cancelled" : "error",
                  error: d.error ?? undefined,
                  outPath: d.path,
                  outDir: d.out_dir,
                },
          ),
        );
        setConvertProg(null);
        setConverting(false);
        setConvertCurrentId(null);
      }),
    ];
    return () => { un.forEach((p) => p.then((f) => f())); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // ---- actualizar versiones al abrir pestaña Componentes
  useEffect(() => {
    if (tab === "components") {
      refreshTools();
      refreshVersions();
    }
  }, [tab, refreshTools, refreshVersions]);

  // ---- persistencia de preferencias
  useEffect(() => {
    if (cfgLoaded.current && cfg.output_dir) api.saveConfig(cfg);
  }, [cfg]);

  // ---- detección de motor + análisis de calidad máxima (debounce)
  useEffect(() => {
    setInfo(null);
    setError(null);
    const u = url.trim();
    if (!u) { setEngine(null); setPhase("idle"); return; }
    let cancelled = false;
    api.detectEngine(u).then((e) => {
      if (cancelled) return;
      setEngine(e);
      if (!e) { setPhase("idle"); return; }
      if (e === "spotdl") { setPhase("ready"); return; }
      if (!tools.find((t) => t.name === "yt-dlp")?.installed) { setPhase("ready"); return; }
      setPhase("analyzing");
      const timer = setTimeout(() => {
        api.analyze(u)
          .then((i) => { if (!cancelled) { setInfo(i); setPhase("ready"); } })
          .catch((err) => { if (!cancelled) { setError(String(err)); setPhase("error"); } });
      }, 350);
      cancelRef.current = () => clearTimeout(timer);
    });
    return () => { cancelled = true; cancelRef.current?.(); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [url, tools.find((t) => t.name === "yt-dlp")?.installed]);
  const cancelRef = useRef<(() => void) | null>(null);

  const qualityOptions = info?.video_options ?? [];
  const selectedQuality = useMemo(
    () => qualityOptions.find((q) => q.selector === cfg.video_quality) ?? qualityOptions[0],
    [qualityOptions, cfg.video_quality],
  );

  // ---- acciones
  const install = async (force = false, targetTools?: string[]) => {
    setInstalling(true); setDepsErr(null); setDepsProg(null);
    try { await api.install(force, targetTools); } catch (e) { setDepsErr(String(e)); }
    setInstalling(false);
    await refreshTools();
    await refreshVersions();
  };

  const paste = async () => {
    try { const t = await readText(); if (t) setUrl(t.trim()); } catch { /* sin permiso */ }
  };

  const chooseFolder = async () => {
    const dir = await pickFolder({ directory: true, defaultPath: cfg.output_dir });
    if (typeof dir === "string") setCfg((c) => ({ ...c, output_dir: dir }));
  };

  // Añade a la cola (la cola arranca sola si no hay nada en curso)
  const addToQueue = () => {
    if (!engine) return;
    const u = url.trim();
    const quality = selectedQuality?.label.split(" · ")[0] ?? "Máxima";
    const item: QueueItem = {
      id: crypto.randomUUID(), url: u, title: info?.title || u, engine, mode,
      audio_format: cfg.audio_format,
      video_selector: mode === "Video" ? selectedQuality?.selector ?? "" : "",
      detail: mode === "Video" ? `Vídeo · ${quality}` : `Audio · ${cfg.audio_format}`,
      out_dir: cfg.output_dir, embed_thumbnail: cfg.embed_thumbnail, status: "pending",
    };
    setQueue((q) => [...q, item]);
    setUrl("");
  };

  // Procesa la cola de descargas de forma secuencial
  useEffect(() => {
    if (currentRef.current || !toolsOk) return;
    const next = queue.find((q) => q.status === "pending");
    if (!next) return;
    currentRef.current = next.id;
    setCurrentId(next.id);
    setRunPhase("downloading");
    setProg({ percent: null, speed: "", eta: "", phase: "Conectando…", stage: "connecting", item: "" });
    setQueue((q) => q.map((it) => (it.id === next.id ? { ...it, status: "running" } : it)));
    api.start({
      url: next.url, mode: next.mode, audio_format: next.audio_format,
      video_selector: next.video_selector, out_dir: next.out_dir, embed_thumbnail: next.embed_thumbnail,
    }).catch((e) => {
      currentRef.current = null;
      setQueue((q) => q.map((it) => (it.id === next.id ? { ...it, status: "error", error: String(e) } : it)));
      setRunPhase("idle");
      setCurrentId(null);
    });
  }, [queue, currentId, toolsOk]);

  const cancelAll = () => {
    setQueue((q) => q.map((it) => (it.status === "pending" ? { ...it, status: "cancelled" } : it)));
    if (currentRef.current) api.cancel();
  };

  // ---- acciones del convertidor
  const addConvertFiles = (paths: string[]) => {
    const newEntries = paths.map((p) => {
      const id = crypto.randomUUID();
      const name = p.split(/[/\\]/).pop() || p;
      return {
        id,
        item: {
          id,
          path: p,
          name,
          size: 0,
          duration: null,
          summary: "Analizando…",
          status: (converting ? "pending" : "ready") as ConvertItem["status"],
        },
      };
    });
    setConvertItems((prev) => [...prev, ...newEntries.map((e) => e.item)]);
    for (const { id, item } of newEntries) {
      api.probeMedia(item.path)
        .then((m) => {
          const parts: string[] = [];
          if (m.has_video) {
            if (m.height) parts.push(`${m.height}p`);
            if (m.video_codec) parts.push(m.video_codec);
          }
          if (m.has_audio && m.audio_codec) parts.push(m.audio_codec);
          setConvertItems((prev) =>
            prev.map((it) =>
              it.id !== id
                ? it
                : {
                    ...it,
                    name: m.name || it.name,
                    size: m.size,
                    duration: m.duration,
                    summary: parts.join(" · ") || (m.has_video ? "Vídeo" : m.has_audio ? "Audio" : "Archivo"),
                  },
            ),
          );
        })
        .catch(() => {
          setConvertItems((prev) =>
            prev.map((it) => (it.id !== id ? it : { ...it, summary: "" })),
          );
        });
    }
  };

  const buildCurrentConvertReq = (inputPath: string): ConvertRequest => {
    const format = convertMode === "Video" ? convertVideoFmt : convertAudioFmt;
    const video_quality: VideoQuality =
      convertMode === "Video" && convertVideoQuality === "copy" && !COPY_COMPATIBLE_FORMATS.has(convertVideoFmt)
        ? "high"
        : convertVideoQuality;
    return {
      input_path: inputPath,
      out_dir: convertOutDir,
      mode: convertMode,
      format,
      video_quality,
      video_resolution: convertVideoRes,
      audio_bitrate: convertAudioBitrate,
    };
  };

  const startConvertBatch = () => {
    setConvertItems((prev) =>
      prev.map((it) => {
        if (it.status !== "ready") return it;
        const req = buildCurrentConvertReq(it.path);
        convertReqRef.current[it.id] = req;
        return { ...it, status: "pending", targetLabel: req.format };
      }),
    );
  };

  const cancelConvertBatch = () => {
    setConvertItems((prev) =>
      prev.map((it) => (it.status === "pending" ? { ...it, status: "cancelled" } : it)),
    );
    if (convertCurrentRef.current) api.cancelConvert();
  };

  // Procesa la cola de conversión de forma secuencial
  useEffect(() => {
    if (convertCurrentRef.current || !ffmpegInstalled) return;
    const next = convertItems.find((it) => it.status === "pending");
    if (!next) return;
    const req = convertReqRef.current[next.id] ?? buildCurrentConvertReq(next.path);
    convertCurrentRef.current = next.id;
    setConvertCurrentId(next.id);
    setConverting(true);
    setConvertProg({ percent: null, speed: "", eta: "", phase: "Iniciando conversión…" });
    setConvertItems((prev) =>
      prev.map((it) => (it.id === next.id ? { ...it, status: "running", targetLabel: req.format } : it)),
    );
    api.startConvert(req).catch((e) => {
      convertCurrentRef.current = null;
      setConvertItems((prev) =>
        prev.map((it) => (it.id === next.id ? { ...it, status: "error", error: String(e) } : it)),
      );
      setConvertProg(null);
      setConverting(false);
      setConvertCurrentId(null);
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [convertItems, convertCurrentId, ffmpegInstalled]);

  const canAdd = !!engine && toolsOk && !installing && (phase === "ready" || phase === "error") && !!cfg.output_dir;
  const dataEngine = engine ?? "none";
  const tabIndex = tab === "download" ? 0 : tab === "convert" ? 1 : 2;

  // ---- UI
  return (
    <div data-engine={dataEngine} className="bg-blobs relative flex h-full flex-col overflow-hidden">
      <TitleBar />

      <main className="relative z-10 mx-auto flex w-full max-w-[760px] flex-1 flex-col gap-4 overflow-y-auto px-6 py-5">
        {/* Cabecera */}
        <header className="flex items-center justify-between">
          <div>
            {tab === "convert" ? (
              <>
                <h1 className="text-2xl font-semibold tracking-tight">
                  Convierte <span className="grad-text">vídeo y audio</span>
                </h1>
                <p className="text-xs text-zinc-500">Transforma archivos locales con FFmpeg en segundos</p>
              </>
            ) : tab === "components" ? (
              <>
                <h1 className="text-2xl font-semibold tracking-tight">
                  Gestiona <span className="grad-text">componentes</span>
                </h1>
                <p className="text-xs text-zinc-500">Instala, comprueba versiones y actualiza los motores</p>
              </>
            ) : (
              <>
                <h1 className="text-2xl font-semibold tracking-tight">
                  Descarga <span className="grad-text">lo que quieras</span>
                </h1>
                <p className="text-xs text-zinc-500">Pega un enlace · detectamos la mejor calidad por ti</p>
              </>
            )}
          </div>
          <ToolPills tools={tools} onClick={() => setTab("components")} />
        </header>

        {/* Pestañas */}
        <nav className="glass relative grid grid-cols-3 rounded-2xl p-1">
          <div
            className="grad-bg absolute inset-y-1 w-[calc((100%-8px)/3)] rounded-xl shadow-lg transition-transform duration-300 ease-[cubic-bezier(.3,1.3,.5,1)]"
            style={{ transform: `translateX(${tabIndex * 100}%)`, left: 4 }}
          />
          <button
            onClick={() => setTab("download")}
            className={`relative z-10 flex items-center justify-center gap-2 py-2 text-xs font-semibold transition-colors ${
              tab === "download" ? "text-white" : "text-zinc-400 hover:text-zinc-200"
            }`}
          >
            {busy ? <Loader2 size={14} className="animate-spin" /> : <Download size={14} />}
            Descargar
          </button>
          <button
            onClick={() => setTab("convert")}
            className={`relative z-10 flex items-center justify-center gap-2 py-2 text-xs font-semibold transition-colors ${
              tab === "convert" ? "text-white" : "text-zinc-400 hover:text-zinc-200"
            }`}
          >
            {converting ? <Loader2 size={14} className="animate-spin" /> : <ArrowRightLeft size={14} />}
            Convertidor
          </button>
          <button
            onClick={() => setTab("components")}
            className={`relative z-10 flex items-center justify-center gap-2 py-2 text-xs font-semibold transition-colors ${
              tab === "components" ? "text-white" : "text-zinc-400 hover:text-zinc-200"
            }`}
          >
            {installing ? <Loader2 size={14} className="animate-spin" /> : <Package size={14} />}
            Componentes
            {!installing && missingCount > 0 && (
              <span
                className="h-2 w-2 rounded-full bg-amber-400"
                style={{ animation: "pulseDot 1.4s infinite" }}
              />
            )}
          </button>
        </nav>

        {tab === "components" ? (
          <ComponentsTab
            tools={tools}
            versions={versions}
            loadingVersions={loadingVersions}
            binDir={binDir}
            installing={installing}
            busy={busy || converting}
            progress={depsProg}
            error={depsErr}
            onInstall={install}
            onRefresh={() => { refreshTools(); refreshVersions(); }}
          />
        ) : tab === "convert" ? (
          <ConvertTab
            items={convertItems}
            ffmpegInstalled={ffmpegInstalled}
            installing={installing}
            converting={converting}
            currentId={convertCurrentId}
            progress={convertProg}
            mode={convertMode}
            videoFormat={convertVideoFmt}
            audioFormat={convertAudioFmt}
            videoQuality={convertVideoQuality}
            videoResolution={convertVideoRes}
            audioBitrate={convertAudioBitrate}
            outDir={convertOutDir}
            onAddFiles={addConvertFiles}
            onRemoveItem={(id) => {
              delete convertReqRef.current[id];
              setConvertItems((prev) => prev.filter((it) => it.id !== id));
            }}
            onClearFinished={() =>
              setConvertItems((prev) =>
                prev.filter((it) => it.status === "ready" || it.status === "pending" || it.status === "running"),
              )
            }
            onModeChange={setConvertMode}
            onVideoFormatChange={(f) => {
              setConvertVideoFmt(f);
              if (!COPY_COMPATIBLE_FORMATS.has(f) && convertVideoQuality === "copy") {
                setConvertVideoQuality("high");
              }
            }}
            onAudioFormatChange={setConvertAudioFmt}
            onVideoQualityChange={setConvertVideoQuality}
            onVideoResolutionChange={setConvertVideoRes}
            onAudioBitrateChange={setConvertAudioBitrate}
            onOutDirChange={setConvertOutDir}
            onStartConvert={startConvertBatch}
            onCancelConvert={cancelConvertBatch}
            onOpenComponents={() => setTab("components")}
          />
        ) : (
          <>
            <InstallCard tools={tools} installing={installing} progress={depsProg} onInstall={() => install(false)} error={depsErr} binDir={binDir} />

        {/* Barra URL */}
        <div className="glass glow-ring flex items-center gap-2 rounded-2xl p-2 pl-4 transition-all">
          <Link2 size={18} className="shrink-0 text-zinc-500" />
          <input
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            spellCheck={false}
            placeholder="https://youtube.com/watch?v=…  o  open.spotify.com/track/…"
            className="h-11 min-w-0 flex-1 bg-transparent text-[15px] outline-none placeholder:text-zinc-600"
          />
          {engine && (
            <span
              key={engine}
              className="animate-pop grad-bg flex shrink-0 items-center gap-1.5 rounded-full px-3 py-1 text-xs font-semibold text-white shadow-lg"
            >
              {spotify ? <Disc3 size={13} /> : <Globe size={13} />}
              {spotify ? "Spotify · spotdl" : "Web · yt-dlp"}
            </span>
          )}
          {url ? (
            <button onClick={() => setUrl("")} className="grid h-9 w-9 place-items-center rounded-xl text-zinc-400 transition hover:bg-white/10 hover:text-white" title="Borrar">
              <X size={16} />
            </button>
          ) : (
            <button onClick={paste} className="flex h-9 items-center gap-2 rounded-xl bg-white/10 px-3 text-xs font-medium text-zinc-200 transition hover:bg-white/15 active:scale-95">
              <ClipboardPaste size={14} /> Pegar
            </button>
          )}
        </div>

        {/* Info del medio */}
        {phase === "analyzing" && (
          <div className="glass animate-fade-up flex items-center gap-3 rounded-2xl px-4 py-3 text-sm text-zinc-300">
            <Loader2 size={16} className="animate-spin" /> Analizando calidad máxima disponible…
          </div>
        )}
        {info && (
          <div className="glass animate-fade-up flex items-center gap-4 rounded-2xl p-3">
            {info.thumbnail ? (
              <img src={info.thumbnail} alt="" className="h-16 w-28 shrink-0 rounded-lg object-cover" />
            ) : (
              <div className="grad-bg grid h-16 w-28 shrink-0 place-items-center rounded-lg"><Video size={22} /></div>
            )}
            <div className="min-w-0">
              <div className="selectable truncate text-sm font-semibold">{info.title || "Sin título"}</div>
              <div className="truncate text-xs text-zinc-400">
                {[info.uploader, info.duration ? fmtDuration(info.duration) : "", info.is_playlist ? `Lista · ${info.playlist_count} elementos` : ""]
                  .filter(Boolean).join("  ·  ")}
              </div>
            </div>
          </div>
        )}
        {spotify && (
          <div className="glass animate-fade-up flex items-center gap-3 rounded-2xl px-4 py-3 text-sm text-zinc-300">
            <Disc3 size={18} className="grad-text" /> Spotify detectado — se descargará solo audio con spotdl.
          </div>
        )}

        {/* Modo + calidad */}
        <section className="glass rounded-2xl p-4">
          <div className="relative grid grid-cols-2 rounded-xl bg-black/30 p-1">
            <div
              className="grad-bg absolute inset-y-1 w-[calc(50%-4px)] rounded-lg shadow-lg transition-transform duration-300 ease-[cubic-bezier(.3,1.3,.5,1)]"
              style={{ transform: mode === "Audio" ? "translateX(calc(100% + 0px))" : "translateX(0)", left: 4 }}
            />
            {(["Video", "Audio"] as Mode[]).map((m) => (
              <button
                key={m}
                disabled={spotify && m === "Video"}
                onClick={() => setCfg((c) => ({ ...c, mode: m }))}
                className={`relative z-10 flex items-center justify-center gap-2 py-2.5 text-sm font-semibold transition-colors disabled:cursor-not-allowed ${
                  mode === m ? "text-white" : "text-zinc-400 hover:text-zinc-200 disabled:opacity-40"
                }`}
              >
                {m === "Video" ? <Video size={16} /> : <AudioLines size={16} />} {m}
              </button>
            ))}
          </div>

          <div className="mt-4 flex flex-wrap items-center gap-3">
            <div className="grad-bg flex items-center gap-1.5 rounded-lg px-2.5 py-1 text-xs font-bold text-white">
              <Sparkles size={13} /> MÁXIMA
            </div>
            <div className="selectable text-sm text-zinc-200">
              {mode === "Video"
                ? selectedQuality?.label ?? (info ? "" : "Se detectará al pegar un enlace")
                : spotify
                  ? `Audio ${cfg.audio_format} · hasta 320 kbps`
                  : info
                    ? `Fuente: ${info.audio_best}${info.audio_lossless ? " (lossless)" : ""}`
                    : "Mejor audio disponible"}
            </div>
          </div>

          {mode === "Video" && qualityOptions.length > 1 && (
            <div className="mt-3 flex flex-wrap gap-1.5">
              {qualityOptions.map((q, i) => {
                const active = selectedQuality?.selector === q.selector;
                return (
                  <button key={q.selector} onClick={() => setCfg((c) => ({ ...c, video_quality: i === 0 ? "" : q.selector }))}
                    className={`rounded-lg border px-2.5 py-1 text-xs transition ${
                      active ? "border-transparent bg-white/15 text-white" : "border-white/10 text-zinc-400 hover:border-white/25 hover:text-zinc-200"
                    }`}>
                    {i === 0 ? "★ " : ""}{q.label.split(" · ")[0]}
                  </button>
                );
              })}
            </div>
          )}
          {mode === "Audio" && (
            <div className="mt-3 flex flex-wrap gap-1.5">
              {AUDIO_FORMATS.map((f) => (
                <button key={f} onClick={() => setCfg((c) => ({ ...c, audio_format: f }))}
                  className={`rounded-lg border px-3 py-1 text-xs font-medium transition ${
                    cfg.audio_format === f ? "border-transparent bg-white/15 text-white" : "border-white/10 text-zinc-400 hover:border-white/25 hover:text-zinc-200"
                  }`}>
                  {f}
                </button>
              ))}
            </div>
          )}
        </section>

        {/* Carpeta destino */}
        <button
          onClick={chooseFolder}
          className="glass group flex items-center gap-3 rounded-2xl px-4 py-3 text-left transition hover:border-white/20"
        >
          <Folder size={18} className="text-zinc-400 transition group-hover:text-white" />
          <div className="min-w-0 flex-1">
            <div className="text-[10px] font-semibold uppercase tracking-wider text-zinc-500">Guardar en (nuevas descargas)</div>
            <div className="selectable truncate text-sm text-zinc-200">{cfg.output_dir || "…"}</div>
          </div>
          <span className="text-xs text-zinc-500 transition group-hover:text-zinc-200">Cambiar</span>
        </button>

        {/* Progreso de la descarga actual */}
        {busy && (
          <section className="glass animate-fade-up rounded-2xl p-4">
            <div className="mb-1 truncate text-xs text-zinc-500">
              {current?.title}{pendingCount > 0 ? `  ·  ${pendingCount} en cola` : ""}
            </div>
            <div className="mb-2 flex items-end justify-between">
              <div className="flex items-center gap-2 text-sm font-medium">
                <Loader2 size={16} className="animate-spin" />
                {prog?.phase}
                {prog?.item && <span className="text-xs text-zinc-500">[{prog.item}]</span>}
              </div>
              <div className="grad-text text-2xl font-bold tabular-nums">
                {prog?.percent != null ? `${prog.percent.toFixed(1)}%` : "…"}
              </div>
            </div>
            <ProgressBar percent={runPhase === "processing" ? null : prog?.percent ?? null} active />
            <div className="mt-2 flex items-center justify-between text-xs text-zinc-400">
              <div className="flex gap-4">
                {prog?.speed && <span className="flex items-center gap-1"><Zap size={12} /> {prog.speed}</span>}
                {prog?.eta && <span>ETA {prog.eta}</span>}
              </div>
              <button onClick={() => api.cancel()}
                className="flex items-center gap-1.5 rounded-lg border border-red-400/30 bg-red-500/10 px-2.5 py-1 font-medium text-red-200 transition hover:bg-red-500/20">
                <Square size={10} fill="currentColor" /> Cancelar esta
              </button>
            </div>
          </section>
        )}

        {phase === "error" && error && (
          <div className="animate-fade-up flex items-start gap-3 rounded-2xl border border-red-500/25 bg-red-500/10 px-4 py-3 text-sm text-red-200">
            <AlertTriangle size={16} className="mt-0.5 shrink-0" /> <span className="selectable">{error}</span>
          </div>
        )}

        <QueueList
          items={queue}
          onRemove={(id) => setQueue((q) => q.filter((i) => i.id !== id))}
          onClearFinished={() => setQueue((q) => q.filter((i) => i.status === "pending" || i.status === "running"))}
          onCancelAll={cancelAll}
        />

        {/* Acción principal */}
        <div className="mt-auto flex gap-3 pt-1">
          <button disabled={!canAdd} onClick={addToQueue}
            className="grad-bg group relative flex h-14 flex-1 items-center justify-center gap-2.5 overflow-hidden rounded-2xl text-[15px] font-semibold text-white shadow-[0_10px_40px_-10px_var(--a1)] transition hover:brightness-110 active:scale-[.98] disabled:cursor-not-allowed disabled:opacity-35 disabled:shadow-none">
            {phase === "analyzing" ? <Loader2 size={18} className="animate-spin" /> : busy ? <ListPlus size={18} /> : <Download size={18} className="transition-transform group-hover:translate-y-0.5" />}
            {phase === "analyzing" ? "Analizando…" : !toolsOk ? "Instala los componentes primero" : busy ? "Añadir a la cola" : mode === "Video" ? "Descargar vídeo" : `Descargar audio ${cfg.audio_format}`}
          </button>
        </div>
          </>
        )}
      </main>

      <LogDrawer lines={logs} onClear={() => setLogs([])} />
    </div>
  );
}
