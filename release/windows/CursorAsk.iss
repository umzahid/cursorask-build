#define AppVersion "1.2.1"
#define AppName "CursorAsk"

[Setup]
AppId={{8F2C1E6A-4B7D-4C91-A3E5-6D8B2F1C9A70}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=CursorAsk
DefaultDirName={localappdata}\Programs\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\..\dist
OutputBaseFilename=CursorAsk-{#AppVersion}-windows-x64-setup
SetupIconFile=..\..\assets\cursorask.ico
UninstallDisplayIcon={app}\CursorAsk.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"
Name: "startup"; Description: "Start CursorAsk with Windows"; GroupDescription: "Startup:"; Flags: unchecked

[Files]
Source: "..\..\dist\CursorAsk\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{group}\CursorAsk"; Filename: "{app}\CursorAsk.exe"; WorkingDir: "{app}"
Name: "{group}\Uninstall CursorAsk"; Filename: "{uninstallexe}"
Name: "{autodesktop}\CursorAsk"; Filename: "{app}\CursorAsk.exe"; WorkingDir: "{app}"; Tasks: desktopicon
Name: "{userstartup}\CursorAsk"; Filename: "{app}\CursorAsk.exe"; Parameters: "--hidden --no-toast"; WorkingDir: "{app}"; Tasks: startup

[Run]
Filename: "{app}\CursorAsk.exe"; Description: "Start CursorAsk"; Flags: nowait postinstall skipifsilent

