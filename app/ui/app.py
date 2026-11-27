"""Ventana principal (CustomTkinter, modo oscuro): requisitos, pestañas y barra de estado."""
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
from core.config import (APP_NAME, APP_VERSION, load_config, resource_path, save_config)
from core.downloader import DownloadRequest
from core.history import History
from core.logger import get_logger
from core.system import open_path
from ui.tab_download import DownloadTab
from ui.tab_history import HistoryTab
from ui.tab_queue import QueueTab
from ui.tab_settings import SettingsTab
from ui.theme import AMBER, GREEN, GREY, RED


class App(ctk.CTk):
    def __init__(self) -> None:
        super().__init__()
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")
        self.title(f"{APP_NAME} v{APP_VERSION}")
        self.geometry("900x860")
        self.minsize(760, 700)
        icon = resource_path("assets/icon.ico")
        if icon.exists() and sys.platform == "win32":
            try:
                self.iconbitmap(str(icon))
            except tk.TclError:
                pass

        self.log_file = get_logger()
        self.cfg = load_config()
        self.history = History()
        self.q: queue.Queue = queue.Queue()
        self.tools: dict[str, str | None] = {}
        self.installing = False
        self.log_visible = False
        self.queue = qm.QueueManager(
            on_update=lambda it: self.ui(self._on_item_update, it),
            on_log=lambda m: self.ui(self.log, m),
            on_item_done=lambda it: self.ui(self._on_item_done, it),
            on_idle=lambda: self.ui(self._on_idle))

        self._build()
        self.bind("<FocusIn>", self._on_focus)
        self.after(100, self._pump)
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
                except Exception:  # noqa: BLE001  (un fallo de UI no debe parar el bucle)
                    self.log_file.exception("Error en callback de UI")
        except queue.Empty:
            pass
        self.after(100, self._pump)

    # ----------------------------------------------------------------- interfaz
    def _build(self) -> None:
        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)

        head = ctk.CTkFrame(self, fg_color="transparent")
        head.grid(row=0, column=0, padx=20, pady=(14, 4), sticky="ew")
        head.columnconfigure(1, weight=1)
        ctk.CTkLabel(head, text=f"🎬  {APP_NAME}", font=ctk.CTkFont(size=24, weight="bold")
                     ).grid(row=0, column=0, sticky="w")
        self.update_lbl = ctk.CTkLabel(head, text="", text_color=AMBER, cursor="hand2")
        self.update_lbl.grid(row=0, column=1, sticky="e")

        # Requisitos
        req = ctk.CTkFrame(self)
        req.grid(row=1, column=0, padx=20, pady=6, sticky="ew")
        req.columnconfigure(2, weight=1)
        self.dots: dict[str, ctk.CTkLabel] = {}
        self.paths: dict[str, ctk.CTkLabel] = {}
        for i, name in enumerate(deps.TOOLS):
            dot = ctk.CTkLabel(req, text="●", text_color=GREY, font=ctk.CTkFont(size=18))
            dot.grid(row=i, column=0, padx=(12, 6), pady=1)
            ctk.CTkLabel(req, text=name, width=70, anchor="w").grid(row=i, column=1, sticky="w")
            path = ctk.CTkLabel(req, text="comprobando…", anchor="w", text_color=GREY)
            path.grid(row=i, column=2, padx=8, sticky="w")
            self.dots[name], self.paths[name] = dot, path
        self.install_btn = ctk.CTkButton(req, text="Descargar e instalar requisitos automáticamente",
                                         command=self.install_requirements, state="disabled")
        self.install_btn.grid(row=0, column=3, rowspan=2, padx=12, pady=6)
        self.install_bar = ctk.CTkProgressBar(req)
        self.install_bar.set(0)
        self.install_lbl = ctk.CTkLabel(req, text="", text_color=GREY, anchor="w")
        self.install_lbl.grid(row=3, column=0, columnspan=4, padx=12, sticky="w")

        # Pestañas
        self.tabs = ctk.CTkTabview(self)
        self.tabs.grid(row=2, column=0, padx=20, pady=6, sticky="nsew")
        for name in ("Descargar", "Cola", "Historial", "Ajustes"):
            self.tabs.add(name)
        self.tab_dl = DownloadTab(self.tabs.tab("Descargar"), self)
        self.tab_queue = QueueTab(self.tabs.tab("Cola"), self)
        self.tab_hist = HistoryTab(self.tabs.tab("Historial"), self)
        self.tab_set = SettingsTab(self.tabs.tab("Ajustes"), self)
        for t in (self.tab_dl, self.tab_queue, self.tab_hist, self.tab_set):
            t.pack(fill="both", expand=True)

        # Estado de la descarga actual + consola
        bottom = ctk.CTkFrame(self)
        bottom.grid(row=3, column=0, padx=20, pady=6, sticky="ew")
        bottom.columnconfigure(0, weight=1)
        self.bar = ctk.CTkProgressBar(bottom, height=14)
        self.bar.set(0)
        self.bar.grid(row=0, column=0, columnspan=3, padx=12, pady=(10, 4), sticky="ew")
        self.status = ctk.CTkLabel(bottom, text="Listo.", anchor="w")
        self.status.grid(row=1, column=0, padx=12, sticky="w")
        self.cancel_btn = ctk.CTkButton(bottom, text="✖ Cancelar actual", width=130, fg_color="#a93226",
                                        hover_color="#7b241c", state="disabled",
                                        command=self.queue.cancel_current)
        self.cancel_btn.grid(row=1, column=1, padx=6)
        self.open_btn = ctk.CTkButton(bottom, text="📂 Abrir carpeta", width=130, fg_color="#2b2b2b",
                                      command=self.open_output)
        self.open_btn.grid(row=1, column=2, padx=(0, 12))
        self.log_toggle = ctk.CTkButton(bottom, text="▶ Consola", width=100, height=26, fg_color="transparent",
                                        border_width=1, command=lambda: self._show_log(not self.log_visible))
        self.log_toggle.grid(row=2, column=0, padx=12, pady=8, sticky="w")
        self.log_box = ctk.CTkTextbox(self, height=130, font=ctk.CTkFont(family="Consolas", size=12),
                                      state="disabled")

    # ------------------------------------------------------------------ requisitos
    def refresh_requirements(self) -> None:
        def work():
            self.ui(self._apply_requirements, deps.check_all())
        threading.Thread(target=work, daemon=True).start()

    def _apply_requirements(self, res: dict) -> None:
        self.tools = res
        for name, path in res.items():
            self.dots[name].configure(text_color=GREEN if path else RED)
            self.paths[name].configure(text=path or "falta", text_color=GREY if path else RED)
        missing = [n for n, p in res.items() if not p]
        self.install_btn.configure(state="normal" if missing and not self.installing else "disabled")
        self.tab_dl.on_requirements_changed()
        self.tab_set.refresh_versions()

    def install_requirements(self, only: list[str] | None = None) -> None:
        missing = only or [n for n, p in self.tools.items() if not p]
        if not missing or self.installing:
            return
        self.installing = True
        self.install_btn.configure(state="disabled")
        self.install_bar.grid(row=2, column=0, columnspan=4, padx=12, pady=4, sticky="ew")
        self.install_bar.set(0)
        self.install_lbl.configure(text="", text_color=GREY)

        def prog(frac, text):
            self.ui(lambda: (self.install_bar.set(frac), self.install_lbl.configure(text=text)))

        def work():
            errors = deps.install_missing(missing, prog, lambda m: self.ui(self.log, m))
            self.ui(self._install_done, errors)
        threading.Thread(target=work, daemon=True).start()

    def _install_done(self, errors: list[str]) -> None:
        self.installing = False
        self.install_bar.grid_remove()
        self.install_lbl.configure(text="; ".join(errors) if errors else "Instalación completada ✔",
                                   text_color=RED if errors else GREEN)
        if errors:
            self._show_log(True)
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
            self.update_lbl.configure(text=f"🆕 Nueva versión {tag} disponible — clic para abrir")
            self.update_lbl.bind("<Button-1>", lambda _e: webbrowser.open(url))
        elif yt:
            self.update_lbl.configure(text=f"yt-dlp {yt[0]} → {yt[1]} disponible (Ajustes ▸ Actualizar)")
            self.update_lbl.unbind("<Button-1>")

    # --------------------------------------------------------------------- cola
    def enqueue(self, request: DownloadRequest, title: str) -> None:
        item = self.queue.add(request, title)
        self.status.configure(text=f"Añadido a la cola: {item.title[:70]}", text_color="white")
        self.tab_queue.refresh()

    def _on_item_update(self, item: qm.QueueItem) -> None:
        self.tab_queue.update_item(item)
        if item.status == qm.RUNNING:
            self.cancel_btn.configure(state="normal")
            if item.pct is None:
                if str(self.bar.cget("mode")) != "indeterminate":
                    self.bar.configure(mode="indeterminate")
                    self.bar.start()
            else:
                if str(self.bar.cget("mode")) != "determinate":
                    self.bar.stop()
                    self.bar.configure(mode="determinate")
                self.bar.set(max(0.0, min(1.0, item.pct / 100)))
            extra = f"({self.queue.pending_count()} en espera)  " if self.queue.pending_count() else ""
            self.status.configure(text=f"{extra}{item.title[:40]} — {item.text}", text_color="white")

    def _on_item_done(self, item: qm.QueueItem) -> None:
        self.bar.stop()
        self.bar.configure(mode="determinate")
        self.bar.set(1 if item.status == qm.DONE else 0)
        if item.status in (qm.DONE, qm.ERROR):
            r = item.request
            self.history.add(title=item.title, url=r.url, mode=r.mode, status=item.status,
                             out_dir=r.out_dir, filepath=item.filepath, request=asdict(r))
            self.tab_hist.refresh()
        if item.status == qm.ERROR:
            self.status.configure(text=f"✖ {item.error}", text_color=RED)
            self._show_log(True)
        elif item.status == qm.CANCELLED:
            self.status.configure(text="Descarga cancelada.", text_color=AMBER)

    def _on_idle(self) -> None:
        self.cancel_btn.configure(state="disabled")
        done = self.queue.batch_done
        if done:
            self.status.configure(text=f"✔ Cola completada ({done} descarga{'s' if done != 1 else ''}). "
                                       f"Guardado en: {self.cfg['output_dir']}", text_color=GREEN)
            if self.cfg.get("notify"):
                self.bell()
                self.title(f"✔ Descargas completadas — {APP_NAME}")
        self.tab_queue.refresh()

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
            self.status.configure(text=f"No se pudo abrir la carpeta: {exc}", text_color=RED)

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
            self.log_box.grid(row=4, column=0, padx=20, pady=(0, 12), sticky="ew")
        else:
            self.log_box.grid_remove()
        self.log_toggle.configure(text="▼ Consola" if show else "▶ Consola")

    def destroy(self) -> None:
        if self.queue.is_busy():
            self.queue.cancel_all()
        super().destroy()
