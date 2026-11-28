@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul

echo [1/4] Creando entorno virtual...
if not exist .venv (
    py -3.12 -m venv .venv 2>nul || py -3 -m venv .venv || python -m venv .venv
)
call .venv\Scripts\activate.bat || goto :error

echo [2/4] Instalando dependencias...
python -m pip install --upgrade pip >nul
pip install -r requirements.txt || goto :error

echo [3/4] Generando icono...
python tools\make_icon.py || goto :error

echo [4/4] Compilando .exe con PyInstaller...
pyinstaller --noconfirm --clean --onefile --windowed ^
  --name MediaDownloaderPro ^
  --icon assets\icon.ico ^
  --add-data "assets;assets" ^
  --collect-all customtkinter ^
  --collect-data certifi ^
  main.py || goto :error

echo.
echo Listo: dist\MediaDownloaderPro.exe
echo (bin, logs, cache, config.json y history.json se crean en %%LOCALAPPDATA%%\MediaDownloaderPro)
pause
exit /b 0

:error
echo.
echo [ERROR] La compilacion ha fallado.
pause
exit /b 1
