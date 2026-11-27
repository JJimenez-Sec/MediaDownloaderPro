"""Pestaña "Cola": lista de descargas con progreso individual."""
from __future__ import annotations

import customtkinter as ctk

from core import queue_manager as qm
from ui.theme import AMBER, GREEN, GREY, RED


class QueueTab(ctk.CTkFrame):
    def __init__(self, master, app) -> None:
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.rows: dict[int, dict] = {}

        top = ctk.CTkFrame(self, fg_color="transparent")
        top.pack(fill="x", pady=(0, 6))
        ctk.CTkButton(top, text="Cancelar todo", width=120, fg_color="#a93226", hover_color="#7b241c",
                      command=self._cancel_all).pack(side="left")
        ctk.CTkButton(top, text="Limpiar terminados", width=140, fg_color="#2b2b2b",
                      command=self._clear).pack(side="left", padx=8)
        self.count_lbl = ctk.CTkLabel(top, text="", text_color=GREY)
        self.count_lbl.pack(side="right")
        self.scroll = ctk.CTkScrollableFrame(self)
        self.scroll.pack(fill="both", expand=True)
        self.scroll.columnconfigure(0, weight=1)
        self.empty = ctk.CTkLabel(self.scroll, text="La cola está vacía.\nAñade URLs desde la pestaña Descargar.",
                                  text_color=GREY)
        self.empty.grid(row=0, column=0, pady=40)

    def _cancel_all(self) -> None:
        self.app.queue.cancel_all()

    def _clear(self) -> None:
        self.app.queue.clear_finished()
        self.refresh()

    def _create(self, item: qm.QueueItem) -> dict:
        frame = ctk.CTkFrame(self.scroll)
        frame.columnconfigure(0, weight=1)
        title = ctk.CTkLabel(frame, text=item.title, anchor="w", wraplength=560, justify="left",
                             font=ctk.CTkFont(weight="bold"))
        title.grid(row=0, column=0, padx=10, pady=(6, 0), sticky="w")
        status = ctk.CTkLabel(frame, text="", anchor="w", text_color=GREY, wraplength=560, justify="left")
        status.grid(row=1, column=0, padx=10, sticky="w")
        bar = ctk.CTkProgressBar(frame, height=8)
        bar.set(0)
        bar.grid(row=2, column=0, padx=10, pady=(2, 8), sticky="ew")
        retry = ctk.CTkButton(frame, text="↻", width=34, command=lambda i=item.id: self._retry(i))
        remove = ctk.CTkButton(frame, text="✖", width=34, fg_color="#a93226", hover_color="#7b241c",
                               command=lambda i=item.id: self._remove(i))
        remove.grid(row=0, column=2, rowspan=3, padx=(4, 8))
        d = {"frame": frame, "title": title, "status": status, "bar": bar, "retry": retry, "mode": "determinate"}
        self.rows[item.id] = d
        self.empty.grid_remove()
        frame.grid(row=len(self.rows) + 1, column=0, padx=2, pady=3, sticky="ew")
        return d

    def _retry(self, item_id: int) -> None:
        self.app.queue.retry(item_id)

    def _remove(self, item_id: int) -> None:
        self.app.queue.remove(item_id)
        self.refresh()

    def update_item(self, item: qm.QueueItem) -> None:
        d = self.rows.get(item.id) or self._create(item)
        color = {qm.DONE: GREEN, qm.ERROR: RED, qm.CANCELLED: AMBER}.get(item.status, GREY)
        d["status"].configure(text=item.text, text_color=color)
        if item.status == qm.RUNNING and item.pct is None:
            if d["mode"] != "indeterminate":
                d["bar"].configure(mode="indeterminate")
                d["bar"].start()
                d["mode"] = "indeterminate"
        else:
            if d["mode"] != "determinate":
                d["bar"].stop()
                d["bar"].configure(mode="determinate")
                d["mode"] = "determinate"
            d["bar"].set(max(0.0, min(1.0, (item.pct or 0) / 100)))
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
                self.rows.pop(iid)["frame"].destroy()
        for i, item in enumerate(self.app.queue.items):
            d = self.rows.get(item.id) or self._create(item)
            d["frame"].grid(row=i + 1, column=0, padx=2, pady=3, sticky="ew")
            self.update_item(item)
        if not self.rows:
            self.empty.grid()
        self._update_count()

    def _update_count(self) -> None:
        items = self.app.queue.items
        self.count_lbl.configure(text=f"{len(items)} en total · {self.app.queue.pending_count()} en espera")
