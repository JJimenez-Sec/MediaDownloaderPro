"""Pestaña "Descargar": URL, detección de motor, calidad y opciones extra."""
from __future__ import annotations

import io
import os
import threading
import tkinter as tk
from tkinter import filedialog

import customtkinter as ctk

from core import downloader as dl
from core.downloader import DownloadRequest
from ui.theme import ACCENT, AMBER, GREY, RED, SPOTIFY

SUBS_LABELS = {"Sin subtítulos": "none", "Incrustar en el MP4": "embed", "Archivo .srt": "srt"}
PLAYLIST_LABELS = {"Solo este vídeo": "single", "Lista completa": "all"}


class DownloadTab(ctk.CTkFrame):
    def __init__(self, master, app) -> None:
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.engine: str | None = None
        self.info: dl.MediaInfo | None = None
        self.quality_map: dict[str, str] = {}
        self.token = 0
        self.debounce_id = None
        self.offered_clip = ""
        self._thumb_img = None
        self._build()

    # ----------------------------------------------------------------- interfaz
    def _build(self) -> None:
        cfg = self.app.cfg
        self.columnconfigure(0, weight=1)

        self.clip_frame = ctk.CTkFrame(self, fg_color="#2a3b4d")
        self.clip_lbl = ctk.CTkLabel(self.clip_frame, text="", anchor="w")
        self.clip_lbl.pack(side="left", padx=10, pady=4)
        ctk.CTkButton(self.clip_frame, text="Usar", width=60, height=24, command=self._use_clip
                      ).pack(side="right", padx=8)

        urlf = ctk.CTkFrame(self)
        urlf.grid(row=1, column=0, pady=4, sticky="ew")
        urlf.columnconfigure(0, weight=1)
        self.url_var = tk.StringVar()
        self.url_var.trace_add("write", lambda *_: self._url_changed())
        self.url_entry = ctk.CTkEntry(urlf, textvariable=self.url_var, height=38,
                                      placeholder_text="Pega aquí la URL (YouTube, SoundCloud, TikTok, Spotify…)")
        self.url_entry.grid(row=0, column=0, padx=(12, 6), pady=10, sticky="ew")
        ctk.CTkButton(urlf, text="📋 Pegar", width=90, height=38, command=self.paste
                      ).grid(row=0, column=1, padx=(0, 6))
        self.badge = ctk.CTkLabel(urlf, text="Motor: —", width=130, corner_radius=12,
                                  fg_color="#2b2b2b", text_color=GREY)
        self.badge.grid(row=0, column=2, padx=(0, 12))
        infof = ctk.CTkFrame(urlf, fg_color="transparent")
        infof.grid(row=1, column=0, columnspan=3, padx=12, pady=(0, 8), sticky="ew")
        self.thumb_lbl = ctk.CTkLabel(infof, text="")
        self.info_lbl = ctk.CTkLabel(infof, text="", anchor="w", text_color=GREY, wraplength=680, justify="left")
        self.info_lbl.pack(side="left", padx=(0, 0), fill="x", expand=True)

        opt = ctk.CTkFrame(self)
        opt.grid(row=2, column=0, pady=4, sticky="ew")
        opt.columnconfigure(1, weight=1)
        r = 0
        ctk.CTkLabel(opt, text="Modo").grid(row=r, column=0, padx=12, pady=(10, 4), sticky="w")
        self.mode_btn = ctk.CTkSegmentedButton(opt, values=["Video", "Audio"], command=self._mode_changed)
        self.mode_btn.set(cfg.get("mode", "Video"))
        self.mode_btn.grid(row=r, column=1, padx=12, pady=(10, 4), sticky="w")

        r += 1
        ctk.CTkLabel(opt, text="Calidad").grid(row=r, column=0, padx=12, pady=4, sticky="w")
        self.quality_menu = ctk.CTkOptionMenu(opt, values=["—"], width=380, dynamic_resizing=False)
        self.quality_menu.grid(row=r, column=1, padx=12, pady=4, sticky="w")

        r += 1
        self.fmt_lbl = ctk.CTkLabel(opt, text="Formato")
        self.fmt_lbl.grid(row=r, column=0, padx=12, pady=4, sticky="w")
        fr = ctk.CTkFrame(opt, fg_color="transparent")
        fr.grid(row=r, column=1, padx=12, pady=4, sticky="w")
        self.fmt_menu = ctk.CTkOptionMenu(fr, values=dl.AUDIO_FORMATS, width=110, command=lambda _v: self._save())
        self.fmt_menu.set(cfg.get("audio_format", "MP3"))
        self.aq_menu = ctk.CTkOptionMenu(fr, values=["Máxima (320k / VBR 0)", "192 kbps", "128 kbps"], width=190)
        self.mp4_lbl = ctk.CTkLabel(fr, text="Contenedor: MP4 (ffmpeg)", text_color=GREY)

        r += 1
        self.extra_lbl = ctk.CTkLabel(opt, text="Extras")
        self.extra_lbl.grid(row=r, column=0, padx=12, pady=4, sticky="w")
        ex = ctk.CTkFrame(opt, fg_color="transparent")
        ex.grid(row=r, column=1, padx=12, pady=4, sticky="w")
        self.subs_menu = ctk.CTkOptionMenu(ex, values=list(SUBS_LABELS), width=170, command=lambda _v: self._save())
        inv = {v: k for k, v in SUBS_LABELS.items()}
        self.subs_menu.set(inv.get(cfg.get("subs_mode", "none"), "Sin subtítulos"))
        self.thumb_var = tk.BooleanVar(value=bool(cfg.get("embed_thumbnail", True)))
        self.thumb_chk = ctk.CTkCheckBox(ex, text="Incrustar miniatura / carátula", variable=self.thumb_var,
                                         command=self._save)
        self.subs_menu.pack(side="left")
        self.thumb_chk.pack(side="left", padx=12)

        r += 1
        self.pl_lbl = ctk.CTkLabel(opt, text="Playlist")
        self.pl_lbl.grid(row=r, column=0, padx=12, pady=4, sticky="w")
        pf = ctk.CTkFrame(opt, fg_color="transparent")
        pf.grid(row=r, column=1, padx=12, pady=4, sticky="w")
        self.pl_menu = ctk.CTkOptionMenu(pf, values=list(PLAYLIST_LABELS), width=170, command=self._pl_changed)
        self.pl_menu.pack(side="left")
        self.items_entry = ctk.CTkEntry(pf, width=230, placeholder_text="Elementos: 1-5,8 (opcional)",
                                        state="disabled")
        self.items_entry.pack(side="left", padx=8)

        r += 1
        self.trim_lbl = ctk.CTkLabel(opt, text="Recorte")
        self.trim_lbl.grid(row=r, column=0, padx=12, pady=(4, 10), sticky="w")
        tf = ctk.CTkFrame(opt, fg_color="transparent")
        tf.grid(row=r, column=1, padx=12, pady=(4, 10), sticky="w")
        self.trim_start = ctk.CTkEntry(tf, width=110, placeholder_text="Inicio 0:30")
        self.trim_end = ctk.CTkEntry(tf, width=110, placeholder_text="Fin 1:45")
        self.trim_start.pack(side="left")
        ctk.CTkLabel(tf, text="→").pack(side="left", padx=6)
        self.trim_end.pack(side="left")
        ctk.CTkLabel(tf, text="(opcional)", text_color=GREY).pack(side="left", padx=8)
        self._rows = {"extra": (self.extra_lbl, ex), "pl": (self.pl_lbl, pf), "trim": (self.trim_lbl, tf)}

        dest = ctk.CTkFrame(self)
        dest.grid(row=3, column=0, pady=4, sticky="ew")
        dest.columnconfigure(0, weight=1)
        self.dir_var = tk.StringVar(value=cfg["output_dir"])
        ctk.CTkEntry(dest, textvariable=self.dir_var, state="readonly", height=34
                     ).grid(row=0, column=0, padx=(12, 6), pady=10, sticky="ew")
        ctk.CTkButton(dest, text="📁 Cambiar…", width=110, command=self.choose_dir
                      ).grid(row=0, column=1, padx=(0, 12))

        self.dl_btn = ctk.CTkButton(self, text="⬇  Añadir a la cola y descargar", height=42,
                                    font=ctk.CTkFont(size=15, weight="bold"), command=self.add_to_queue,
                                    state="disabled")
        self.dl_btn.grid(row=4, column=0, pady=8, sticky="ew")
        self._mode_changed(self.mode_btn.get())

    # ------------------------------------------------------------- portapapeles
    def check_clipboard(self) -> None:
        if self.url_var.get().strip():
            return
        try:
            text = self.app.clipboard_get().strip()
        except tk.TclError:
            return
        if text and text != self.offered_clip and dl.is_valid_url(text):
            self.offered_clip = text
            self.clip_lbl.configure(text=f"📋 URL en el portapapeles: {text[:60]}{'…' if len(text) > 60 else ''}")
            self.clip_frame.grid(row=0, column=0, pady=(0, 4), sticky="ew")

    def _use_clip(self) -> None:
        self.url_var.set(self.offered_clip)
        self.clip_frame.grid_remove()

    def paste(self) -> None:
        try:
            self.url_var.set(self.app.clipboard_get().strip())
        except tk.TclError:
            pass

    # ---------------------------------------------------------------- URL / análisis
    def _url_changed(self) -> None:
        url = self.url_var.get().strip()
        self.info = None
        self.token += 1
        self.clip_frame.grid_remove()
        self._set_thumb(None)
        if self.debounce_id:
            self.after_cancel(self.debounce_id)
            self.debounce_id = None
        self.engine = dl.detect_engine(url) if url else None

        if not url:
            self._badge("Motor: —", GREY, "#2b2b2b")
            self.info_lbl.configure(text="", text_color=GREY)
        elif not self.engine:
            self._badge("URL no válida", "white", "#a93226")
            self.info_lbl.configure(text="Introduce una URL completa que empiece por http:// o https://",
                                    text_color=RED)
        elif self.engine == dl.ENGINE_SPOTDL:
            self._badge("Motor: spotdl 🎵", "white", SPOTIFY)
            self.info_lbl.configure(text="Spotify detectado: modo Audio (spotdl busca la mejor coincidencia).",
                                    text_color=GREY)
        else:
            self._badge("Motor: yt-dlp", "white", ACCENT)
            self.info_lbl.configure(text="", text_color=GREY)
            self._schedule_analysis()
        if self.engine == dl.ENGINE_SPOTDL:
            self.mode_btn.set("Audio")
            self.mode_btn.configure(state="disabled")
        else:
            self.mode_btn.configure(state="normal")
        self._mode_changed(self.mode_btn.get())

    def _badge(self, text, fg, bg) -> None:
        self.badge.configure(text=text, text_color=fg, fg_color=bg)

    def _schedule_analysis(self) -> None:
        if not self.app.tools.get("yt-dlp"):
            self.info_lbl.configure(text="Instala yt-dlp para analizar la URL.", text_color=AMBER)
            return
        self.debounce_id = self.after(500, self._start_analysis)

    def _start_analysis(self) -> None:
        self.debounce_id = None
        url, token = self.url_var.get().strip(), self.token
        cookies = self.app.cfg.get("cookies_browser", "")
        self.info_lbl.configure(text="⏳ Analizando formatos disponibles…", text_color=GREY)

        def work():
            try:
                info = dl.analyze(url, cookies)
            except dl.DownloadError as exc:
                self.app.ui(self._analysis_done, token, None, str(exc), None)
                return
            except Exception as exc:  # noqa: BLE001
                self.app.ui(self._analysis_done, token, None, f"Error inesperado: {exc}", None)
                return
            data = None
            if info.thumbnail:
                try:
                    data = dl.fetch_bytes(info.thumbnail)
                except Exception:  # noqa: BLE001
                    data = None
            self.app.ui(self._analysis_done, token, info, None, data)
        threading.Thread(target=work, daemon=True).start()

    def _analysis_done(self, token: int, info, error, thumb_bytes) -> None:
        if token != self.token:
            return  # resultado obsoleto
        if error:
            self.info = None
            self.info_lbl.configure(text=f"⚠ {error}", text_color=RED)
        else:
            self.info = info
            self.info_lbl.configure(text=info.summary(), text_color="#d0d0d0")
            if info.is_playlist and "v=" not in self.url_var.get():
                self.pl_menu.set("Lista completa")
                self._pl_changed("Lista completa")
            self._set_thumb(thumb_bytes)
        self._mode_changed(self.mode_btn.get())

    def _set_thumb(self, data: bytes | None) -> None:
        self.thumb_lbl.pack_forget()     # evita image=None, que falla en algunas versiones de CTk
        if not data:
            return
        try:
            from PIL import Image
            img = Image.open(io.BytesIO(data)).convert("RGB")
            img.thumbnail((128, 72))
            self._thumb_img = ctk.CTkImage(light_image=img, dark_image=img, size=img.size)
            self.thumb_lbl.configure(image=self._thumb_img, text="")
            self.thumb_lbl.pack(side="left", padx=(0, 10), before=self.info_lbl)
        except Exception:  # noqa: BLE001
            self._thumb_img = None

    # ------------------------------------------------------------------ modo/calidad
    def _pl_changed(self, value: str) -> None:
        self.items_entry.configure(state="normal" if PLAYLIST_LABELS[value] == "all" else "disabled")

    def _mode_changed(self, mode: str) -> None:
        spotify = self.engine == dl.ENGINE_SPOTDL
        audio = mode == "Audio"
        for w in (self.fmt_menu, self.aq_menu, self.mp4_lbl):
            w.pack_forget()
        if audio:
            self.fmt_menu.pack(side="left")
            self.aq_menu.pack(side="left", padx=8)
            if spotify:
                labels = ["★ Máxima: mejor coincidencia (hasta 320 kbps)"]
            elif self.info:
                labels = [f"★ Máxima: {self.info.audio_best}"]
            else:
                labels = ["★ Máxima disponible"]
            self.quality_map = {}
        else:
            self.mp4_lbl.pack(side="left")
            opts = self.info.video_options if self.info and self.info.video_options else [
                dl.QualityOption("★ Máxima disponible", "bestvideo+bestaudio/best")]
            self.quality_map = {o.label: o.selector for o in opts}
            labels = list(self.quality_map)
        self.quality_menu.configure(values=labels)
        self.quality_menu.set(labels[0])    # preselecciona la máxima

        # visibilidad de opciones según motor/modo
        self.subs_menu.pack_forget()
        self.thumb_chk.pack_forget()
        if not audio and not spotify:
            self.subs_menu.pack(side="left")
        if not spotify:
            self.thumb_chk.pack(side="left", padx=12)
        for key in ("extra", "pl", "trim"):
            show = not spotify
            for w in self._rows[key]:
                (w.grid if show else w.grid_remove)()
        self.on_requirements_changed()

    def on_requirements_changed(self) -> None:
        t = self.app.tools
        ok = (bool(self.engine) and not self.app.installing and bool(t.get("ffmpeg"))
              and bool(t.get(self.engine or "yt-dlp")))
        self.dl_btn.configure(state="normal" if ok else "disabled")
        if self.engine == dl.ENGINE_YTDLP and t.get("yt-dlp") and not self.info and not self.debounce_id \
                and self.info_lbl.cget("text") == "Instala yt-dlp para analizar la URL.":
            self._schedule_analysis()

    # ---------------------------------------------------------------------- carpeta
    def choose_dir(self) -> None:
        d = filedialog.askdirectory(initialdir=self.dir_var.get() or None, title="Carpeta de destino")
        if d:
            self.dir_var.set(os.path.normpath(d))
            self._save()

    def _save(self) -> None:
        c = self.app.cfg
        c.update(output_dir=self.dir_var.get(), mode=self.mode_btn.get(), audio_format=self.fmt_menu.get(),
                 subs_mode=SUBS_LABELS[self.subs_menu.get()], embed_thumbnail=bool(self.thumb_var.get()))
        self.app.save_cfg()

    # --------------------------------------------------------------------- petición
    def build_request(self) -> DownloadRequest:
        c = self.app.cfg
        spotify = self.engine == dl.ENGINE_SPOTDL
        label = self.aq_menu.get()
        aq = "192" if label.startswith("192") else "128" if label.startswith("128") else "max"
        playlist = PLAYLIST_LABELS[self.pl_menu.get()]
        return DownloadRequest(
            url=self.url_var.get().strip(), engine=self.engine or dl.ENGINE_YTDLP,
            mode="Audio" if spotify else self.mode_btn.get(), out_dir=self.dir_var.get(),
            video_selector=self.quality_map.get(self.quality_menu.get(), "bestvideo+bestaudio/best"),
            audio_format=self.fmt_menu.get(), audio_quality=aq,
            subs_mode=SUBS_LABELS[self.subs_menu.get()], sub_langs=c.get("sub_langs", "es.*,en.*"),
            embed_thumbnail=bool(self.thumb_var.get()), cookies_browser=c.get("cookies_browser", ""),
            rate_limit=c.get("rate_limit", "").strip(), template=c.get("template", "%(title)s.%(ext)s"),
            playlist_mode=playlist, playlist_items=self.items_entry.get().strip() if playlist == "all" else "",
            trim_start=self.trim_start.get().strip(), trim_end=self.trim_end.get().strip())

    def add_to_queue(self) -> None:
        if not self.engine:
            return
        req = self.build_request()
        err = dl.validate_request(req)
        if err:
            self.info_lbl.configure(text=f"⚠ {err}", text_color=RED)
            return
        self._save()
        title = (self.info.title if self.info and self.info.title else req.url)
        if self.info and self.info.is_playlist and req.playlist_mode == "all":
            title = f"[Lista] {title}"
        self.app.enqueue(req, title)
        self.url_var.set("")
        self.url_entry.focus_set()
