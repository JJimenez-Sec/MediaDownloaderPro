"""Pestaña "Historial": descargas anteriores con acciones rápidas."""
from __future__ import annotations

import os
from dataclasses import fields

import customtkinter as ctk

from core.downloader import DownloadRequest
from core.system import open_path, reveal_file
from ui.theme import BORDER, GREEN, MUTED, RED_SOFT, SURFACE, SURFACE_HOVER, TEXT, ui_font
from ui.widgets import Card

_REQ_FIELDS = {f.name for f in fields(DownloadRequest)}


class HistoryTab(ctk.CTkFrame):
    def __init__(self, master, app) -> None:
        super().__init__(master, fg_color="transparent")
        self.app = app
        top = ctk.CTkFrame(self, fg_color="transparent")
        top.pack(fill="x", pady=(0, 8))
        ctk.CTkButton(
            top, text="Borrar historial", width=124, height=30, corner_radius=8,
            fg_color=SURFACE, hover_color=SURFACE_HOVER, text_color=TEXT,
            border_width=1, border_color=BORDER, font=ui_font(12),
            command=self._clear).pack(side="left")

        self.scroll = ctk.CTkScrollableFrame(self, fg_color="transparent")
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
            ctk.CTkLabel(self.scroll, text="Aún no hay descargas en el historial.",
                         text_color=MUTED, font=ui_font(13)).grid(row=0, column=0, pady=48)
            return
        for i, e in enumerate(entries[:100]):
            ok = e.get("status") == "done"
            row = Card(self.scroll, corner_radius=10)
            row.grid(row=i, column=0, pady=4, sticky="ew")
            row.columnconfigure(1, weight=1)

            ctk.CTkLabel(row, text="●", text_color=GREEN if ok else RED_SOFT, font=ui_font(12)
                         ).grid(row=0, column=0, rowspan=2, padx=(12, 8))
            ctk.CTkLabel(row, text=e.get("title", ""), anchor="w", wraplength=500, justify="left",
                         text_color=TEXT, font=ui_font(13, "bold")
                         ).grid(row=0, column=1, pady=(8, 0), sticky="w")
            ctk.CTkLabel(row, text=f"{e.get('date', '')}  ·  {e.get('mode', '')}",
                         anchor="w", text_color=MUTED, font=ui_font(11)
                         ).grid(row=1, column=1, pady=(0, 8), sticky="w")

            if ok:
                ctk.CTkButton(
                    row, text="Abrir", width=60, height=28, corner_radius=7,
                    fg_color=SURFACE, hover_color=SURFACE_HOVER, text_color=TEXT,
                    border_width=1, border_color=BORDER, font=ui_font(11),
                    command=lambda e=e: self._open(e)).grid(row=0, column=2, rowspan=2, padx=3)
                ctk.CTkButton(
                    row, text="Carpeta", width=68, height=28, corner_radius=7,
                    fg_color=SURFACE, hover_color=SURFACE_HOVER, text_color=TEXT,
                    border_width=1, border_color=BORDER, font=ui_font(11),
                    command=lambda e=e: self._reveal(e)).grid(row=0, column=3, rowspan=2, padx=3)
            ctk.CTkButton(
                row, text="Repetir", width=66, height=28, corner_radius=7,
                fg_color=SURFACE, hover_color=SURFACE_HOVER, text_color=TEXT,
                border_width=1, border_color=BORDER, font=ui_font(11),
                command=lambda e=e: self._again(e)).grid(row=0, column=4, rowspan=2, padx=(3, 12))

    def _open(self, e: dict) -> None:
        fp = e.get("filepath", "")
        try:
            open_path(fp if fp and os.path.exists(fp) else e.get("out_dir", ""))
        except OSError as exc:
            self.app.status.configure(text=f"No se pudo abrir: {exc}", text_color=RED_SOFT)

    def _reveal(self, e: dict) -> None:
        fp = e.get("filepath", "")
        try:
            if fp and os.path.exists(fp):
                reveal_file(fp)
            else:
                open_path(e.get("out_dir", ""))
        except OSError as exc:
            self.app.status.configure(text=f"No se pudo abrir: {exc}", text_color=RED_SOFT)

    def _again(self, e: dict) -> None:
        data = {k: v for k, v in (e.get("request") or {}).items() if k in _REQ_FIELDS}
        try:
            req = DownloadRequest(**data)
        except TypeError:
            self.app.status.configure(text="No se puede repetir esta descarga.", text_color=RED_SOFT)
            return
        self.app.enqueue(req, e.get("title", req.url))
