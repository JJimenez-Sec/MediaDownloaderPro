@echo off
:: Ajustar el tamaño de la ventana
mode con: cols=80 lines=25

chcp 65001 >nul

echo Comprobando entorno...
echo.

:: Verificar Winget
where winget >nul 2>nul
if %errorlevel% neq 0 (
    echo [ERROR] No se encuentra 'winget'. 
    echo Si usas una version antigua de Windows 10, actualiza el 'App Installer' en la Store.
    pause
    exit
)

echo [+] Winget detectado. Iniciando instalacion profesional...
timeout /t 2 >nul

@echo off
:: Configurar codificación de caracteres a UTF-8
chcp 65001 >nul

:: Definir colores ANSI
set "ESC="
set "CIAN=%ESC%[96m"
set "VERDE=%ESC%[92m"
set "AMARILLO=%ESC%[93m"
set "ROJO=%ESC%[91m"
set "BLANCO=%ESC%[97m"
set "NEGRITA=%ESC%[1m"
set "RESET=%ESC%[0m"

cls
echo %CIAN%========================================================================%RESET%
echo %CIAN%%NEGRITA%         ENTORNO DE INSTALACIÓN By github.com/JJimenez-Sec        %RESET%
echo %CIAN%========================================================================%RESET%
echo.
echo %BLANCO%Este script verificará e instalará las dependencias necesarias.%RESET%
echo.

:: 1. VERIFICAR YT-DLP
echo %BLANCO%[*] Comprobando yt-dlp...%RESET%
where yt-dlp >nul 2>nul
if %errorlevel% equ 0 (
    echo %VERDE%[✓] yt-dlp ya está instalado en el sistema.%RESET%
) else (
    echo %AMARILLO%[!] yt-dlp no detectado. Instalando mediante Winget...%RESET%
    winget install yt-dlp.yt-dlp --source winget
    if %errorlevel% equ 0 (
        echo %VERDE%[✓] yt-dlp instalado correctamente.%RESET%
    ) else (
        echo %ROJO%[X] Error al instalar yt-dlp. Intenta ejecutar como Administrador.%RESET%
    )
)
echo.

:: 2. VERIFICAR FFMPEG
echo %BLANCO%[*] Comprobando ffmpeg...%RESET%
where ffmpeg >nul 2>nul
if %errorlevel% equ 0 (
    echo %VERDE%[✓] ffmpeg ya está instalado en el sistema.%RESET%
) else (
    echo %AMARILLO%[!] ffmpeg no detectado. Instalando mediante Winget...%RESET%
    winget install eliasoenal.ffmpeg --source winget
    if %errorlevel% equ 0 (
        echo %VERDE%[✓] ffmpeg instalado correctamente.%RESET%
    ) else (
        echo %ROJO%[X] Error al instalar ffmpeg. Intenta ejecutar como Administrador.%RESET%
    )
)
echo.

echo %CIAN%========================================================================%RESET%
echo %VERDE%%NEGRITA%              Proceso de verificación finalizado          %RESET%
echo %CIAN%========================================================================%RESET%
echo %BLANCO%Nota: Si se ha instalado algún paquete nuevo, es posible que debas%RESET%
echo %BLANCO%reiniciar la consola de comandos para aplicar los cambios.%RESET%
echo.
pause
exit /b