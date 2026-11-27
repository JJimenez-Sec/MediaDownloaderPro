#!/bin/bash

# Configurar variables de color ANSI
CIAN='\033[0;96m'
VERDE='\033[0;92m'
AMARILLO='\033[0;93m'
ROJO='\033[0;91m'
MAGENTA='\033[0;95m'
BLANCO='\033[0;97m'
NEGRITA='\033[1m'
RESET='\033[0m'

# Verificar prerrequisitos antes de arrancar[cite: 2]
if ! command -v yt-dlp &> /dev/null || ! command -v ffmpeg &> /dev/null; then
    clear
    echo -e "${ROJO}[Error] yt-dlp o ffmpeg no están instalados o no se encuentran en el PATH.${RESET}"[cite: 2]
    echo -e "Por favor, ejecuta primero el script de instalación de dependencias."
    echo ""
    read -p "Presiona Intro para salir..."
    exit 1
fi

# Definir ruta por defecto inicial (Equivalente a %USERPROFILE%\Downloads)[cite: 2]
OUTPUT_DIR="$HOME/Downloads/MediaDownloaderPro"

menu_principal() {
    while true; do
        # Asegurar que la carpeta elegida exista[cite: 2]
        mkdir -p "$OUTPUT_DIR" 2>/dev/null

        clear
        echo -e "${CIAN}========================================================================================${RESET}"
        echo -e "${CIAN}${NEGRITA}             MEDIA DOWNLOADER PRO v1.2 (Ubuntu) By github.com/JJimenez-Sec    ${RESET}"[cite: 2]
        echo -e "${CIAN}========================================================================================${RESET}"
        echo ""
        echo -e "${BLANCO}${NEGRITA}Directorio de descarga:${RESET} ${MAGENTA}${OUTPUT_DIR}${RESET}"[cite: 2]
        echo ""
        echo -e "${BLANCO}${NEGRITA}Selecciona una opción:${RESET}"[cite: 2]
        echo -e "  ${CIAN}[1]${RESET} Video en Máxima Calidad (Original)"[cite: 2]
        echo -e "  ${CIAN}[2]${RESET} Video estándar (Máximo 1080p)"[cite: 2]
        echo -e "  ${CIAN}[3]${RESET} Audio Extraído (Formato MP3 320kbps)"[cite: 2]
        echo -e "  ${AMARILLO}[4]${RESET} Cambiar directorio de descarga"[cite: 2]
        echo -e "  ${ROJO}[5]${RESET} Salir del programa"[cite: 2]
        echo ""
        
        read -p "Selección [1-5]: " opcion[cite: 2]

        case "$opcion" in
            1) descargar_media "video_max" ;;
            2) descargar_media "video_1080" ;;
            3) descargar_media "audio_mp3" ;;
            4) cambiar_ruta ;;
            5) salir_programa ;;
            *)
                echo -e "\n${ROJO}[!] Opción no válida.${RESET}"[cite: 2]
                sleep 2
                ;;
        esac
    done
}

cambiar_ruta() {
    clear
    echo -e "${CIAN}=======================================================${RESET}"[cite: 2]
    echo -e "${CIAN}${NEGRITA}             CONFIGURAR RUTA DE DESCARGA               ${RESET}"[cite: 2]
    echo -e "${CIAN}=======================================================${RESET}"[cite: 2]
    echo ""
    echo -e "${BLANCO}Ruta actual:${RESET} ${MAGENTA}${OUTPUT_DIR}${RESET}"[cite: 2]
    echo ""
    echo -e "${AMARILLO}» Introduce o pega la nueva ruta absoluta (ejemplo: /home/usuario/Videos):${RESET}"[cite: 2]
    echo -e "${BLANCO}(Si presionas Intro sin escribir nada, se mantendrá la actual)$RESET"[cite: 2]
    echo ""
    read -p "➔ " NUEVA_RUTA[cite: 2]

    if [ -z "$NUEVA_RUTA" ]; then[cite: 2]
        return
    fi

    # Quitar comillas si el usuario arrastró la carpeta directamente desde el gestor de archivos[cite: 2]
    NUEVA_RUTA="${NUEVA_RUTA//\"/}"
    NUEVA_RUTA="${NUEVA_RUTA% }"

    # Validar ruta[cite: 2]
    mkdir -p "$NUEVA_RUTA" 2>/dev/null
    if [ -d "$NUEVA_RUTA" ]; then[cite: 2]
        OUTPUT_DIR="$NUEVA_RUTA"[cite: 2]
        echo -e "\n${VERDE}[✓] Directorio cambiado con éxito.${RESET}"[cite: 2]
        sleep 2
    else
        echo -e "\n${ROJO}[!] La ruta introducida no es válida o no tienes permisos.${RESET}"[cite: 2]
        read -p "Presiona Intro para continuar..."[cite: 2]
    fi
}

descargar_media() {
    local modo=$1
    echo -e "\n${AMARILLO}» Introduce la URL del video o lista de reproducción:${RESET}"[cite: 2]
    read -p "➔ " url[cite: 2]

    if [ -z "$url" ]; then[cite: 2]
        echo -e "\n${ROJO}[!] La URL no puede estar vacía.${RESET}"[cite: 2]
        read -p "Presiona Intro para continuar..."[cite: 2]
        return
    fi

    echo ""
    case "$modo" in
        "video_max")
            echo -e "${CIAN}[*] Iniciando descarga en Máxima Calidad...${RESET}"[cite: 2]
            yt-dlp -f "bestvideo+bestaudio/best" --merge-output-format mp4 -o "$OUTPUT_DIR/%(title)s.%(ext)s" "$url"[cite: 2]
            ;;
        "video_1080")
            echo -e "${CIAN}[*] Iniciando descarga (Máximo 1080p)...${RESET}"[cite: 2]
            yt-dlp -f "bestvideo[height<=1080]+bestaudio/best" --merge-output-format mp4 -o "$OUTPUT_DIR/%(title)s.%(ext)s" "$url"[cite: 2]
            ;;
        "audio_mp3")
            echo -e "${CIAN}[*] Extrayendo audio en formato MP3 (320kbps)...${RESET}"[cite: 2]
            yt-dlp -x --audio-format mp3 --audio-quality 0 -o "$OUTPUT_DIR/%(title)s.%(ext)s" "$url"[cite: 2]
            ;;
    esac

    # Comprobar el código de salida de la descarga (equivalente a errorlevel)[cite: 2]
    if [ $? -eq 0 ]; then[cite: 2]
        echo -e "\n${VERDE}[✓] ¡Descarga completada con éxito!${RESET}"[cite: 2]
        echo -e "${BLANCO}Archivo guardado en:${RESET} ${MAGENTA}${OUTPUT_DIR}${RESET}"[cite: 2]
    else
        echo -e "\n${ROJO}[X] Ocurrió un error durante la descarga.${RESET}"[cite: 2]
    fi
    echo ""
    read -p "Presiona Intro para continuar..."[cite: 2]
}

salir_programa() {
    echo -e "\n${VERDE}¡Gracias por usar Media Downloader Pro! Saliendo...${RESET}"[cite: 2]
    sleep 2[cite: 2]
    exit 0
}

# Lanzar el menú principal
menu_principal