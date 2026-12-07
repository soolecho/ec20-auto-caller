; Inno Setup 安装脚本 —— EC20 自动拨号语音播报工具
; 用 Inno Setup 6 的 ISCC.exe 编译

#define AppName "EC20 自动拨号语音播报工具 By春风予Lu"
#define AppVersion "1.0.0"
#define AppPublisher "春风予Lu"
#define AppExeName "EC20_Caller.exe"
#define AppIcon "app.ico"

[Setup]
AppId={{A1B2C3D4-EC20-4G66-9A88-123456789ABC}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppPublisher}
DefaultDirName={autopf}\EC20 Auto Caller
DefaultGroupName={#AppName}
AllowNoIcons=yes
OutputDir=installer
OutputBaseFilename=EC20_Caller_Setup_{#AppVersion}_ByChunfengYuLu
SetupIconFile={#AppIcon}
UninstallDisplayIcon={app}\{#AppIcon}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
LicenseFile=

[Languages]
Name: "chinesesimplified"; MessagesFile: "ChineseSimplified.isl"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加图标:"; Flags: unchecked

[Files]
; Nuitka standalone 输出目录整体打包
Source: "build2\main.dist\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
; 图标文件 (供托盘和卸载图标使用)
Source: "{#AppIcon}"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExeName}"; IconFilename: "{app}\{#AppIcon}"
Name: "{group}\卸载"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExeName}"; IconFilename: "{app}\{#AppIcon}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExeName}"; Description: "立即运行 {#AppName}"; Flags: nowait postinstall skipifsilent
