"""Pestaña "Historial": descargas anteriores con acciones rápidas."""
from __future__ import annotations

import os
from dataclasses import fields

import customtkinter as ctk

from core.downloader import DownloadRequest
from core.system import open_path, reveal_file
from ui.theme import GREEN, GREY, RED

_REQ_FIELDS = {f.name for f in fields(DownloadRequest)}


class HistoryTab(ctk.CTkFrame):
    def __init__(self, master, app) -> None:
        super().__init__(master, fg_color="transparent")
        self.app = app
        top = ctk.CTkFrame(self, fg_color="transparent")
        top.pack(fill="x", pady=(0, 6))
        ctk.CTkButton(top, text="Borrar historial", width=130, fg_color="#2b2b2b", command=self._clear
                      ).pack(side="left")
        self.scroll = ctk.CTkScrollableFrame(self)
        self.scroll.pack(fill="both", expand=True)
        self.scroll.columnconfigure(0, weight=1)
        self.refresh()

    def _clear(self) -> None:
        self.app.history.clear()
        self.refresh()

    def refresh(self) -> None:
        for w in self.scroll.winfo_children():
            w.destroy()
        entries = self.app.history.entries
        if not entries:
            ctk.CTkLabel(self.scroll, text="Aún no hay descargas en el historial.", text_color=GREY
                         ).grid(row=0, column=0, pady=40)
            return
        for i, e in enumerate(entries[:100]):
            ok = e.get("status") == "done"
            row = ctk.CTkFrame(self.scroll)
            row.grid(row=i, column=0, padx=2, pady=3, sticky="ew")
            row.columnconfigure(0, weight=1)
            ctk.CTkLabel(row, text=f"{'✔' if ok else '✖'}  {e.get('title', '')}", anchor="w", wraplength=500,
                         justify="left", text_color=GREEN if ok else RED
                         ).grid(row=0, column=0, padx=10, pady=(6, 0), sticky="w")
            ctk.CTkLabel(row, text=f"{e.get('date', '')}  ·  {e.get('mode', '')}", anchor="w", text_color=GREY
                         ).grid(row=1, column=0, padx=10, pady=(0, 6), sticky="w")
            if ok:
                ctk.CTkButton(row, text="▶", width=34, command=lambda e=e: self._open(e)
                              ).grid(row=0, column=1, rowspan=2, padx=2)
                ctk.CTkButton(row, text="📂", width=34, fg_color="#2b2b2b", command=lambda e=e: self._reveal(e)
                              ).grid(row=0, column=2, rowspan=2, padx=2)
            ctk.CTkButton(row, text="↻", width=34, fg_color="#2b2b2b", command=lambda e=e: self._again(e)
                          ).grid(row=0, column=3, rowspan=2, padx=(2, 8))

    def _open(self, e: dict) -> None:
        fp = e.get("filepath", "")
        try:
            open_path(fp if fp and os.path.exists(fp) else e.get("out_dir", ""))
        except OSError as exc:
            self.app.status.configure(text=f"No se pudo abrir: {exc}", text_color=RED)

    def _reveal(self, e: dict) -> None:
        fp = e.get("filepath", "")
        try:
            if fp and os.path.exists(fp):
                reveal_file(fp)
            else:
                open_path(e.get("out_dir", ""))
        except OSError as exc:
            self.app.status.configure(text=f"No se pudo abrir: {exc}", text_color=RED)

    def _again(self, e: dict) -> None:
        data = {k: v for k, v in (e.get("request") or {}).items() if k in _REQ_FIELDS}
        try:
            req = DownloadRequest(**data)
        except TypeError:
            self.app.status.configure(text="No se puede repetir esta descarga.", text_color=RED)
            return
        self.app.enqueue(req, e.get("title", req.url))
