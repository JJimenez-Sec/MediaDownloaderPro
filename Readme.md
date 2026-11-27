# Media Downloader Pro 🚀

Descargador de vídeo y audio con interfaz moderna (modo oscuro) para **Windows** y **macOS (Apple Silicon)**, basado en [yt-dlp](https://github.com/yt-dlp/yt-dlp), [ffmpeg](https://ffmpeg.org) y [spotdl](https://github.com/spotDL/spotify-downloader). Además conserva los scripts de terminal originales (v1.2) para Windows, macOS y Linux.

Desarrollado por **@JJimenez-Sec**.

## ✨ Aplicación de escritorio (v2.1) — carpeta [`app/`](app)

- **Requisitos automáticos:** detecta `yt-dlp`, `ffmpeg` y `spotdl` (en `./bin` o en el `PATH`) y los instala con un clic. El `yt-dlp` descargado se verifica con SHA-256.
- **Motor inteligente:** Spotify → `spotdl` (solo audio); cualquier otra web → `yt-dlp`.
- **Máxima calidad preseleccionada:** analiza los formatos y propone resolución/fps/códec (vídeo) o bitrate/códec (audio).
- **Cola de descargas** con progreso individual, cancelar y reintentar.
- **Historial** con acceso al archivo, a su carpeta y botón "repetir".
- **Playlists** (todo o solo elementos concretos), **recorte** por tiempo, **subtítulos** (incrustados o `.srt`), **miniatura/carátula** y metadatos incrustados.
- **Cookies del navegador**, límite de velocidad y plantilla de nombre configurables.
- **Actualizar yt-dlp** desde la propia app y aviso de nuevas versiones.
- Consola de logs colapsable, archivo de log con rotación, detección de URL en el portapapeles.

### Descargas
Ve a [Releases](../../releases): `MediaDownloaderPro.exe` (Windows) o `MediaDownloaderPro-*-arm64.pkg` (macOS Apple Silicon).

> Los binarios no están firmados: en Windows pulsa *Más información → Ejecutar de todos modos* (SmartScreen); en macOS, clic derecho → *Abrir* la primera vez.

### Ejecutar desde el código
```bash
cd app
python -m venv .venv && .venv\Scripts\activate   # macOS: source .venv/bin/activate
pip install -r requirements.txt
python main.py
```

### Compilar
| Sistema | Comando |
|---|---|
| Windows `.exe` | `app\build_exe.bat` |
| Windows instalador | compilar el `.exe` y luego `iscc app\installer\MediaDownloaderPro.iss` (Inno Setup) |
| macOS `.pkg` (arm64) | `cd app && ./build_pkg.sh` |

También se compilan automáticamente con GitHub Actions al subir una etiqueta (`git tag v2.1.0 && git push --tags`).

### Tests
```bash
cd app && python -m unittest discover -s tests -v
```

## 📁 Estructura

```text
├── app/                  # Aplicación de escritorio (Python + CustomTkinter)
│   ├── main.py
│   ├── core/             # dependencias, descargas, cola, historial, actualizaciones
│   ├── ui/               # ventana y pestañas
│   ├── tests/
│   ├── installer/        # script de Inno Setup
│   ├── build_exe.bat     # Windows
│   └── build_pkg.sh      # macOS arm64
├── Windows/ Mac/ Linux/  # scripts de terminal originales (v1.2)
└── .github/workflows/    # CI y releases
```

## ⚖️ Aviso legal
Descarga únicamente contenido sobre el que tengas derechos o permiso. Respeta los términos de servicio de cada plataforma y la legislación de derechos de autor de tu país.

## 📄 Licencia
[MIT](LICENSE)
