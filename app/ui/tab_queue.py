"""Pestaña "Cola": lista de descargas con progreso individual."""
from __future__ import annotations

import customtkinter as ctk

from core import queue_manager as qm
from ui.theme import (
    AMBER, BORDER, GREEN, MUTED, RED_BG, RED_BG_HOVER, RED_SOFT,
    SURFACE, SURFACE_HOVER, TEXT, ui_font,
)
from ui.widgets import Card, SmoothProgressBar


class QueueTab(ctk.CTkFrame):
    def __init__(self, master, app) -> None:
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.rows: dict[int, dict] = {}

        top = ctk.CTkFrame(self, fg_color="transparent")
        top.pack(fill="x", pady=(0, 8))
        ctk.CTkButton(
            top, text="Cancelar todo", width=116, height=30, corner_radius=8,
            fg_color=RED_BG, hover_color=RED_BG_HOVER, text_color=RED_SOFT,
            border_width=1, border_color="#4a1d22", font=ui_font(12),
            command=self._cancel_all).pack(side="left")
        ctk.CTkButton(
            top, text="Limpiar terminados", width=138, height=30, corner_radius=8,
            fg_color=SURFACE, hover_color=SURFACE_HOVER, text_color=TEXT,
            border_width=1, border_color=BORDER, font=ui_font(12),
            command=self._clear).pack(side="left", padx=8)
        self.count_lbl = ctk.CTkLabel(top, text="", text_color=MUTED, font=ui_font(12))
        self.count_lbl.pack(side="right")

        self.scroll = ctk.CTkScrollableFrame(self, fg_color="transparent")
        self.scroll.pack(fill="both", expand=True)
        self.scroll.columnconfigure(0, weight=1)
        self.empty = ctk.CTkLabel(
            self.scroll,
            text="La cola está vacía\nAñade enlaces desde la pestaña Descargar.",
            text_color=MUTED, font=ui_font(13))
        self.empty.grid(row=0, column=0, pady=48)

    def _cancel_all(self) -> None:
        self.app.queue.cancel_all()

    def _clear(self) -> None:
        self.app.queue.clear_finished()
        self.refresh()

    def _create(self, item: qm.QueueItem) -> dict:
        frame = Card(self.scroll, corner_radius=10)
        frame.columnconfigure(0, weight=1)

        title = ctk.CTkLabel(frame, text=item.title, anchor="w", wraplength=580, justify="left",
                             text_color=TEXT, font=ui_font(13, "bold"))
        title.grid(row=0, column=0, padx=14, pady=(10, 2), sticky="w")

        status = ctk.CTkLabel(frame, text="", anchor="w", text_color=MUTED,
                              wraplength=580, justify="left", font=ui_font(12))
        status.grid(row=1, column=0, padx=14, sticky="w")

        bar = SmoothProgressBar(frame, height=6)
        bar.grid(row=2, column=0, padx=14, pady=(6, 10), sticky="ew")

        retry = ctk.CTkButton(
            frame, text="↻", width=32, height=30, corner_radius=8,
            fg_color=SURFACE, hover_color=SURFACE_HOVER, text_color=TEXT,
            border_width=1, border_color=BORDER,
            command=lambda i=item.id: self._retry(i))
        remove = ctk.CTkButton(
            frame, text="✕", width=32, height=30, corner_radius=8,
            fg_color=RED_BG, hover_color=RED_BG_HOVER, text_color=RED_SOFT,
            border_width=1, border_color="#4a1d22",
            command=lambda i=item.id: self._remove(i))
        remove.grid(row=0, column=2, rowspan=3, padx=(4, 12))

        d = {"frame": frame, "title": title, "status": status, "bar": bar, "retry": retry}
        self.rows[item.id] = d
        self.empty.grid_remove()
        frame.grid(row=len(self.rows) + 1, column=0, pady=4, sticky="ew")
        return d

    def _retry(self, item_id: int) -> None:
        self.app.queue.retry(item_id)

    def _remove(self, item_id: int) -> None:
        self.app.queue.remove(item_id)
        self.refresh()

    def update_item(self, item: qm.QueueItem) -> None:
        d = self.rows.get(item.id) or self._create(item)
        color = {
            qm.DONE: GREEN, qm.ERROR: RED_SOFT, qm.CANCELLED: AMBER, qm.RUNNING: TEXT,
        }.get(item.status, MUTED)
        d["status"].configure(text=item.text, text_color=color)
        if item.status == qm.RUNNING:
            d["bar"].set_percent(item.pct)
        elif item.status == qm.DONE:
            d["bar"].complete()
        elif item.status in (qm.ERROR, qm.CANCELLED, qm.PENDING):
            d["bar"].reset()

        if item.status in (qm.ERROR, qm.CANCELLED):
            d["retry"].grid(row=0, column=1, rowspan=3, padx=4)
        else:
            d["retry"].grid_remove()
        self._update_count()

    def refresh(self) -> None:
        """Sincroniza las filas con la cola (tras eliminar/limpiar)."""
        alive = {i.id: i for i in self.app.queue.items}
        for iid in list(self.rows):
            if iid not in alive:
                entry = self.rows.pop(iid)
                entry["bar"].reset()
                entry["frame"].destroy()
        for i, item in enumerate(self.app.queue.items):
            d = self.rows.get(item.id) or self._create(item)
            d["frame"].grid(row=i + 1, column=0, pady=4, sticky="ew")
            self.update_item(item)
        if not self.rows:
            self.empty.grid()
        self._update_count()

    def _update_count(self) -> None:
        items = self.app.queue.items
        self.count_lbl.configure(text=f"{len(items)} en total · {self.app.queue.pending_count()} en espera")
