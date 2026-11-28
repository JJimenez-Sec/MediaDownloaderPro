"""Pestaña "Ajustes"."""
from __future__ import annotations

import threading
import tkinter as tk
import webbrowser

import customtkinter as ctk

from core import updates
from core.config import GITHUB_REPO
from core.downloader import BROWSERS
from core.paths import app_dir, bin_dir, logs_dir
from core.system import open_path
from ui.theme import (
    ACCENT, ACCENT_HOVER, BORDER, GREEN, MUTED, RED_SOFT,
    SURFACE, SURFACE_HOVER, TEXT, ui_font,
)
from ui.widgets import Card


class SettingsTab(ctk.CTkFrame):
    def __init__(self, master, app) -> None:
        super().__init__(master, fg_color="transparent")
        self.app = app
        c = app.cfg
        self.columnconfigure(0, weight=1)

        # Tarjeta 1: Descargas
        dl_card = Card(self)
        dl_card.grid(row=0, column=0, pady=(0, 10), sticky="ew")
        dl_card.columnconfigure(1, weight=1)
        ctk.CTkLabel(dl_card, text="Preferencias de descarga", text_color=TEXT,
                     font=ui_font(13, "bold")).grid(row=0, column=0, columnspan=2, padx=16, pady=(12, 4), sticky="w")

        def row(parent, r, label, widget_factory):
            ctk.CTkLabel(parent, text=label, anchor="w", text_color=MUTED, font=ui_font(12)
                         ).grid(row=r, column=0, padx=(16, 12), pady=6, sticky="w")
            w = widget_factory()
            w.grid(row=r, column=1, padx=(0, 16), pady=6, sticky="w")
            return w

        self.cookies = row(dl_card, 1, "Cookies del navegador", lambda: ctk.CTkOptionMenu(
            dl_card, values=["Ninguno"] + BROWSERS[1:], width=170, height=30, corner_radius=8,
            fg_color=SURFACE, button_color=SURFACE, button_hover_color=SURFACE_HOVER,
            text_color=TEXT, font=ui_font(12), command=self._changed))
        self.cookies.set(c.get("cookies_browser") or "Ninguno")

        self.rate_var = tk.StringVar(value=c.get("rate_limit", ""))
        row(dl_card, 2, "Límite de velocidad", lambda: ctk.CTkEntry(
            dl_card, textvariable=self.rate_var, width=170, height=32, corner_radius=8,
            fg_color=SURFACE, border_color=BORDER, text_color=TEXT,
            placeholder_text_color=MUTED, placeholder_text="ej. 500K, 2M", font=ui_font(12)))

        self.tpl_var = tk.StringVar(value=c.get("template", "%(title)s.%(ext)s"))
        row(dl_card, 3, "Plantilla de nombre", lambda: ctk.CTkEntry(
            dl_card, textvariable=self.tpl_var, width=330, height=32, corner_radius=8,
            fg_color=SURFACE, border_color=BORDER, text_color=TEXT, font=ui_font(12)))

        self.langs_var = tk.StringVar(value=c.get("sub_langs", "es.*,en.*"))
        row(dl_card, 4, "Idiomas de subtítulos", lambda: ctk.CTkEntry(
            dl_card, textvariable=self.langs_var, width=170, height=32, corner_radius=8,
            fg_color=SURFACE, border_color=BORDER, text_color=TEXT, font=ui_font(12)))
        for v in (self.rate_var, self.tpl_var, self.langs_var):
            v.trace_add("write", lambda *_: self._changed())

        # Tarjeta 2: Aplicación y mantenimiento
        app_card = Card(self)
        app_card.grid(row=1, column=0, sticky="ew")
        app_card.columnconfigure(1, weight=1)
        ctk.CTkLabel(app_card, text="Aplicación y mantenimiento", text_color=TEXT,
                     font=ui_font(13, "bold")).grid(row=0, column=0, columnspan=2, padx=16, pady=(12, 4), sticky="w")

        self.notify_var = tk.BooleanVar(value=bool(c.get("notify", True)))
        row(app_card, 1, "Avisar al terminar", lambda: ctk.CTkSwitch(
            app_card, text="", variable=self.notify_var, progress_color=ACCENT,
            button_color=TEXT, fg_color=SURFACE, command=self._changed))

        self.upd_var = tk.BooleanVar(value=bool(c.get("check_updates", True)))
        row(app_card, 2, "Buscar actualizaciones al iniciar", lambda: ctk.CTkSwitch(
            app_card, text="", variable=self.upd_var, progress_color=ACCENT,
            button_color=TEXT, fg_color=SURFACE, command=self._changed))

        self.ver_lbl = ctk.CTkLabel(app_card, text="yt-dlp: comprobando…", anchor="w",
                                    text_color=MUTED, font=ui_font(12))
        self.ver_lbl.grid(row=3, column=0, columnspan=2, padx=16, pady=(6, 4), sticky="w")

        btns = ctk.CTkFrame(app_card, fg_color="transparent")
        btns.grid(row=4, column=0, columnspan=2, padx=16, pady=(4, 8), sticky="w")
        self.upd_btn = ctk.CTkButton(
            btns, text="Actualizar yt-dlp", height=32, corner_radius=8,
            fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color=TEXT, font=ui_font(12, "bold"),
            command=self._update_ytdlp)
        self.upd_btn.pack(side="left")

        for label, cb in (
            ("Buscar actualización", self._check_app),
            ("Carpeta de logs", lambda: self._open(logs_dir())),
            ("Carpeta de datos", lambda: self._open(app_dir())),
        ):
            ctk.CTkButton(
                btns, text=label, height=32, corner_radius=8,
                fg_color=SURFACE, hover_color=SURFACE_HOVER, text_color=TEXT,
                border_width=1, border_color=BORDER, font=ui_font(12),
                command=cb).pack(side="left", padx=(8, 0))

        self.msg = ctk.CTkLabel(app_card, text="", anchor="w", text_color=MUTED, font=ui_font(12))
        self.msg.grid(row=5, column=0, columnspan=2, padx=16, pady=(2, 6), sticky="w")

        link = ctk.CTkLabel(app_card, text=f"github.com/{GITHUB_REPO}", text_color=ACCENT,
                            font=ui_font(12), cursor="hand2")
        link.grid(row=6, column=0, columnspan=2, padx=16, pady=(0, 14), sticky="w")
        link.bind("<Button-1>", lambda _e: webbrowser.open(f"https://github.com/{GITHUB_REPO}"))

    def _changed(self, *_a) -> None:
        c = self.app.cfg
        sel = self.cookies.get()
        c.update(cookies_browser="" if sel == "Ninguno" else sel, rate_limit=self.rate_var.get().strip(),
                 template=self.tpl_var.get().strip() or "%(title)s.%(ext)s",
                 sub_langs=self.langs_var.get().strip() or "es.*,en.*",
                 notify=bool(self.notify_var.get()), check_updates=bool(self.upd_var.get()))
        self.app.save_cfg()

    def _open(self, path) -> None:
        try:
            path.mkdir(parents=True, exist_ok=True)
            open_path(str(path))
        except OSError as exc:
            self.msg.configure(text=f"No se pudo abrir: {exc}", text_color=RED_SOFT)

    def refresh_versions(self) -> None:
        def work():
            v = updates.ytdlp_local_version()
            self.app.ui(lambda: self.ver_lbl.configure(
                text=f"yt-dlp instalado: {v}" if v else "yt-dlp no está instalado"))
        threading.Thread(target=work, daemon=True).start()

    def _update_ytdlp(self) -> None:
        """Reinstala la última versión de yt-dlp en bin_dir() (tiene prioridad sobre el PATH)."""
        self.msg.configure(text=f"Actualizando yt-dlp en {bin_dir()}…", text_color=MUTED)
        self.app.install_requirements(only=["yt-dlp"])

    def _check_app(self) -> None:
        self.msg.configure(text="Buscando…", text_color=MUTED)

        def work():
            res = updates.app_update_available()
            if res:
                self.app.ui(lambda: self.msg.configure(
                    text=f"Versión {res[0]} disponible: {res[1]}", text_color=GREEN))
            else:
                self.app.ui(lambda: self.msg.configure(text="Tienes la última versión (o no hay conexión).",
                                                       text_color=MUTED))
        threading.Thread(target=work, daemon=True).start()
