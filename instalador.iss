; Instalador de Windows (Inno Setup 6). Se compila en CI con:
;   iscc /DVersion=0.3.0 instalador.iss
;
; Instala el programa en Archivos de programa\BuscadorDePuestos (requiere UAC).
; Los datos del usuario viven en %APPDATA%\BuscadorDePuestos y este
; instalador NUNCA los toca: actualizar no borra ofertas ni perfil.

#ifndef Version
  #define Version "0.0.0"
#endif

#define Nombre "Buscador de Puestos"
#define Ejecutable "BuscadorDePuestos.exe"

[Setup]
LicenseFile=EULA.txt
AppId={{8E7C2B41-5D3A-4F6E-9C1B-2A7D4E8F0B63}
AppName={#Nombre}
AppVersion={#Version}
AppPublisher=MREmmanuel09
AppPublisherURL=https://github.com/MREmmanuel09/BuscadorDePuestos
DefaultDirName={autopf}\BuscadorDePuestos
DefaultGroupName={#Nombre}
DisableProgramGroupPage=yes
OutputDir=dist
OutputBaseFilename=BuscadorDePuestos-Setup-{#Version}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\{#Ejecutable}
; Se instala en Archivos de programa para actualizar la copia que ya existe.
PrivilegesRequired=admin

[Languages]
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"

[Tasks]
Name: "desktopicon"; Description: "Crear un acceso directo en el escritorio"; GroupDescription: "Accesos directos:"; Flags: unchecked

[Files]
Source: "dist\{#Ejecutable}"; DestDir: "{app}"; Flags: ignoreversion
Source: "THIRD_PARTY_NOTICES.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "EULA.txt"; DestDir: "{app}"; Flags: ignoreversion

[InstallDelete]
; Limpia los archivos de la instalacion vieja basada en codigo fuente
; (solo el programa; los datos viven en %APPDATA% y no se tocan).
Type: filesandordirs; Name: "{app}\buscador"
Type: filesandordirs; Name: "{app}\tests"
Type: filesandordirs; Name: "{app}\docs"
Type: filesandordirs; Name: "{app}\empaquetado"
Type: filesandordirs; Name: "{app}\__pycache__"
Type: files; Name: "{app}\*.py"
Type: files; Name: "{app}\*.cmd"
Type: files; Name: "{app}\*.md"
Type: files; Name: "{app}\*.json"
Type: files; Name: "{app}\*.spec"
Type: files; Name: "{app}\*.toml"
Type: files; Name: "{app}\*.sh"

[Icons]
Name: "{group}\{#Nombre}"; Filename: "{app}\{#Ejecutable}"
Name: "{autodesktop}\{#Nombre}"; Filename: "{app}\{#Ejecutable}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#Ejecutable}"; Description: "Abrir {#Nombre}"; Flags: nowait postinstall skipifsilent

; Importante: no se agrega [UninstallDelete] para la carpeta de datos del
; usuario (%APPDATA%\BuscadorDePuestos). Desinstalar no borra sus ofertas.
