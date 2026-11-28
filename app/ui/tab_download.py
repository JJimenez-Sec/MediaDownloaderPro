"""Pestaña "Descargar": URL, detección de motor, calidad y opciones avanzadas."""
from __future__ import annotations

import io
import os
import threading
import tkinter as tk
from tkinter import filedialog

import customtkinter as ctk

from core import downloader as dl
from core.downloader import DownloadRequest
from ui.theme import (
    ACCENT, ACCENT_HOVER, AMBER, BORDER, CARD, MUTED,
    RED_BG, RED_SOFT, SPOTIFY, SURFACE, SURFACE_HOVER, TEXT, ui_font,
)
from ui.widgets import Card

SUBS_LABELS = {"Sin subtítulos": "none", "Incrustar en el MP4": "embed", "Archivo .srt": "srt"}
PLAYLIST_LABELS = {"Solo este vídeo": "single", "Lista completa": "all"}


class DownloadTab(ctk.CTkFrame):
    def __init__(self, master, app) -> None:
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.engine: str | None = None
        self.info: dl.MediaInfo | None = None
        self.quality_map: dict[str, str] = {}
        self.audio_quality_map: dict[str, str] = {}
        self._user_picked_fmt = False
        self.token = 0
        self.debounce_id = None
        self.offered_clip = ""
        self.analyzing = False
        self.advanced_visible = False
        self._thumb_img = None
        self._build()

    # ----------------------------------------------------------------- interfaz
    def _build(self) -> None:
        cfg = self.app.cfg
        self.columnconfigure(0, weight=1)

        # Aviso discreto de portapapeles
        self.clip_frame = ctk.CTkFrame(self, fg_color=CARD, border_width=1, border_color=ACCENT,
                                       corner_radius=10)
        self.clip_lbl = ctk.CTkLabel(self.clip_frame, text="", anchor="w", text_color=TEXT, font=ui_font(12))
        self.clip_lbl.pack(side="left", padx=12, pady=6)
        ctk.CTkButton(
            self.clip_frame, text="Usar URL", width=78, height=26, corner_radius=6,
            fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color=TEXT, font=ui_font(11, "bold"),
            command=self._use_clip).pack(side="right", padx=10, pady=6)

        # Tarjeta 1: URL + detección + vista previa
        url_card = Card(self)
        url_card.grid(row=1, column=0, pady=(0, 10), sticky="ew")
        url_card.columnconfigure(0, weight=1)

        self.url_var = tk.StringVar()
        self.url_var.trace_add("write", lambda *_: self._url_changed())
        self.url_entry = ctk.CTkEntry(
            url_card, textvariable=self.url_var, height=42, corner_radius=8,
            fg_color=SURFACE, border_width=1, border_color=BORDER, text_color=TEXT,
            placeholder_text_color=MUTED, font=ui_font(13),
            placeholder_text="Pega una URL de YouTube, Spotify, SoundCloud, TikTok…")
        self.url_entry.grid(row=0, column=0, padx=(14, 8), pady=12, sticky="ew")

        ctk.CTkButton(
            url_card, text="Pegar", width=80, height=42, corner_radius=8,
            fg_color=SURFACE, hover_color=SURFACE_HOVER, text_color=TEXT,
            border_width=1, border_color=BORDER, font=ui_font(12, "bold"),
            command=self.paste).grid(row=0, column=1, padx=(0, 8), pady=12)

        self.badge = ctk.CTkLabel(
            url_card, text="Motor: —", width=116, height=30, corner_radius=15,
            fg_color=SURFACE, text_color=MUTED, font=ui_font(11, "bold"))
        self.badge.grid(row=0, column=2, padx=(0, 14), pady=12)

        self.preview_frame = ctk.CTkFrame(url_card, fg_color="transparent")
        self.thumb_lbl = ctk.CTkLabel(self.preview_frame, text="")
        self.info_lbl = ctk.CTkLabel(
            self.preview_frame, text="", anchor="w", text_color=MUTED,
            font=ui_font(12), wraplength=660, justify="left")
        self.info_lbl.pack(side="left", fill="x", expand=True)

        # Tarjeta 2: Modo, calidad y opciones avanzadas colapsables
        opt = Card(self)
        opt.grid(row=2, column=0, pady=(0, 10), sticky="ew")
        opt.columnconfigure(1, weight=1)

        ctk.CTkLabel(opt, text="Modo", text_color=MUTED, font=ui_font(12)
                     ).grid(row=0, column=0, padx=(16, 12), pady=(14, 6), sticky="w")
        mode_row = ctk.CTkFrame(opt, fg_color="transparent")
        mode_row.grid(row=0, column=1, padx=(0, 16), pady=(14, 6), sticky="ew")

        self.mode_btn = ctk.CTkSegmentedButton(
            mode_row, values=["Video", "Audio"], command=self._mode_changed,
            fg_color=SURFACE, selected_color=ACCENT, selected_hover_color=ACCENT_HOVER,
            unselected_color=SURFACE, unselected_hover_color=SURFACE_HOVER,
            text_color=TEXT, font=ui_font(12, "bold"))
        self.mode_btn.set(cfg.get("mode", "Video"))
        self.mode_btn.pack(side="left")

        self.fmt_menu = ctk.CTkOptionMenu(
            mode_row, values=dl.AUDIO_FORMATS_LOSSY, width=96, height=30, corner_radius=8,
            fg_color=SURFACE, button_color=SURFACE, button_hover_color=SURFACE_HOVER,
            text_color=TEXT, font=ui_font(12), command=self._fmt_changed)
        saved_fmt = cfg.get("audio_format", "MP3")
        self.fmt_menu.set(saved_fmt if saved_fmt in dl.AUDIO_FORMATS_LOSSY else "MP3")
        self.aq_menu = ctk.CTkOptionMenu(
            mode_row, values=["320 kbps (CBR)", "VBR 0 (~256 kbps)", "192 kbps", "128 kbps"],
            width=165, height=30, corner_radius=8, fg_color=SURFACE,
            button_color=SURFACE, button_hover_color=SURFACE_HOVER,
            text_color=TEXT, font=ui_font(12))
        self.lossless_lbl = ctk.CTkLabel(mode_row, text="Sin pérdida (lossless)",
                                         text_color=MUTED, font=ui_font(12))
        self.mp4_lbl = ctk.CTkLabel(mode_row, text="MP4 · códec original + ffmpeg",
                                    text_color=MUTED, font=ui_font(12))

        ctk.CTkLabel(opt, text="Calidad", text_color=MUTED, font=ui_font(12)
                     ).grid(row=1, column=0, padx=(16, 12), pady=6, sticky="w")
        self.quality_menu = ctk.CTkOptionMenu(
            opt, values=["★ Máxima disponible"], width=380, height=32, corner_radius=8,
            fg_color=SURFACE, button_color=SURFACE, button_hover_color=SURFACE_HOVER,
            text_color=TEXT, font=ui_font(12), dynamic_resizing=False)
        self.quality_menu.grid(row=1, column=1, padx=(0, 16), pady=6, sticky="w")

        self.adv_toggle = ctk.CTkButton(
            opt, text="▸ Opciones avanzadas", width=160, height=26, anchor="w",
            fg_color="transparent", hover_color=SURFACE, text_color=MUTED, font=ui_font(12),
            command=self._toggle_advanced)
        self.adv_toggle.grid(row=2, column=0, columnspan=2, padx=12, pady=(4, 12), sticky="w")

        # Contenedor colapsable para subtítulos, miniatura, playlist y recorte
        self.adv_frame = ctk.CTkFrame(opt, fg_color="transparent")
        self.adv_frame.columnconfigure(1, weight=1)

        self.extra_lbl = ctk.CTkLabel(self.adv_frame, text="Extras", text_color=MUTED, font=ui_font(12))
        self.extra_lbl.grid(row=0, column=0, padx=(4, 12), pady=5, sticky="w")
        ex = ctk.CTkFrame(self.adv_frame, fg_color="transparent")
        ex.grid(row=0, column=1, pady=5, sticky="w")
        self.subs_menu = ctk.CTkOptionMenu(
            ex, values=list(SUBS_LABELS), width=170, height=30, corner_radius=8,
            fg_color=SURFACE, button_color=SURFACE, button_hover_color=SURFACE_HOVER,
            text_color=TEXT, font=ui_font(12), command=lambda _v: self._save())
        inv = {v: k for k, v in SUBS_LABELS.items()}
        self.subs_menu.set(inv.get(cfg.get("subs_mode", "none"), "Sin subtítulos"))
        self.thumb_var = tk.BooleanVar(value=bool(cfg.get("embed_thumbnail", True)))
        self.thumb_chk = ctk.CTkCheckBox(
            ex, text="Incrustar miniatura / carátula", variable=self.thumb_var,
            fg_color=ACCENT, hover_color=ACCENT_HOVER, border_color=BORDER,
            text_color=TEXT, font=ui_font(12), command=self._save)
        self.subs_menu.pack(side="left", padx=(0, 12))
        self.thumb_chk.pack(side="left")

        self.pl_lbl = ctk.CTkLabel(self.adv_frame, text="Playlist", text_color=MUTED, font=ui_font(12))
        self.pl_lbl.grid(row=1, column=0, padx=(4, 12), pady=5, sticky="w")
        pf = ctk.CTkFrame(self.adv_frame, fg_color="transparent")
        pf.grid(row=1, column=1, pady=5, sticky="w")
        self.pl_menu = ctk.CTkOptionMenu(
            pf, values=list(PLAYLIST_LABELS), width=170, height=30, corner_radius=8,
            fg_color=SURFACE, button_color=SURFACE, button_hover_color=SURFACE_HOVER,
            text_color=TEXT, font=ui_font(12), command=self._pl_changed)
        self.pl_menu.pack(side="left")
        self.items_entry = ctk.CTkEntry(
            pf, width=220, height=30, corner_radius=8, fg_color=SURFACE,
            border_color=BORDER, text_color=TEXT, placeholder_text_color=MUTED,
            placeholder_text="Elementos: 1-5,8 (opcional)", state="disabled", font=ui_font(12))
        self.items_entry.pack(side="left", padx=8)

        self.trim_lbl = ctk.CTkLabel(self.adv_frame, text="Recorte", text_color=MUTED, font=ui_font(12))
        self.trim_lbl.grid(row=2, column=0, padx=(4, 12), pady=(5, 4), sticky="w")
        tf = ctk.CTkFrame(self.adv_frame, fg_color="transparent")
        tf.grid(row=2, column=1, pady=(5, 4), sticky="w")
        self.trim_start = ctk.CTkEntry(
            tf, width=105, height=30, corner_radius=8, fg_color=SURFACE,
            border_color=BORDER, text_color=TEXT, placeholder_text_color=MUTED,
            placeholder_text="Inicio 0:30", font=ui_font(12))
        self.trim_end = ctk.CTkEntry(
            tf, width=105, height=30, corner_radius=8, fg_color=SURFACE,
            border_color=BORDER, text_color=TEXT, placeholder_text_color=MUTED,
            placeholder_text="Fin 1:45", font=ui_font(12))
        self.trim_start.pack(side="left")
        ctk.CTkLabel(tf, text="→", text_color=MUTED).pack(side="left", padx=8)
        self.trim_end.pack(side="left")
        ctk.CTkLabel(tf, text="(opcional)", text_color=MUTED, font=ui_font(11)
                     ).pack(side="left", padx=8)
        self._rows = {"extra": (self.extra_lbl, ex), "pl": (self.pl_lbl, pf), "trim": (self.trim_lbl, tf)}

        # Tarjeta 3: Carpeta de destino
        dest = Card(self)
        dest.grid(row=3, column=0, pady=(0, 12), sticky="ew")
        dest.columnconfigure(1, weight=1)
        ctk.CTkLabel(dest, text="Guardar en", text_color=MUTED, font=ui_font(12)
                     ).grid(row=0, column=0, padx=(14, 10), pady=10, sticky="w")
        self.dir_var = tk.StringVar(value=cfg["output_dir"])
        ctk.CTkEntry(
            dest, textvariable=self.dir_var, state="readonly", height=34, corner_radius=8,
            fg_color=SURFACE, border_color=BORDER, text_color=TEXT, font=ui_font(12)
        ).grid(row=0, column=1, padx=(0, 8), pady=10, sticky="ew")
        ctk.CTkButton(
            dest, text="Cambiar", width=96, height=34, corner_radius=8,
            fg_color=SURFACE, hover_color=SURFACE_HOVER, text_color=TEXT,
            border_width=1, border_color=BORDER, font=ui_font(12),
            command=self.choose_dir).grid(row=0, column=2, padx=(0, 14), pady=10)

        # Botón principal de descarga
        self.dl_btn = ctk.CTkButton(
            self, text="Descargar", height=44, corner_radius=10,
            fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color=TEXT,
            font=ui_font(14, "bold"), command=self.add_to_queue, state="disabled")
        self.dl_btn.grid(row=4, column=0, sticky="ew")

        self._mode_changed(self.mode_btn.get())

    def _toggle_advanced(self, show: bool | None = None) -> None:
        self.advanced_visible = (not self.advanced_visible) if show is None else show
        if self.advanced_visible and self.engine != dl.ENGINE_SPOTDL:
            self.adv_frame.grid(row=3, column=0, columnspan=2, padx=12, pady=(0, 12), sticky="ew")
            self.adv_toggle.configure(text="▾ Opciones avanzadas")
        else:
            self.adv_frame.grid_remove()
            self.adv_toggle.configure(text="▸ Opciones avanzadas")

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
            self.clip_lbl.configure(
                text=f"URL en el portapapeles: {text[:64]}{'…' if len(text) > 64 else ''}")
            self.clip_frame.grid(row=0, column=0, pady=(0, 10), sticky="ew")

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
        self.analyzing = False
        self._user_picked_fmt = False
        self.token += 1
        self.clip_frame.grid_remove()
        self._set_thumb(None)
        if self.debounce_id:
            self.after_cancel(self.debounce_id)
            self.debounce_id = None
        self.engine = dl.detect_engine(url) if url else None

        if not url:
            self._badge("Motor: —", MUTED, SURFACE)
            self._set_preview("")
        elif not self.engine:
            self._badge("URL inválida", RED_SOFT, RED_BG)
            self._set_preview("Introduce una URL completa que empiece por http:// o https://", RED_SOFT)
        elif self.engine == dl.ENGINE_SPOTDL:
            self._badge("spotdl · Audio", "white", SPOTIFY)
            self._set_preview("Spotify detectado: modo bloqueado a Audio (spotdl).", MUTED)
        else:
            self._badge("yt-dlp", "white", ACCENT)
            self._set_preview("")
            self._schedule_analysis()

        if self.engine == dl.ENGINE_SPOTDL:
            self.mode_btn.set("Audio")
            self._toggle_advanced(False)
        self._mode_changed(self.mode_btn.get())

    def _badge(self, text: str, fg: str, bg: str) -> None:
        self.badge.configure(text=text, text_color=fg, fg_color=bg)

    def _set_preview(self, text: str, color: str = MUTED) -> None:
        self.info_lbl.configure(text=text, text_color=color)
        if text or self._thumb_img is not None:
            self.preview_frame.grid(row=1, column=0, columnspan=3, padx=14, pady=(0, 12), sticky="ew")
        else:
            self.preview_frame.grid_remove()

    def _schedule_analysis(self) -> None:
        if not self.app.tools.get("yt-dlp"):
            self._set_preview("Instala yt-dlp arriba para analizar la URL.", AMBER)
            return
        self.debounce_id = self.after(450, self._start_analysis)

    def _start_analysis(self) -> None:
        self.debounce_id = None
        url, token = self.url_var.get().strip(), self.token
        cookies = self.app.cfg.get("cookies_browser", "")
        self.analyzing = True
        self._set_preview("Analizando formatos disponibles…", MUTED)
        self.on_state_changed()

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
            return
        self.analyzing = False
        if error:
            self.info = None
            self._set_preview(error, RED_SOFT)
        else:
            self.info = info
            self._set_thumb(thumb_bytes)
            self._set_preview(info.summary(), TEXT)
            if info.is_playlist and "v=" not in self.url_var.get():
                self.pl_menu.set("Lista completa")
                self._pl_changed("Lista completa")
                self._toggle_advanced(True)
        self._mode_changed(self.mode_btn.get())

    def _set_thumb(self, data: bytes | None) -> None:
        self.thumb_lbl.pack_forget()
        self._thumb_img = None
        if not data:
            return
        try:
            from PIL import Image
            img = Image.open(io.BytesIO(data)).convert("RGB")
            img.thumbnail((112, 63))
            self._thumb_img = ctk.CTkImage(light_image=img, dark_image=img, size=img.size)
            self.thumb_lbl.configure(image=self._thumb_img, text="")
            self.thumb_lbl.pack(side="left", padx=(0, 12), before=self.info_lbl)
        except Exception:  # noqa: BLE001
            self._thumb_img = None

    # ------------------------------------------------------------------ modo/calidad
    def _pl_changed(self, value: str) -> None:
        self.items_entry.configure(state="normal" if PLAYLIST_LABELS[value] == "all" else "disabled")

    def _fmt_changed(self, value: str) -> None:
        self._user_picked_fmt = True
        self._sync_audio_bitrate_widget(value)
        self._save()

    def _sync_audio_bitrate_widget(self, fmt: str | None = None) -> None:
        self.aq_menu.pack_forget()
        self.lossless_lbl.pack_forget()
        if self.mode_btn.get() != "Audio":
            return
        cur = fmt or self.fmt_menu.get()
        if cur in ("FLAC", "WAV"):
            self.lossless_lbl.pack(side="left")
        else:
            self.aq_menu.pack(side="left")

    def _mode_changed(self, mode: str) -> None:
        spotify = self.engine == dl.ENGINE_SPOTDL
        audio = mode == "Audio"
        for w in (self.fmt_menu, self.aq_menu, self.lossless_lbl, self.mp4_lbl):
            w.pack_forget()
        if audio:
            lossless_src = bool(not spotify and self.info and self.info.audio_is_lossless)
            allowed = dl.AUDIO_FORMATS_LOSSLESS if lossless_src else dl.AUDIO_FORMATS_LOSSY
            self.fmt_menu.configure(values=allowed)
            if lossless_src and not self._user_picked_fmt:
                self.fmt_menu.set("FLAC")
            elif self.fmt_menu.get() not in allowed:
                self.fmt_menu.set("MP3")
            self.fmt_menu.pack(side="left", padx=(12, 6))
            self._sync_audio_bitrate_widget()

            if spotify:
                opts = [dl.QualityOption("★ Máxima: mejor coincidencia (hasta 320 kbps)", "bestaudio/best")]
            elif self.info and self.info.audio_options:
                opts = self.info.audio_options
            else:
                opts = [dl.QualityOption("★ Máxima disponible", "bestaudio/best")]
            self.audio_quality_map = {o.label: o.selector for o in opts}
            labels = list(self.audio_quality_map)
            self.quality_map = {}
        else:
            self.mp4_lbl.pack(side="left", padx=(12, 0))
            opts = self.info.video_options if self.info and self.info.video_options else [
                dl.QualityOption("★ Máxima disponible", "bestvideo+bestaudio/best")]
            self.quality_map = {o.label: o.selector for o in opts}
            self.audio_quality_map = {}
            labels = list(self.quality_map)
        self.quality_menu.configure(values=labels)
        self.quality_menu.set(labels[0])

        self.subs_menu.pack_forget()
        self.thumb_chk.pack_forget()
        if not audio and not spotify:
            self.subs_menu.pack(side="left", padx=(0, 12))
        if not spotify:
            self.thumb_chk.pack(side="left")

        if spotify:
            self.adv_toggle.grid_remove()
            self.adv_frame.grid_remove()
        else:
            self.adv_toggle.grid()
            if self.advanced_visible:
                self.adv_frame.grid(row=3, column=0, columnspan=2, padx=12, pady=(0, 12), sticky="ew")
        self.on_state_changed()

    def on_requirements_changed(self) -> None:
        self.on_state_changed()

    def on_state_changed(self) -> None:
        t = self.app.tools
        locked = self.analyzing or self.app.installing
        spotify = self.engine == dl.ENGINE_SPOTDL

        self.mode_btn.configure(state="disabled" if (locked or spotify) else "normal")
        ctrl_state = "disabled" if locked else "normal"
        self.quality_menu.configure(state=ctrl_state)
        self.fmt_menu.configure(state=ctrl_state)
        self.aq_menu.configure(state=ctrl_state)

        ready = (bool(self.engine) and not locked and bool(t.get("ffmpeg"))
                 and bool(t.get(self.engine or "yt-dlp")))
        if self.analyzing:
            self.dl_btn.configure(text="Analizando enlace…", state="disabled")
        elif self.app.queue.is_busy():
            self.dl_btn.configure(text="Añadir a la cola", state="normal" if ready else "disabled")
        else:
            self.dl_btn.configure(text="Descargar", state="normal" if ready else "disabled")

        if self.engine == dl.ENGINE_YTDLP and t.get("yt-dlp") and not self.info and not self.debounce_id \
                and not self.analyzing and "Instala yt-dlp" in self.info_lbl.cget("text"):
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
        if label.startswith("320"):
            aq = "320"
        elif label.startswith("VBR"):
            aq = "vbr0"
        elif label.startswith("192"):
            aq = "192"
        elif label.startswith("128"):
            aq = "128"
        else:
            aq = "320"
        playlist = PLAYLIST_LABELS[self.pl_menu.get()]
        return DownloadRequest(
            url=self.url_var.get().strip(), engine=self.engine or dl.ENGINE_YTDLP,
            mode="Audio" if spotify else self.mode_btn.get(), out_dir=self.dir_var.get(),
            video_selector=self.quality_map.get(self.quality_menu.get(), "bestvideo+bestaudio/best"),
            audio_selector=self.audio_quality_map.get(self.quality_menu.get(), "bestaudio/best"),
            audio_format=self.fmt_menu.get(), audio_quality=aq,
            subs_mode=SUBS_LABELS[self.subs_menu.get()], sub_langs=c.get("sub_langs", "es.*,en.*"),
            embed_thumbnail=bool(self.thumb_var.get()), cookies_browser=c.get("cookies_browser", ""),
            rate_limit=c.get("rate_limit", "").strip(), template=c.get("template", "%(title)s.%(ext)s"),
            playlist_mode=playlist, playlist_items=self.items_entry.get().strip() if playlist == "all" else "",
            trim_start=self.trim_start.get().strip(), trim_end=self.trim_end.get().strip())

    def add_to_queue(self) -> None:
        if not self.engine or self.analyzing or self.app.installing:
            return
        req = self.build_request()
        err = dl.validate_request(req)
        if err:
            self._set_preview(err, RED_SOFT)
            return
        self._save()
        title = (self.info.title if self.info and self.info.title else req.url)
        if self.info and self.info.is_playlist and req.playlist_mode == "all":
            title = f"[Lista] {title}"
        self.app.enqueue(req, title)
        self.url_var.set("")
        self.url_entry.focus_set()
