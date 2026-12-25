; Separate install identity keeps the user's existing Electron installation intact.
#ifndef AppVersion
#define AppVersion "0.2.8"
#endif
[Setup]
AppId={{6DDF4E14-30A0-4EB0-A636-2B1E6692A9CB}
AppName=ComfiO Preview
AppVersion={#AppVersion}
AppPublisher=Shubz World
DefaultDirName={localappdata}\Programs\ComfiO Preview
DisableProgramGroupPage=yes
OutputDir=..\release\Windows
OutputBaseFilename=ComfiO-Setup-{#AppVersion}
Compression=lzma2/normal
SolidCompression=yes
WizardStyle=modern
SetupIconFile=..\desktop\ui\public\icon.ico
UninstallDisplayIcon={app}\ComfiO.exe
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[Files]
Source: "..\release\Windows\ComfiO-{#AppVersion}.exe"; DestDir: "{app}"; DestName: "ComfiO.exe"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\ComfiO Preview"; Filename: "{app}\ComfiO.exe"
Name: "{autodesktop}\ComfiO Preview"; Filename: "{app}\ComfiO.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\ComfiO.exe"; Description: "Open ComfiO Preview"; Flags: nowait postinstall skipifsilent
