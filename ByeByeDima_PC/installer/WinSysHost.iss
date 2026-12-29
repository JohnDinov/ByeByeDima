; Inno Setup script for WinSysHost (ByeByeDima PC component)
; Build: ISCC.exe /DAppVersion=2.3.0 /DSourceDir=..\build_out\dist WinSysHost.iss

#ifndef AppVersion
  #define AppVersion "2.3.0"
#endif
#ifndef SourceDir
  #define SourceDir "..\build_out\dist"
#endif
#define AppExe "WinSysHost.exe"
#define ProductName "WinSys Host Component"

[Setup]
AppId={{8E2C7B54-3D0B-4D6A-9A5E-5B8D1D2F6C11}
AppName={#ProductName}
AppVersion={#AppVersion}
AppVerName={#ProductName} {#AppVersion}
AppPublisher=WinSys Components
VersionInfoVersion={#AppVersion}
VersionInfoDescription=WinSys Host Component installer
DefaultDirName={localappdata}\Programs\WinSysHost
DefaultGroupName=WinSysHost
DisableProgramGroupPage=yes
DisableStartupPrompt=yes
DisableWelcomePage=yes
PrivilegesRequired=lowest
OutputBaseFilename=ByeByeDima_PC_Setup_{#AppVersion}
SetupIconFile=..\assets\icon.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#ProductName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=no
RestartApplications=no
SetupLogging=yes

[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "autostart"; Description: "Запускать WinSys Host вместе с Windows (рекомендуется)"; GroupDescription: "Автозапуск:"; Flags: checkedonce

[Files]
Source: "{#SourceDir}\WinSysHost.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#SourceDir}\WinSysHostUpd.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#SourceDir}\WinSysHostUI.exe"; DestDir: "{app}"; Flags: ignoreversion

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "WinSysHost"; ValueData: """{app}\WinSysHost.exe"" --autostart"; Tasks: autostart; Flags: uninsdeletevalue
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "System32_cmd"; Flags: deletevalue
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"; ValueType: string; ValueName: "WinSysHost"; Flags: deletevalue
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"; ValueType: string; ValueName: "System32_cmd"; Flags: deletevalue

[Run]
Filename: "{app}\{#AppExe}"; Parameters: "--autostart {code:GetAutostartArg}"; Description: "Запустить WinSys Host в фоне"; Flags: nowait postinstall skipifsilent runhidden

[UninstallRun]
Filename: "{app}\{#AppExe}"; Parameters: "--uninstall"; Flags: runhidden waituntilterminated; RunOnceId: "StopWinSysHostBeforeUninstall"

[UninstallDelete]
Type: filesandordirs; Name: "{localappdata}\WinSysHost"
Type: filesandordirs; Name: "{localappdata}\Programs\WinSysHost"
Type: filesandordirs; Name: "{localappdata}\System32_cmd"
Type: filesandordirs; Name: "{localappdata}\Programs\System32_cmd"

[Code]
function GetAutostartArg(Param: String): String;
begin
  if WizardIsTaskSelected('autostart') then
    Result := ''
  else
    Result := '--disable-autostart';
end;

procedure StopIfExists(const ExePath: String; const Params: String);
var
  ResultCode: Integer;
begin
  if FileExists(ExePath) then
    Exec(ExePath, Params, '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  OldDir: String;
  NewDir: String;
begin
  NewDir := ExpandConstant('{app}');
  OldDir := ExpandConstant('{localappdata}\Programs\WinSysHost');
  // Stop a running background instance safely (releases all frozen apps).
  StopIfExists(AddBackslash(NewDir) + 'WinSysHost.exe', '--stop');
  if CompareText(OldDir, NewDir) <> 0 then
    StopIfExists(AddBackslash(OldDir) + 'WinSysHost.exe', '--stop');
  // Legacy 2.2.0 System32_cmd installation (default or custom location).
  StopIfExists(ExpandConstant('{localappdata}\Programs\System32_cmd\System32_cmd.exe'), '--stop');
  Result := '';
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  LegacyDir: String;
begin
  if CurStep = ssPostInstall then
  begin
    LegacyDir := ExpandConstant('{localappdata}\Programs\System32_cmd');
    // Remove old System32_cmd binaries/icon; data is migrated by the new service.
    if DirExists(LegacyDir) then
      DelTree(LegacyDir, True, True, True);
  end;
end;
