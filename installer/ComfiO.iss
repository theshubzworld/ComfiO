; ComfiO Studio OS — Official Windows Installer (Inno Setup 6)

#define MyAppName "ComfiO"
#define MyAppVersion "0.2.8"
#define MyAppPublisher "Shubz World"
#define MyAppURL "https://github.com/theshubzworld/ComfiO"
#define MyAppExeName "ComfiO.exe"

[Setup]
AppId={{9C4D2E81-6A3F-4B19-9E77-20261217C0F1}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} Studio OS {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
OutputDir=..\dist
OutputBaseFilename=ComfiO-Inno-Setup-{#MyAppVersion}
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
SetupIconFile=..\desktop\ui\public\icon.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional options:"

[Files]
Source: "..\dist\staging\ComfiO\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName} Studio OS"; Filename: "{app}\{#MyAppExeName}"; Comment: "ComfiO Creative Studio OS"
Name: "{group}\Uninstall {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Comment: "ComfiO Creative Studio OS"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Launch ComfiO Studio OS"; Flags: nowait postinstall skipifsilent
