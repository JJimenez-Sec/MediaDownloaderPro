"""Utilidades de sistema multiplataforma."""
from __future__ import annotations

import os
import subprocess
import sys


def open_path(path: str) -> None:
    """Abre un archivo o carpeta con la aplicación predeterminada."""
    if sys.platform == "win32":
        os.startfile(path)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])


def reveal_file(path: str) -> None:
    """Abre el explorador mostrando el archivo seleccionado."""
    if sys.platform == "win32":
        subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
    elif sys.platform == "darwin":
        subprocess.Popen(["open", "-R", path])
    else:
        open_path(os.path.dirname(path))
