; WordPress Agent — Windows 1-Click Installer (Inno Setup 6)
; Bundles standalone Python 3.12 + Tkinter + all libraries + Real-ESRGAN ONNX model.
; Installs per-user into %LOCALAPPDATA%\WordPress Agent (no UAC Admin required, 100% writable).
; Upgrades preserve user .env, data\wordpress_agent.db, post_images, studio, and backups.

#ifndef AppVersion
  #define AppVersion "1.7.0"
#endif

#ifndef StagingDir
  #define StagingDir "staging"
#endif

#ifndef OutputDir
  #define OutputDir "output"
#endif

#define AppName "WordPress Agent"
#define AppPublisher "WordPress Agent"
#define AppURL "https://github.com/iamqazolp/wordpressagent"
#define AppExeRel "runtime\pythonw.exe"
#define AppLauncherRel "WordPressAgent.pyw"

[Setup]
AppId={{8F64C2E9-4B27-4E91-A156-2D7C09E8C4A1}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppPublisher}
AppPublisherURL={#AppURL}
AppSupportURL={#AppURL}/issues
AppUpdatesURL={#AppURL}/releases
; Install per-user so .env, data/, logs/, backups/ are always writable without Admin UAC
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
DefaultDirName={localappdata}\WordPress Agent
DefaultGroupName={#AppName}
AllowNoIcons=yes
DisableProgramGroupPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir={#OutputDir}
OutputBaseFilename=WordPressAgent-Setup-{#AppVersion}
SetupIconFile=app.ico
WizardStyle=modern
WizardImageFile=wizard_sidebar.bmp
WizardSmallImageFile=wizard_small.bmp
UninstallDisplayIcon={app}\app.ico
UninstallDisplayName={#AppName} {#AppVersion}
; 32-bit ISCC.exe stays well below 2 GB RAM with 16 MB dictionary + normal LZMA2
Compression=lzma2/normal
SolidCompression=yes
LZMADictionarySize=16384
LZMANumBlockThreads=2
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
english.LaunchApp=Open WordPress Agent now (Mo WordPress Agent ngay)
english.DesktopShortcut=Create a Desktop shortcut (Tao bieu tuong ngoai Desktop)
english.BackupShortcut=Backup Data (Sao luu du lieu)
english.OpenFolderShortcut=Open App Folder (Mo thu muc ung dung)

[Tasks]
Name: "desktopicon"; Description: "{cm:DesktopShortcut}"; GroupDescription: "{cm:AdditionalIcons}"

[InstallDelete]
; Clean previous bundled runtime on upgrade so no stale wheels remain (NEVER touches .env, data/, backups/)
Type: filesandordirs; Name: "{app}\runtime"

[Files]
; Application source, assets, scripts, and bundled Python runtime (excluding data\models handled below)
Source: "{#StagingDir}\*"; DestDir: "{app}"; Excludes: "data\models\*"; Flags: ignoreversion recursesubdirs createallsubdirs
; Pre-bundled Real-ESRGAN AI model (do not overwrite if user already has it)
Source: "{#StagingDir}\data\models\*"; DestDir: "{app}\data\models"; Flags: ignoreversion onlyifdoesntexist recursesubdirs createallsubdirs

[Icons]
; Desktop shortcut -> directly runs bundled pythonw.exe (zero console flash, custom indigo icon)
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExeRel}"; Parameters: """{app}\{#AppLauncherRel}"""; WorkingDir: "{app}"; IconFilename: "{app}\app.ico"; Comment: "WordPress Agent — AI Viet & Dang Bai WordPress / WooCommerce"; Tasks: desktopicon
; Start Menu shortcuts
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExeRel}"; Parameters: """{app}\{#AppLauncherRel}"""; WorkingDir: "{app}"; IconFilename: "{app}\app.ico"
Name: "{group}\{cm:BackupShortcut}"; Filename: "{app}\backup.bat"; WorkingDir: "{app}"; IconFilename: "{app}\app.ico"
Name: "{group}\{cm:OpenFolderShortcut}"; Filename: "{app}"
Name: "{group}\{cm:UninstallProgram,{#AppName}}"; Filename: "{uninstallexe}"

[Run]
Filename: "{app}\{#AppExeRel}"; Parameters: """{app}\{#AppLauncherRel}"""; WorkingDir: "{app}"; Description: "{cm:LaunchApp}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; Clean bytecode caches only; keep user's .env, data\wordpress_agent.db, and backups\ safe!
Type: filesandordirs; Name: "{app}\__pycache__"
Type: filesandordirs; Name: "{app}\logs"
