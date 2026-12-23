#ifndef AppVersion
  #error AppVersion must be supplied by build-installer.ps1
#endif
#ifndef AppSource
  #error AppSource must be supplied by build-installer.ps1
#endif

[Setup]
AppId={{FC090EE0-FE43-4A66-AB49-994F1D03BD0D}
AppName=Badminton Clip Cutter
AppVersion={#AppVersion}
DefaultDirName={localappdata}\Programs\Badminton Clip Cutter
DefaultGroupName=Badminton Clip Cutter
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=BadmintonClipCutter-Setup-{#AppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
LicenseFile=..\LICENSE

[Files]
Source: "{#AppSource}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\CHANGELOG.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\THIRD_PARTY_NOTICES.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\Badminton Clip Cutter"; Filename: "{app}\BadmintonClipCutter.exe"
Name: "{autodesktop}\Badminton Clip Cutter"; Filename: "{app}\BadmintonClipCutter.exe"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[Run]
Filename: "{app}\BadmintonClipCutter.exe"; Description: "Launch Badminton Clip Cutter"; Flags: nowait postinstall skipifsilent
