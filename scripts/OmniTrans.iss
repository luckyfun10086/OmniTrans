#ifndef Version
  #error Version is required
#endif

[Setup]
AppId={{93621BA1-7D07-47DD-A745-6EE4E6BC6586}
AppName=OmniTrans
AppMutex=Local\OmniTrans.Running.93621BA1-7D07-47DD-A745-6EE4E6BC6586
AppVersion={#Version}
AppPublisher=OmniTrans
AppPublisherURL=https://github.com/luckyfun10086/OmniTrans
AppUpdatesURL=https://github.com/luckyfun10086/OmniTrans/releases
DefaultDirName={localappdata}\Programs\OmniTrans
DefaultGroupName=OmniTrans
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
WizardStyle=modern
OutputDir={#OutDir}
OutputBaseFilename=OmniTrans-{#Version}-Windows-x64-Setup
VersionInfoVersion={#Version}.0
VersionInfoDescription=OmniTrans Setup
Compression=lzma2/fast
SolidCompression=no
UninstallDisplayIcon={app}\OmniTrans.exe
DisableWelcomePage=no
DisableDirPage=no
UsePreviousAppDir=yes
UsePreviousTasks=yes
CloseApplications=yes
RestartApplications=no
ChangesAssociations=no
ShowLanguageDialog=auto

[Languages]
Name: "zh"; MessagesFile: "compiler:Default.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"

[LangOptions]
zh.LanguageName=简体中文
zh.LanguageID=$0804
zh.DialogFontName=Microsoft YaHei UI
zh.DialogFontSize=9

[Messages]
zh.SetupAppTitle=安装
zh.SetupWindowTitle=安装 %1
zh.UninstallAppTitle=卸载
zh.SetupAppRunningError=%1 正在运行。%n%n请保存工作并退出所有 %1 窗口，然后点击“确定”继续安装，或点击“取消”退出。
zh.UninstallAppRunningError=%1 正在运行。%n%n请保存工作并退出所有 %1 窗口，然后点击“确定”继续卸载，或点击“取消”退出。
zh.UninstallAppFullTitle=卸载 %1
zh.ExitSetupTitle=退出安装
zh.ExitSetupMessage=安装尚未完成。确定要退出吗？
zh.ButtonBack=< 上一步(&B)
zh.ButtonNext=下一步(&N) >
zh.ButtonInstall=安装(&I)
zh.ButtonFinish=完成(&F)
zh.ButtonCancel=取消
zh.ButtonYes=是(&Y)
zh.ButtonNo=否(&N)
zh.ButtonOK=确定
zh.ButtonWizardBrowse=浏览(&R)…
zh.ButtonBrowse=浏览…
zh.ClickNext=点击“下一步”继续安装。
zh.WelcomeLabel1=欢迎使用 [name] 安装向导
zh.WelcomeLabel2=即将为当前用户安装 [name/ver]。%n%n升级前请保存工作并退出旧版本。个人配置与翻译记录会保留在原目录。
zh.WizardSelectDir=选择安装位置
zh.SelectDirDesc=将 [name] 安装到哪个文件夹？
zh.SelectDirLabel3=程序和个人工作文件会保存在以下目录。
zh.SelectDirBrowseLabel=请选择当前用户可写入的文件夹。升级时请沿用原安装位置。
zh.DiskSpaceMBLabel=至少需要 [mb] MB 的可用磁盘空间。
zh.WizardSelectTasks=选择快捷方式
zh.SelectTasksDesc=选择需要创建的快捷方式。
zh.SelectTasksLabel2=选择希望安装程序执行的附加任务，然后点击“下一步”。
zh.WizardReady=准备安装
zh.ReadyLabel1=已准备好安装 [name]。
zh.ReadyLabel2a=点击“安装”继续，或点击“上一步”检查设置。
zh.ReadyMemoDir=安装位置
zh.ReadyMemoTasks=附加任务
zh.WizardInstalling=正在安装
zh.InstallingLabel=正在安装 [name]，请稍候。
zh.StatusCreateDirs=正在创建目录…
zh.StatusExtractFiles=正在解压文件…
zh.StatusCreateIcons=正在创建快捷方式…
zh.StatusSavingUninstall=正在保存卸载信息…
zh.FinishedHeadingLabel=[name] 安装完成
zh.FinishedLabelNoIcons=[name] 已安装到你的电脑。
zh.FinishedLabel=[name] 已安装完成，可从快捷方式启动。
zh.ClickFinish=点击“完成”退出安装向导。
zh.ConfirmUninstall=确定卸载 %1 吗？你的个人配置与工作文件将保留。
zh.UninstalledAll=%1 已卸载。
zh.WizardUninstalling=正在卸载

[CustomMessages]
zh.Desktop=创建桌面快捷方式
en.Desktop=Create a desktop shortcut
zh.OpenApp=启动 OmniTrans
en.OpenApp=Launch OmniTrans

[Tasks]
Name: "desktopicon"; Description: "{cm:Desktop}"

[Files]
Source: "{#Payload}\OmniTrans.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Payload}\LICENSE.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Payload}\使用说明.txt"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\OmniTrans"; Filename: "{app}\OmniTrans.exe"; WorkingDir: "{app}"
Name: "{userdesktop}\OmniTrans"; Filename: "{app}\OmniTrans.exe"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\OmniTrans.exe"; Description: "{cm:OpenApp}"; Flags: postinstall nowait skipifsilent
