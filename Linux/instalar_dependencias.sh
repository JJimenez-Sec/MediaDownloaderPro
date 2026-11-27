#!/bin/bash

# Ajustar el tamaño de la ventana (80 columnas de ancho x 25 líneas de alto)
printf '\e[8;25;80t'

# Definir colores ANSI profesionales
CIAN='\033[0;96m'
VERDE='\033[0;92m'
AMARILLO='\033[0;93m'
ROJO='\033[0;91m'
BLANCO='\033[0;97m'
NEGRITA='\033[1m'
RESET='\033[0m'

clear
echo -e "${CIAN}========================================================================${RESET}"
echo -e "${CIAN}${NEGRITA}         ENTORNO DE INSTALACIÓN By github.com/JJimenez-Sec        ${RESET}"
echo -e "${CIAN}========================================================================${RESET}"
echo ""
echo -e "${BLANCO}Este script verificará e instalará las dependencias necesarias.${RESET}"
echo ""

# Actualizar repositorios de Ubuntu antes de instalar si falta alguna herramienta
verificar_y_actualizar_apt() {
    echo -e "${CIAN}[*] Actualizando índices de paquetes (apt update)...${RESET}"
    sudo apt update -y
}

# 1. VERIFICAR YT-DLP
echo -e "${BLANCO}[*] Comprobando yt-dlp...${RESET}"
if command -v yt-dlp &> /dev/null; then
    echo -e "${VERDE}[✓] yt-dlp ya está instalado en el sistema.${RESET}"
else
    echo -e "${AMARILLO}[!] yt-dlp no detectado. Instalando mediante APT...${RESET}"
    verificar_y_actualizar_apt
    sudo apt install yt-dlp -y
    if [ $? -eq 0 ]; then
        echo -e "${VERDE}[✓] yt-dlp instalado correctamente.${RESET}"
    else
        echo -e "${ROJO}[X] Error al instalar yt-dlp.${RESET}"
    fi
fi
echo ""

# 2. VERIFICAR FFMPEG
echo -e "${BLANCO}[*] Comprobando ffmpeg...${RESET}"
if command -v ffmpeg &> /dev/null; then
    echo -e "${VERDE}[✓] ffmpeg ya está instalado en el sistema.${RESET}"
else
    echo -e "${AMARILLO}[!] ffmpeg no detectado. Instalando mediante APT...${RESET}"
    if ! [ -x "$(command -v yt-dlp)" ]; then
        verificar_y_actualizar_apt
    fi
    sudo apt install ffmpeg -y
    if [ $? -eq 0 ]; then
        echo -e "${VERDE}[✓] ffmpeg instalado correctamente.${RESET}"
    else
        echo -e "${ROJO}[X] Error al instalar ffmpeg.${RESET}"
    fi
fi
echo ""

echo -e "${CIAN}========================================================================${RESET}"
echo -e "${VERDE}${NEGRITA}              Proceso de verificación finalizado          ${RESET}"
echo -e "${CIAN}========================================================================${RESET}"
echo -e "${BLANCO}Nota: Si se ha instalado algún paquete nuevo, es posible que debas${RESET}"
echo -e "${BLANCO}reiniciar la consola de comandos para aplicar los cambios.${RESET}"
echo ""
read -p "Presiona Intro para salir..."
exit 0