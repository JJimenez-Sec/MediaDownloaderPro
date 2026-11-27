@echo off
:: Configurar codificación de caracteres a UTF-8
chcp 65001 >nul

:: Definir colores ANSI
set "ESC="
set "CIAN=%ESC%[96m"
set "VERDE=%ESC%[92m"
set "AMARILLO=%ESC%[93m"
set "ROJO=%ESC%[91m"
set "MAGENTA=%ESC%[95m"
set "BLANCO=%ESC%[97m"
set "NEGRITA=%ESC%[1m"
set "RESET=%ESC%[0m"

:: Verificar si yt-dlp y ffmpeg están instalados
where yt-dlp >nul 2>nul
if %errorlevel% neq 0 (
    echo %ROJO%[Error] yt-dlp no está instalado o no se encuentra en el PATH.%RESET%
    echo Instálalo ejecutando: winget install yt-dlp.yt-dlp
    pause
    exit /b
)

where ffmpeg >nul 2>nul
if %errorlevel% neq 0 (
    echo %ROJO%[Error] ffmpeg no está instalado o no se encuentra en el PATH.%RESET%
    echo Instálalo ejecutando: winget install eliasoenal.ffmpeg
    pause
    exit /b
)

:: Definir ruta por defecto inicial
set "OUTPUT_DIR=%USERPROFILE%\Downloads\MediaDownloaderPro"

:MENU
:: Asegurar que la carpeta elegida exista antes de mostrar el menú o descargar
if not exist "%OUTPUT_DIR%" mkdir "%OUTPUT_DIR%" 2>nul

cls
echo %CIAN%========================================================================================%RESET%
echo %CIAN%%NEGRITA%             MEDIA DOWNLOADER PRO v1.2 (Windows) By github.com/JJimenez-Sec    %RESET%
echo %CIAN%========================================================================================%RESET%
echo.
echo %BLANCO%%NEGRITA%Directorio de descarga:%RESET% %MAGENTA% %OUTPUT_DIR% %RESET%
echo.
echo %BLANCO%%NEGRITA%Selecciona una opción:%RESET%
echo   %CIAN%[1]%RESET% Video en Máxima Calidad (Original)
echo   %CIAN%[2]%RESET% Video estándar (Máximo 1080p)
echo   %CIAN%[3]%RESET% Audio Extraído (Formato MP3 320kbps)
echo   %AMARILLO%[4]%RESET% Cambiar directorio de descarga
echo   %ROJO%[5]%RESET% Salir del programa
echo.

set /p "opcion=Selección [1-5]: "

if "%opcion%"=="1" goto VIDEO_MAX
if "%opcion%"=="2" goto VIDEO_1080
if "%opcion%"=="3" goto AUDIO_MP3
if "%opcion%"=="4" goto CAMBIAR_RUTA
if "%opcion%"=="5" goto SALIR

echo.
echo %ROJO%[!] Opción no válida.%RESET%
timeout /t 2 >nul
goto MENU

:CAMBIAR_RUTA
cls
echo %CIAN%=======================================================%RESET%
echo %CIAN%%NEGRITA%             CONFIGURAR RUTA DE DESCARGA               %RESET%
echo %CIAN%=======================================================%RESET%
echo.
echo %BLANCO%Ruta actual:%RESET% %MAGENTA% %OUTPUT_DIR% %RESET%
echo.
echo %AMARILLO%» Introduce o pega la nueva ruta absoluta (ejemplo: D:\Videos\Youtube):%RESET%
echo %BLANCO%(Si presionas Intro sin escribir nada, se mantendrá la actual)%RESET%
echo.
set /p "NUEVA_RUTA=➔ "

if "%NUEVA_RUTA%"=="" goto MENU

:: Quitar comillas si el usuario las incluyó al arrastrar o pegar la carpeta
set "NUEVA_RUTA=%NUEVA_RUTA:"=%"

:: Validar si la ruta es válida o se puede crear
mkdir "%NUEVA_RUTA%" 2>nul
if exist "%NUEVA_RUTA%" (
    set "OUTPUT_DIR=%NUEVA_RUTA%"
    echo.
    echo %VERDE%[✓] Directorio cambiado con éxito.%RESET%
    timeout /t 2 >nul
) else (
    echo.
    echo %ROJO%[!] La ruta introducida no es válida o no tienes permisos.%RESET%
    pause
)
goto MENU

:VIDEO_MAX
echo.
echo %AMARILLO%» Introduce la URL del video o lista de reproducción:%RESET%
set /p "url=➔ "
if "%url%"=="" goto URL_VACIA

echo.
echo %CIAN%[*] Iniciando descarga en Máxima Calidad...%RESET%
yt-dlp -f "bestvideo+bestaudio/best" --merge-output-format mp4 -o "%OUTPUT_DIR%\%%(title)s.%%(ext)s" "%url%"
goto FINALIZAR

:VIDEO_1080
echo.
echo %AMARILLO%» Introduce la URL del video o lista de reproducción:%RESET%
set /p "url=➔ "
if "%url%"=="" goto URL_VACIA

echo.
echo %CIAN%[*] Iniciando descarga (Máximo 1080p)...%RESET%
yt-dlp -f "bestvideo[height<=1080]+bestaudio/best" --merge-output-format mp4 -o "%OUTPUT_DIR%\%%(title)s.%%(ext)s" "%url%"
goto FINALIZAR

:AUDIO_MP3
echo.
echo %AMARILLO%» Introduce la URL del video o lista de reproducción:%RESET%
set /p "url=➔ "
if "%url%"=="" goto URL_VACIA

echo.
echo %CIAN%[*] Extrayendo audio en formato MP3 (320kbps)...%RESET%
yt-dlp -x --audio-format mp3 --audio-quality 0 -o "%OUTPUT_DIR%\%%(title)s.%%(ext)s" "%url%"
goto FINALIZAR

:URL_VACIA
echo.
echo %ROJO%[!] La URL no puede estar vacía.%RESET%
pause
goto MENU

:FINALIZAR
echo.
if %errorlevel% equ 0 (
    echo %VERDE%[✓] ¡Descarga completada con éxito!%RESET%
    echo %BLANCO%Archivo guardado en:%RESET% %MAGENTA% %OUTPUT_DIR% %RESET%
) else (
    echo %ROJO%[X] Ocurrió un error durante la descarga.%RESET%
)
echo.
pause
goto MENU

:SALIR
echo.
echo %VERDE%¡Gracias por usar Media Downloader Pro! Saliendo...%RESET%
timeout /t 2 >nul
exit /b