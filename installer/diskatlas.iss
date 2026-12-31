; Inno Setup script for DiskAtlas-Setup.exe (run through installer/build_setup.py).
; Installs for the current Windows account only (no admin prompt) into %LOCALAPPDATA%\Programs\DiskAtlas, with a
; Start menu entry, an optional Desktop shortcut and an entry in Settings > Apps that uninstalls it.
; Scans and settings live in %LOCALAPPDATA%\DiskAtlas; uninstalling asks before deleting them.

#ifndef AppVersion
  #error Run this through installer/build_setup.py
#endif
; A test build has its own name and folders, so it never touches a real installation
#ifdef TestBuild
  #define AppName "DiskAtlas Test"
  #define OutName "DiskAtlas-Test-Setup"
  #define AppGuid "{{B1D0A7C4-52E3-4F0B-8C1E-6A94F2D37E58}"
#else
  #define AppName "DiskAtlas"
  #define OutName "DiskAtlas-Setup"
  #define AppGuid "{{7C95E2D8-0A4B-4D6F-9B37-E18F5A60C24D}"
#endif

[Setup]
AppId={#AppGuid}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=hypnix
AppPublisherURL=https://github.com/hypnix/DiskAtlas
LicenseFile=..\LICENSE
DefaultDirName={localappdata}\Programs\{#AppName}
DisableProgramGroupPage=yes
DisableDirPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir={#OutDir}
OutputBaseFilename={#OutName}
SetupIconFile=..\web\icon.ico
UninstallDisplayIcon={app}\DiskAtlas.exe
UninstallDisplayName={#AppName}
VersionInfoVersion={#AppVersion}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no
MinVersion=10.0

[Tasks]
Name: "desktopicon"; Description: "Put a {#AppName} shortcut on the Desktop"; GroupDescription: "Shortcuts:"

[InstallDelete]
; an update replaces the whole program, so nothing from the old version lingers
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "{#DistDir}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\DiskAtlas.exe"; Comment: "See what is using your disk space"; AppUserModelID: "hypnix.DiskAtlas"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\DiskAtlas.exe"; Comment: "See what is using your disk space"; AppUserModelID: "hypnix.DiskAtlas"; Tasks: desktopicon

[Run]
Filename: "{app}\DiskAtlas.exe"; Description: "Open {#AppName} now"; Flags: nowait postinstall skipifsilent

[Code]
const
  WebView2Id = '{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';   // Microsoft Edge WebView2 Runtime
  WebView2Download = 'https://go.microsoft.com/fwlink/p/?LinkId=2124703';   // Microsoft's own installer for it

function HasWebView2(Root: Integer; Key: String): Boolean;
var
  Version: String;
begin
  Result := RegQueryStringValue(Root, Key + WebView2Id, 'pv', Version) and (Version <> '') and (Version <> '0.0.0.0');
end;

// The window is drawn by Microsoft Edge WebView2. Windows 11 and most Windows 10 PCs have it, but not all.
function WebView2Installed(): Boolean;
begin
  Result := HasWebView2(HKLM, 'SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\') or
            HasWebView2(HKLM, 'SOFTWARE\Microsoft\EdgeUpdate\Clients\') or
            HasWebView2(HKCU, 'Software\Microsoft\EdgeUpdate\Clients\');
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  ErrorCode: Integer;
begin
  if (CurStep = ssPostInstall) and not WebView2Installed() and not WizardSilent() then
    if MsgBox('The DiskAtlas window needs Microsoft Edge WebView2, which isn''t on this PC yet.' + #13#10 + #13#10 +
              'Download it from Microsoft now? It''s free. Install it, then open DiskAtlas.',
              mbConfirmation, MB_YESNO) = IDYES then
      ShellExec('open', WebView2Download, '', '', SW_SHOWNORMAL, ewNoWait, ErrorCode);
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  DataDir: String;
begin
  if (CurUninstallStep = usPostUninstall) and not UninstallSilent() then
  begin
    DataDir := ExpandConstant('{localappdata}\{#AppName}');
    if DirExists(DataDir) then
      if MsgBox('Also delete your saved scans and settings?' + #13#10 + #13#10 + 'They are in:' + #13#10 + DataDir + #13#10 + #13#10 +
                'Keep them if you might reinstall DiskAtlas later. Your own files are not affected either way.',
                mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
        DelTree(DataDir, True, True, True);
  end;
end;
