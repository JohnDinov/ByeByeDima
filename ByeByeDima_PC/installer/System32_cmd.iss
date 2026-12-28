; Inno Setup script for ByeByeDima PC (System32_cmd)
; Build: ISCC.exe /DAppVersion=1.0.0 System32_cmd.iss

#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif
#ifndef SourceDir
  #define SourceDir "..\build_out\dist"
#endif
#define AppExe "System32_cmd.exe"
#define ProductName "ByeByeDima"

[Setup]
AppId={{8E2C7B54-3D0B-4D6A-9A5E-5B8D1D2F6C11}
AppName={#ProductName} PC (System32_cmd)
AppVersion={#AppVersion}
AppVerName={#ProductName} PC {#AppVersion}
AppPublisher=ByeByeDima
VersionInfoVersion={#AppVersion}
VersionInfoDescription=ByeByeDima PC installer (System32_cmd background service)
DefaultDirName={localappdata}\Programs\System32_cmd
DefaultGroupName=System32_cmd
DisableProgramGroupPage=yes
DisableStartupPrompt=yes
DisableWelcomePage=yes
PrivilegesRequired=lowest
OutputBaseFilename=ByeByeDima_PC_Setup_{#AppVersion}
SetupIconFile=..\assets\icon.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#ProductName} PC (System32_cmd)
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
Name: "autostart"; Description: "Запускать System32_cmd вместе с Windows (рекомендуется)"; GroupDescription: "Автозапуск:"; Flags: checkedonce

[Files]
Source: "{#SourceDir}\System32_cmd.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#SourceDir}\System32_cmd_updater.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#SourceDir}\System32_cmd_lock.exe"; DestDir: "{app}"; Flags: ignoreversion

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "System32_cmd"; ValueData: """{app}\System32_cmd.exe"" --autostart"; Tasks: autostart; Flags: uninsdeletevalue

[Run]
Filename: "{app}\{#AppExe}"; Parameters: "--autostart"; Description: "Запустить {#ProductName} PC в фоне"; Flags: nowait postinstall runhidden

[UninstallRun]
Filename: "{app}\{#AppExe}"; Parameters: "--uninstall"; Flags: runhidden waituntilterminated; RunOnceId: "StopSystem32CmdBeforeUninstall"

[UninstallDelete]
Type: filesandordirs; Name: "{localappdata}\System32_cmd"

[Code]
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ResultCode: Integer;
begin
  // Stop a running background instance safely (releases all frozen apps) before replacing files.
  Exec(ExpandConstant('{app}\System32_cmd.exe'), '--stop', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Result := '';
end;
