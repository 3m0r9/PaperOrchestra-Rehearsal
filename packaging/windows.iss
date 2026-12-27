; Inno Setup script. Installs for the current user, so no administrator is needed.
#define Name "PaperOrchestra Rehearsal"
#ifndef Version
  #define Version "0.0.0"
#endif

[Setup]
AppId={{6E0B8E0B-5D0F-4C60-9A3C-7E1B6B6D2F41}
AppName={#Name}
AppVersion={#Version}
AppPublisher=PaperOrchestra Rehearsal contributors (unofficial)
DefaultDirName={autopf}\{#Name}
DefaultGroupName={#Name}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\release
OutputBaseFilename=PaperOrchestra-Rehearsal-Setup
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\{#Name}.exe
LicenseFile=..\LICENSE
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes

[Tasks]
Name: "desktopicon"; Description: "Put an icon on the desktop"

[Files]
Source: "..\dist\{#Name}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#Name}"; Filename: "{app}\{#Name}.exe"
Name: "{autodesktop}\{#Name}"; Filename: "{app}\{#Name}.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\{#Name}.exe"; Description: "Open {#Name}"; Flags: nowait postinstall skipifsilent
