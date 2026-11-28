#!/bin/bash
# Compila "Media Downloader Pro.app" y el instalador .pkg para Apple Silicon (arm64).
# Ejecutar EN UN MAC con Apple Silicon:  chmod +x build_pkg.sh && ./build_pkg.sh
set -euo pipefail
cd "$(dirname "$0")"

APP_NAME="MediaDownloaderPro"
VERSION="2.1.0"
IDENTIFIER="com.jjimenezsec.mediadownloaderpro"

if [ "$(uname -m)" != "arm64" ]; then
  echo "[AVISO] Este Mac no es Apple Silicon (arm64); el resultado no sera arm64."
fi

echo "[1/5] Entorno virtual..."
# Necesita un Python con Tk: python.org (recomendado 3.12) o 'brew install python-tk@3.12'
PY=$(command -v python3.12 || command -v python3)
"$PY" -m venv .venv
source .venv/bin/activate

echo "[2/5] Dependencias..."
pip install --upgrade pip >/dev/null
pip install -r requirements.txt

echo "[3/5] Iconos..."
python tools/make_icon.py

echo "[4/5] PyInstaller (.app)..."
rm -rf build dist
pyinstaller --noconfirm --clean --windowed --onedir \
  --name "$APP_NAME" \
  --icon assets/icon.icns \
  --osx-bundle-identifier "$IDENTIFIER" \
  --target-architecture arm64 \
  --add-data "assets:assets" \
  --collect-all customtkinter \
  --collect-data certifi \
  main.py
# Firma ad-hoc (sin cuenta de desarrollador) para que arranque en Apple Silicon
codesign --force --deep --sign - "dist/$APP_NAME.app"

echo "[5/5] Creando .pkg..."
rm -rf pkgroot && mkdir -p pkgroot/Applications
cp -R "dist/$APP_NAME.app" pkgroot/Applications/
pkgbuild --root pkgroot --identifier "$IDENTIFIER" --version "$VERSION" \
  --install-location / "dist/$APP_NAME-$VERSION-arm64.pkg"
rm -rf pkgroot

echo
echo "==> Listo: dist/$APP_NAME-$VERSION-arm64.pkg"
