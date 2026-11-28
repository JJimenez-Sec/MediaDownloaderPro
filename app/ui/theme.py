"""Paleta de colores y tipografía minimalista oscura."""
from __future__ import annotations

import customtkinter as ctk

BG = "#0f1115"
CARD = "#161920"
SURFACE = "#1d212b"
SURFACE_HOVER = "#262c38"
LOG_BG = "#0b0d11"
BORDER = "#262a34"

TEXT = "#eef0f4"
MUTED = "#8b92a5"
GREY = MUTED

ACCENT = "#3b82f6"
ACCENT_HOVER = "#2563eb"

GREEN = "#22c55e"
GREEN_BG = "#12261c"
RED = "#ef4444"
RED_SOFT = "#f87171"
RED_BG = "#2a1417"
RED_BG_HOVER = "#3d1b20"
AMBER = "#f59e0b"
SPOTIFY = "#1db954"


def ui_font(size: int = 13, weight: str = "normal", family: str | None = None) -> ctk.CTkFont:
    kwargs = {"size": size, "weight": weight}
    if family:
        kwargs["family"] = family
    return ctk.CTkFont(**kwargs)
