"""Pestaña "Ajustes"."""
from __future__ import annotations

import threading
import tkinter as tk
import webbrowser

import customtkinter as ctk

from core import updates
from core.config import GITHUB_REPO, app_dir, bin_dir, logs_dir
from core.downloader import BROWSERS
from core.system import open_path
from ui.theme import GREEN, GREY, RED


class SettingsTab(ctk.CTkFrame):
    def __init__(self, master, app) -> None:
        super().__init__(master, fg_color="transparent")
        self.app = app
        c = app.cfg
        self.columnconfigure(1, weight=1)

        def row(r, label, widget_factory):
            ctk.CTkLabel(self, text=label, anchor="w").grid(row=r, column=0, padx=12, pady=8, sticky="w")
            w = widget_factory()
            w.grid(row=r, column=1, padx=12, pady=8, sticky="w")
            return w

        self.cookies = row(0, "Cookies del navegador", lambda: ctk.CTkOptionMenu(
            self, values=["Ninguno"] + BROWSERS[1:], width=160, command=self._changed))
        self.cookies.set(c.get("cookies_browser") or "Ninguno")
        ctk.CTkLabel(self, text="Para contenido privado, con restricción de edad o inicios de sesión",
                     text_color=GREY).grid(row=0, column=2, sticky="w")

        self.rate_var = tk.StringVar(value=c.get("rate_limit", ""))
        row(1, "Límite de velocidad", lambda: ctk.CTkEntry(self, textvariable=self.rate_var, width=160,
                                                          placeholder_text="ej. 500K, 2M"))
        self.tpl_var = tk.StringVar(value=c.get("template", "%(title)s.%(ext)s"))
        row(2, "Plantilla de nombre", lambda: ctk.CTkEntry(self, textvariable=self.tpl_var, width=320))
        self.langs_var = tk.StringVar(value=c.get("sub_langs", "es.*,en.*"))
        row(3, "Idiomas de subtítulos", lambda: ctk.CTkEntry(self, textvariable=self.langs_var, width=160))
        for v in (self.rate_var, self.tpl_var, self.langs_var):
            v.trace_add("write", lambda *_: self._changed())

        self.notify_var = tk.BooleanVar(value=bool(c.get("notify", True)))
        row(4, "Avisar al terminar", lambda: ctk.CTkSwitch(self, text="", variable=self.notify_var,
                                                           command=self._changed))
        self.upd_var = tk.BooleanVar(value=bool(c.get("check_updates", True)))
        row(5, "Buscar actualizaciones al iniciar", lambda: ctk.CTkSwitch(self, text="", variable=self.upd_var,
                                                                         command=self._changed))

        sep = ctk.CTkFrame(self, height=2, fg_color="#333333")
        sep.grid(row=6, column=0, columnspan=3, padx=12, pady=10, sticky="ew")

        self.ver_lbl = ctk.CTkLabel(self, text="yt-dlp: …", anchor="w", text_color=GREY)
        self.ver_lbl.grid(row=7, column=0, columnspan=2, padx=12, sticky="w")
        btns = ctk.CTkFrame(self, fg_color="transparent")
        btns.grid(row=8, column=0, columnspan=3, padx=12, pady=8, sticky="w")
        self.upd_btn = ctk.CTkButton(btns, text="⟳ Actualizar yt-dlp", command=self._update_ytdlp)
        self.upd_btn.pack(side="left")
        ctk.CTkButton(btns, text="Buscar actualización de la app", fg_color="#2b2b2b",
                      command=self._check_app).pack(side="left", padx=8)
        ctk.CTkButton(btns, text="📄 Carpeta de logs", fg_color="#2b2b2b",
                      command=lambda: self._open(logs_dir())).pack(side="left")
        ctk.CTkButton(btns, text="🗂 Carpeta de datos", fg_color="#2b2b2b",
                      command=lambda: self._open(app_dir())).pack(side="left", padx=8)
        self.msg = ctk.CTkLabel(self, text="", anchor="w", text_color=GREY)
        self.msg.grid(row=9, column=0, columnspan=3, padx=12, sticky="w")
        link = ctk.CTkLabel(self, text=f"github.com/{GITHUB_REPO}", text_color="#5dade2", cursor="hand2")
        link.grid(row=10, column=0, columnspan=3, padx=12, pady=16, sticky="w")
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
            self.msg.configure(text=f"No se pudo abrir: {exc}", text_color=RED)

    def refresh_versions(self) -> None:
        def work():
            v = updates.ytdlp_local_version()
            self.app.ui(lambda: self.ver_lbl.configure(
                text=f"yt-dlp instalado: {v}" if v else "yt-dlp no está instalado"))
        threading.Thread(target=work, daemon=True).start()

    def _update_ytdlp(self) -> None:
        """Reinstala la última versión de yt-dlp en ./bin (tiene prioridad sobre el PATH)."""
        self.msg.configure(text=f"Actualizando yt-dlp en {bin_dir()}…", text_color=GREY)
        self.app.install_requirements(only=["yt-dlp"])

    def _check_app(self) -> None:
        self.msg.configure(text="Buscando…", text_color=GREY)

        def work():
            res = updates.app_update_available()
            if res:
                self.app.ui(lambda: self.msg.configure(
                    text=f"🆕 Versión {res[0]} disponible: {res[1]}", text_color=GREEN))
            else:
                self.app.ui(lambda: self.msg.configure(text="Tienes la última versión (o no hay conexión).",
                                                       text_color=GREY))
        threading.Thread(target=work, daemon=True).start()
