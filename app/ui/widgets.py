"""Componentes visuales reutilizables con estética minimalista y progreso seguro."""
from __future__ import annotations

from typing import Optional

import customtkinter as ctk

from ui.theme import ACCENT, BORDER, CARD


class Card(ctk.CTkFrame):
    """Contenedor sobrio con fondo #161920 y borde sutil #262a34."""

    def __init__(self, master, **kwargs) -> None:
        kwargs.setdefault("fg_color", CARD)
        kwargs.setdefault("border_width", 1)
        kwargs.setdefault("border_color", BORDER)
        kwargs.setdefault("corner_radius", 12)
        super().__init__(master, **kwargs)


class SmoothProgressBar(ctk.CTkProgressBar):
    """Barra de progreso que gestiona de forma segura transiciones determinate <-> indeterminate."""

    def __init__(self, master, height: int = 8, **kwargs) -> None:
        kwargs.setdefault("fg_color", BORDER)
        kwargs.setdefault("progress_color", ACCENT)
        kwargs.setdefault("corner_radius", 4)
        kwargs.setdefault("border_width", 0)
        super().__init__(master, height=height, **kwargs)
        self._indeterminate = False
        self._running = False
        self.set(0.0)

    def _stop_anim(self) -> None:
        if self._running:
            self.stop()
            self._running = False

    def set_fraction(self, value: Optional[float]) -> None:
        """Actualiza a fracción 0..1 o None para modo indeterminado animado."""
        if value is None:
            if not self._indeterminate:
                self.configure(mode="indeterminate")
                self._indeterminate = True
            if not self._running:
                self.start()
                self._running = True
            return

        self._stop_anim()
        if self._indeterminate:
            self.configure(mode="determinate")
            self._indeterminate = False
        self.set(max(0.0, min(1.0, float(value))))

    def set_percent(self, value: Optional[float]) -> None:
        self.set_fraction(None if value is None else value / 100.0)

    def reset(self) -> None:
        self.set_fraction(0.0)

    def complete(self) -> None:
        self.set_fraction(1.0)

    def destroy(self) -> None:
        self._stop_anim()
        super().destroy()
