"""Ventana principal (CustomTkinter, tema oscuro minimalista)."""
from __future__ import annotations

import os
import queue
import sys
import threading
import tkinter as tk
import webbrowser
from dataclasses import asdict

import customtkinter as ctk

from core import dependencies as deps
from core import queue_manager as qm
from core import updates
from core.config import APP_NAME, APP_VERSION, load_config, save_config
from core.downloader import DownloadRequest
from core.history import History
from core.logger import get_logger
from core.paths import ensure_app_dirs, resource_path
from core.system import open_path
from ui.tab_download import DownloadTab
from ui.tab_history import HistoryTab
from ui.tab_queue import QueueTab
from ui.tab_settings import SettingsTab
from ui.theme import (
    ACCENT, ACCENT_HOVER, AMBER, BG, BORDER, CARD, GREEN,
    LOG_BG, MUTED, RED, RED_BG, RED_BG_HOVER, RED_SOFT,
    SURFACE, SURFACE_HOVER, TEXT, ui_font,
)
from ui.widgets import Card, SmoothProgressBar


class App(ctk.CTk):
    def __init__(self) -> None:
        super().__init__()
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")
        self.configure(fg_color=BG)
        self.title(f"{APP_NAME} v{APP_VERSION}")
        self.geometry("920x780")
        self.minsize(780, 660)
        icon = resource_path("assets/icon.ico")
        if icon.exists() and sys.platform == "win32":
            try:
                self.iconbitmap(str(icon))
            except tk.TclError:
                pass

        ensure_app_dirs()
        self.log_file = get_logger()
        self.cfg = load_config()
        self.history = History()
        self.q: queue.Queue = queue.Queue()
        self.tools: dict[str, str | None] = {}
        self.installing = False
        self._install_banner_hold = False
        self._install_has_error = False
        self.log_visible = False
        self.queue = qm.QueueManager(
            on_update=lambda it: self.ui(self._on_item_update, it),
            on_log=lambda m: self.ui(self.log, m),
            on_item_done=lambda it: self.ui(self._on_item_done, it),
            on_idle=lambda: self.ui(self._on_idle))

        self._build()
        self.bind("<FocusIn>", self._on_focus)
        self.after(50, self._pump)
        self.refresh_requirements()
        if self.cfg.get("check_updates"):
            threading.Thread(target=self._check_updates, daemon=True).start()

    # ------------------------------------------------------------ utilidades hilo
    def ui(self, fn, *args) -> None:
        """Encola una llamada para ejecutarla en el hilo de la GUI."""
        self.q.put((fn, args))

    def _pump(self) -> None:
        try:
            while True:
                fn, args = self.q.get_nowait()
                try:
                    fn(*args)
                except Exception:  # noqa: BLE001
                    self.log_file.exception("Error en callback de UI")
        except queue.Empty:
            pass
        self.after(50, self._pump)

    # ----------------------------------------------------------------- interfaz
    def _build(self) -> None:
        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)

        # Cabecera minimalista + badges discretos de herramientas
        head = ctk.CTkFrame(self, fg_color="transparent")
        head.grid(row=0, column=0, padx=24, pady=(18, 8), sticky="ew")
        head.columnconfigure(2, weight=1)

        ctk.CTkLabel(head, text=APP_NAME, font=ui_font(20, "bold"), text_color=TEXT
                     ).grid(row=0, column=0, sticky="w")
        ctk.CTkLabel(head, text=f"v{APP_VERSION}", font=ui_font(12), text_color=MUTED
                     ).grid(row=0, column=1, padx=(8, 0), pady=(3, 0), sticky="w")
        self.update_lbl = ctk.CTkLabel(head, text="", font=ui_font(11), text_color=AMBER, cursor="hand2")
        self.update_lbl.grid(row=0, column=2, padx=12, sticky="w")

        badges = ctk.CTkFrame(head, fg_color="transparent")
        badges.grid(row=0, column=3, sticky="e")
        self.dots: dict[str, ctk.CTkLabel] = {}
        self.badge_pills: dict[str, ctk.CTkFrame] = {}
        for name in deps.TOOLS:
            pill = ctk.CTkFrame(badges, fg_color=CARD, border_width=1, border_color=BORDER,
                                corner_radius=12)
            pill.pack(side="left", padx=(6, 0))
            dot = ctk.CTkLabel(pill, text="●", text_color=MUTED, font=ui_font(11))
            dot.pack(side="left", padx=(8, 4), pady=2)
            ctk.CTkLabel(pill, text=name, text_color=TEXT, font=ui_font(11)
                         ).pack(side="left", padx=(0, 9), pady=2)
            self.dots[name] = dot
            self.badge_pills[name] = pill

        # Banner condicional de requisitos (oculto si todo está listo)
        self.req_banner = Card(self)
        self.req_banner.columnconfigure(0, weight=1)
        self.install_lbl = ctk.CTkLabel(self.req_banner, text="", text_color=TEXT, anchor="w",
                                        font=ui_font(12), wraplength=600, justify="left")
        self.install_lbl.grid(row=0, column=0, padx=14, pady=10, sticky="w")
        self.install_btn = ctk.CTkButton(
            self.req_banner, text="Instalar requisitos", height=32, width=155,
            fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color=TEXT,
            font=ui_font(12, "bold"), corner_radius=8, command=self.install_requirements)
        self.install_btn.grid(row=0, column=1, padx=14, pady=10, sticky="e")

        self.install_prog_frame = ctk.CTkFrame(self.req_banner, fg_color="transparent")
        self.install_prog_frame.columnconfigure(0, weight=1)
        self.install_bar = SmoothProgressBar(self.install_prog_frame, height=6)
        self.install_bar.grid(row=0, column=0, sticky="ew")
        self.install_pct = ctk.CTkLabel(self.install_prog_frame, text="", width=44, anchor="e",
                                        text_color=MUTED, font=ui_font(11, "bold"))
        self.install_pct.grid(row=0, column=1, padx=(10, 0))

        # Pestañas principales
        self.tabs = ctk.CTkTabview(
            self, fg_color="transparent",
            segmented_button_fg_color=CARD,
            segmented_button_selected_color=ACCENT,
            segmented_button_selected_hover_color=ACCENT_HOVER,
            segmented_button_unselected_color=CARD,
            segmented_button_unselected_hover_color=SURFACE,
            text_color=TEXT,
            text_color_disabled=MUTED,
        )
        self.tabs.grid(row=2, column=0, padx=24, pady=(0, 8), sticky="nsew")
        for name in ("Descargar", "Cola", "Historial", "Ajustes"):
            self.tabs.add(name)
        self.tab_dl = DownloadTab(self.tabs.tab("Descargar"), self)
        self.tab_queue = QueueTab(self.tabs.tab("Cola"), self)
        self.tab_hist = HistoryTab(self.tabs.tab("Historial"), self)
        self.tab_set = SettingsTab(self.tabs.tab("Ajustes"), self)
        for t in (self.tab_dl, self.tab_queue, self.tab_hist, self.tab_set):
            t.pack(fill="both", expand=True, pady=(6, 0))

        # Barra de progreso y estado inferior
        bottom = Card(self)
        bottom.grid(row=3, column=0, padx=24, pady=(0, 14), sticky="ew")
        bottom.columnconfigure(0, weight=1)

        self.bar = SmoothProgressBar(bottom, height=8)
        self.bar.grid(row=0, column=0, columnspan=2, padx=14, pady=(12, 8), sticky="ew")

        self.status = ctk.CTkLabel(bottom, text="Listo para descargar", anchor="w",
                                   text_color=MUTED, font=ui_font(12))
        self.status.grid(row=1, column=0, padx=(14, 8), pady=(0, 12), sticky="ew")

        ctrls = ctk.CTkFrame(bottom, fg_color="transparent")
        ctrls.grid(row=1, column=1, padx=(0, 14), pady=(0, 12), sticky="e")

        self.pct_lbl = ctk.CTkLabel(ctrls, text="", width=46, anchor="e",
                                    text_color=TEXT, font=ui_font(12, "bold"))
        self.pct_lbl.pack(side="left", padx=(0, 10))

        self.cancel_btn = ctk.CTkButton(
            ctrls, text="Cancelar", width=84, height=30, corner_radius=8,
            fg_color=RED_BG, hover_color=RED_BG_HOVER, text_color=RED_SOFT,
            border_width=1, border_color="#4a1d22", font=ui_font(12),
            state="disabled", command=self.queue.cancel_current)
        self.cancel_btn.pack(side="left", padx=(0, 6))

        self.open_btn = ctk.CTkButton(
            ctrls, text="Abrir carpeta", width=108, height=30, corner_radius=8,
            fg_color=SURFACE, hover_color=SURFACE_HOVER, text_color=TEXT,
            border_width=1, border_color=BORDER, font=ui_font(12),
            command=self.open_output)
        self.open_btn.pack(side="left", padx=(0, 6))

        self.log_toggle = ctk.CTkButton(
            ctrls, text="Ver logs", width=86, height=30, corner_radius=8,
            fg_color="transparent", hover_color=SURFACE, text_color=MUTED,
            border_width=1, border_color=BORDER, font=ui_font(12),
            command=lambda: self._show_log(not self.log_visible))
        self.log_toggle.pack(side="left")

        # Panel de consola colapsable (oculto por defecto)
        self.log_box = ctk.CTkTextbox(
            self, height=135, fg_color=LOG_BG, border_width=1, border_color=BORDER,
            text_color="#b4bccd", font=ui_font(11, family="Consolas"),
            corner_radius=10, state="disabled")

    # ------------------------------------------------------------------ requisitos
    def refresh_requirements(self) -> None:
        def work():
            self.ui(self._apply_requirements, deps.check_all())
        threading.Thread(target=work, daemon=True).start()

    def _apply_requirements(self, res: dict) -> None:
        self.tools = res
        for name, path in res.items():
            self.dots[name].configure(text_color=GREEN if path else RED)
        missing = [n for n, p in res.items() if not p]

        if self.installing:
            self.req_banner.grid(row=1, column=0, padx=24, pady=(0, 10), sticky="ew")
            self.install_btn.configure(state="disabled")
        elif missing:
            self._install_banner_hold = False
            self.req_banner.grid(row=1, column=0, padx=24, pady=(0, 10), sticky="ew")
            if not self._install_has_error:
                self.install_lbl.configure(
                    text=f"Faltan herramientas requeridas: {', '.join(missing)}",
                    text_color=AMBER)
            self.install_btn.grid(row=0, column=1, padx=14, pady=10, sticky="e")
            self.install_btn.configure(state="normal")
        elif self._install_banner_hold:
            self.req_banner.grid(row=1, column=0, padx=24, pady=(0, 10), sticky="ew")
            self.install_btn.grid_remove()
        else:
            self.req_banner.grid_remove()

        self.tab_dl.on_state_changed()
        self.tab_set.refresh_versions()

    def _hide_req_banner_if_ready(self) -> None:
        self._install_banner_hold = False
        if not self.installing and all(self.tools.values()):
            self.req_banner.grid_remove()

    def install_requirements(self, only: list[str] | None = None) -> None:
        missing = only or [n for n, p in self.tools.items() if not p]
        if not missing or self.installing:
            return
        self.installing = True
        self._install_has_error = False
        self._install_banner_hold = False
        self.req_banner.grid(row=1, column=0, padx=24, pady=(0, 10), sticky="ew")
        self.install_btn.grid(row=0, column=1, padx=14, pady=10, sticky="e")
        self.install_btn.configure(state="disabled")
        self.install_prog_frame.grid(row=1, column=0, columnspan=2, padx=14, pady=(0, 12), sticky="ew")
        self.install_bar.reset()
        self.install_pct.configure(text="")
        self.install_lbl.configure(text="Preparando instalación…", text_color=TEXT)
        self.tab_dl.on_state_changed()

        def prog(frac, text):
            self.ui(self._install_progress, frac, text)

        def work():
            errors = deps.install_missing(missing, prog, lambda m: self.ui(self.log, m))
            self.ui(self._install_done, errors)
        threading.Thread(target=work, daemon=True).start()

    def _install_progress(self, frac: float | None, text: str) -> None:
        self.install_bar.set_fraction(frac)
        self.install_pct.configure(text="" if frac is None else f"{frac * 100:.0f}%")
        self.install_lbl.configure(text=text, text_color=TEXT)

    def _install_done(self, errors: list[str]) -> None:
        self.installing = False
        self.install_prog_frame.grid_remove()
        self._install_has_error = bool(errors)
        if errors:
            self.install_bar.reset()
            self.install_pct.configure(text="")
            self.install_lbl.configure(text="; ".join(errors), text_color=RED_SOFT)
            self._show_log(True)
        else:
            self.install_bar.complete()
            self._install_banner_hold = True
            self.install_lbl.configure(text="Requisitos instalados correctamente", text_color=GREEN)
            self.after(2500, self._hide_req_banner_if_ready)
        self.update_lbl.configure(text="")
        self.refresh_requirements()

    # ------------------------------------------------------------ actualizaciones
    def _check_updates(self) -> None:
        yt = updates.ytdlp_update_available()
        app = updates.app_update_available()
        self.ui(self._show_updates, yt, app)

    def _show_updates(self, yt, app) -> None:
        if app:
            tag, url = app
            self.update_lbl.configure(text=f"Nueva versión {tag} disponible", text_color=ACCENT)
            self.update_lbl.bind("<Button-1>", lambda _e: webbrowser.open(url))
        elif yt:
            self.update_lbl.configure(text=f"yt-dlp {yt[1]} disponible en Ajustes", text_color=AMBER)
            self.update_lbl.unbind("<Button-1>")

    # --------------------------------------------------------------------- cola
    def enqueue(self, request: DownloadRequest, title: str) -> None:
        was_busy = self.queue.is_busy()
        item = self.queue.add(request, title)
        if not was_busy:
            self.bar.set_fraction(None)
            self.pct_lbl.configure(text="")
            self.open_btn.configure(fg_color=SURFACE, border_color=BORDER)
        self.status.configure(text=f"En cola: {item.title[:65]}", text_color=TEXT)
        self.tab_queue.refresh()
        self.tab_dl.on_state_changed()

    def _on_item_update(self, item: qm.QueueItem) -> None:
        self.tab_queue.update_item(item)
        if item.status == qm.RUNNING:
            self.cancel_btn.configure(state="normal")
            self.bar.set_percent(item.pct)
            self.pct_lbl.configure(text="" if item.pct is None else f"{item.pct:.0f}%")
            pending = self.queue.pending_count()
            extra = f"({pending} en espera)  " if pending else ""
            self.status.configure(text=f"{extra}{item.title[:38]} — {item.text}", text_color=TEXT)
            self.tab_dl.on_state_changed()

    def _on_item_done(self, item: qm.QueueItem) -> None:
        if item.status == qm.DONE:
            self.bar.complete()
            self.pct_lbl.configure(text="100%")
        else:
            self.bar.reset()
            self.pct_lbl.configure(text="")
        if item.status in (qm.DONE, qm.ERROR):
            r = item.request
            self.history.add(title=item.title, url=r.url, mode=r.mode, status=item.status,
                             out_dir=r.out_dir, filepath=item.filepath, request=asdict(r))
            self.tab_hist.refresh()
        if item.status == qm.ERROR:
            self.status.configure(text=item.error, text_color=RED_SOFT)
            self._show_log(True)
        elif item.status == qm.CANCELLED:
            self.status.configure(text="Descarga cancelada", text_color=AMBER)

    def _on_idle(self) -> None:
        self.cancel_btn.configure(state="disabled")
        done = self.queue.batch_done
        if done:
            self.bar.complete()
            self.pct_lbl.configure(text="100%")
            self.open_btn.configure(fg_color=SURFACE_HOVER, border_color=ACCENT)
            self.status.configure(
                text=f"Descarga completada ({done} elemento{'s' if done != 1 else ''}) · {self.cfg['output_dir']}",
                text_color=GREEN)
            if self.cfg.get("notify"):
                self.bell()
                self.title(f"Completado — {APP_NAME}")
        self.tab_queue.refresh()
        self.tab_dl.on_state_changed()

    def _on_focus(self, event) -> None:
        if event.widget is self:
            self.title(f"{APP_NAME} v{APP_VERSION}")
            self.tab_dl.check_clipboard()

    # ------------------------------------------------------------------- varios
    def save_cfg(self) -> None:
        save_config(self.cfg)

    def open_output(self) -> None:
        d = self.cfg["output_dir"]
        try:
            os.makedirs(d, exist_ok=True)
            open_path(d)
        except OSError as exc:
            self.status.configure(text=f"No se pudo abrir la carpeta: {exc}", text_color=RED_SOFT)

    def log(self, line: str) -> None:
        self.log_box.configure(state="normal")
        self.log_box.insert("end", line + "\n")
        n = int(self.log_box.index("end-1c").split(".")[0])
        if n > 3000:
            self.log_box.delete("1.0", f"{n - 3000}.0")
        self.log_box.see("end")
        self.log_box.configure(state="disabled")

    def _show_log(self, show: bool) -> None:
        self.log_visible = show
        if show:
            self.log_box.grid(row=4, column=0, padx=24, pady=(0, 14), sticky="ew")
        else:
            self.log_box.grid_remove()
        self.log_toggle.configure(text="Ocultar logs" if show else "Ver logs")

    def destroy(self) -> None:
        if self.queue.is_busy():
            self.queue.cancel_all()
        super().destroy()
