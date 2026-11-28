; Instalador de Windows (Inno Setup 6). Compilar tras generar dist\MediaDownloaderPro.exe:
;   iscc installer\MediaDownloaderPro.iss
#define AppName "Media Downloader Pro"
#define AppVersion "2.1.0"

[Setup]
AppId={{B7C1E0D4-5A0E-4C2B-9F4E-6D1F0C3A7A11}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=JJimenez-Sec
DefaultDirName={localappdata}\Programs\MediaDownloaderPro
DefaultGroupName={#AppName}
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=MediaDownloaderPro-Setup-{#AppVersion}
SetupIconFile=..\assets\icon.ico
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\MediaDownloaderPro.exe

[Languages]
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"

[Tasks]
Name: "desktopicon"; Description: "Crear icono en el escritorio"; GroupDescription: "Iconos:"

[Files]
Source: "..\dist\MediaDownloaderPro.exe"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\MediaDownloaderPro.exe"
Name: "{userdesktop}\{#AppName}"; Filename: "{app}\MediaDownloaderPro.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\MediaDownloaderPro.exe"; Description: "Ejecutar {#AppName}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; Los datos del usuario (binarios, ajustes, historial, logs) viven en %LOCALAPPDATA%\MediaDownloaderPro
Type: filesandordirs; Name: "{localappdata}\MediaDownloaderPro"
