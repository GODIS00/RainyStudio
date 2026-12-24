; Made by packaging/release.py, which passes AppVersion, Numbers and Build.
; Installs for the current user only, so Windows does not ask for administrator rights.
#define Name "Rainy Studio"
#define Id "{6E0B7C52-3D0A-4C1E-9B1F-5A75D2C8E3F4}"
#define Own "RainyStudio"
#define Exe "RainyStudio.exe"

[Setup]
AppId={{#Id}
AppName={#Name}
AppVersion={#AppVersion}
AppPublisher=GODIS00
VersionInfoVersion={#Numbers}
DefaultDirName={autopf}\{#Name}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
AppMutex={#Own}
CloseApplications=no
ShowLanguageDialog=auto
WizardStyle=modern dynamic
SetupIconFile=..\ui\logo.ico
UninstallDisplayIcon={app}\{#Exe}
Compression=lzma2/max
SolidCompression=yes
OutputDir=..\dist
OutputBaseFilename={#Build}-setup

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "ru"; MessagesFile: "compiler:Languages\Russian.isl"
Name: "pl"; MessagesFile: "compiler:Languages\Polish.isl"
Name: "de"; MessagesFile: "compiler:Languages\German.isl"
Name: "fr"; MessagesFile: "compiler:Languages\French.isl"
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"
Name: "fi"; MessagesFile: "compiler:Languages\Finnish.isl"
Name: "it"; MessagesFile: "compiler:Languages\Italian.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"; Check: IsPythonInstall
Type: files; Name: "{app}\THIRD-PARTY.md"; Check: IsPythonInstall

[Files]
Source: "..\dist\RainyStudio.exe"; DestDir: "{app}"; DestName: "{#Exe}"; Flags: ignoreversion
Source: "..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "THIRD-PARTY.txt"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#Name}"; Filename: "{app}\{#Exe}"
Name: "{autodesktop}\{#Name}"; Filename: "{app}\{#Exe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#Exe}"; Description: "{cm:LaunchProgram,{#Name}}"; Flags: nowait postinstall skipifsilent

[Code]
const
  RunKey = 'Software\Microsoft\Windows\CurrentVersion\Run';

function IsPythonInstall: Boolean;
begin
  Result := FileExists(ExpandConstant('{app}\RainyStudio.exe')) and
    FileExists(ExpandConstant('{app}\unins000.exe')) and
    FileExists(ExpandConstant('{app}\_internal\python314.dll'));
end;

{ The program itself switches its start with Windows on. Only an entry of this copy goes. }
procedure CurUninstallStepChanged(Step: TUninstallStep);
var
  Command: String;
begin
  if (Step = usUninstall) and RegQueryStringValue(HKCU, RunKey, '{#Own}', Command) then
    if Pos(Lowercase(ExpandConstant('{app}\')), Lowercase(Command)) > 0 then
      RegDeleteValue(HKCU, RunKey, '{#Own}');
end;
