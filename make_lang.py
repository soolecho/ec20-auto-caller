"""基于 Inno Setup Default.isl 生成中文语言包 (覆盖常见按钮与提示)。"""
from pathlib import Path

HERE = Path(__file__).parent
# 从原始默认文件重新生成, 避免重复翻译
default = Path(r"C:\Users\Administrator\AppData\Local\Programs\Inno Setup 6\Default.isl")
src = default.read_text(encoding="utf-8")

src = src.replace("LanguageName=English", "LanguageName=Chinese (Simplified)")
src = src.replace("LanguageID=$0409", "LanguageID=$0804")
src = src.replace("LanguageCodePage=0", "LanguageCodePage=936")

T = {
    # 按钮
    "ButtonBack": "< 上一步(&B)",
    "ButtonNext": "下一步(&N) >",
    "ButtonInstall": "安装(&I)",
    "ButtonFinish": "完成(&F)",
    "ButtonCancel": "取消(&C)",
    "ButtonBrowse": "浏览(&R)...",
    "ButtonYes": "是(&Y)",
    "ButtonNo": "否(&N)",
    "ButtonOK": "确定(&O)",
    "ButtonAbort": "中止(&A)",
    "ButtonRetry": "重试(&R)",
    "ButtonIgnore": "忽略(&I)",
    "ButtonHelp": "帮助(&H)",
    "ButtonRefresh": "刷新(&R)",
    # 向导页标题
    "WizardLicense": "许可协议",
    "WizardSelDir": "选择目标文件夹",
    "WizardSelComponents": "选择组件",
    "WizardSelectTasks": "选择附加任务",
    "WizardReady": "准备安装",
    "WizardInstalling": "正在安装",
    "WizardFinished": "安装完成",
    # 欢迎/完成页
    "WelcomeLabel1": "欢迎使用 [name] 安装向导",
    "WelcomeLabel2": "此向导将在您的计算机上安装 [name]。\n建议关闭其他所有应用程序，以允许安装程序更新相关文件。",
    "FinishedHeadingLabel": "[name] 安装完成",
    "FinishedLabelNoIcons": "安装程序已完成。\n\n单击“完成”退出安装程序。",
    "FinishedLabel": "安装程序已完成。\n\n可以通过“开始”菜单或桌面快捷方式运行该程序。\n\n单击“完成”退出安装程序。",
    "ClickFinish": "单击“完成”退出安装程序。",
    "ClickNext": "单击“下一步”继续。",
    # 选择目标文件夹页
    "SelectDirLabel3": "安装程序将把 [name] 安装到以下文件夹。\n\n单击“下一步”继续；若要安装到其他文件夹，请直接输入路径或单击“浏览”。",
    "SpaceAvailableLabel": "可用空间:",
    "SpaceRequiredLabel": "所需空间:",
    # 组件/任务页
    "SelectComponentsLabel2": "请选择要安装的组件，然后单击“下一步”。",
    "TasksLabel": "请选择要执行的附加任务:",
    # 安装过程
    "InstallingLabel": "安装程序正在将文件复制到以下文件夹，请稍候...",
    "ReadyLabel1": "安装程序已准备完毕，可以开始安装 [name]。\n\n单击“安装”继续；若要检查或更改安装设置，请单击“上一步”。",
    "ReadyLabel2a": "单击“安装”继续。若要检查或更改安装设置，请单击“上一步”。",
    # 退出/错误
    "ExitSetupTitle": "退出安装程序",
    "ExitSetupMessage": "安装尚未完成。如果现在退出，程序将不会被安装。\n\n确定要退出安装程序吗？",
    "SetupAppRunningError": "安装程序检测到 %1 当前正在运行。\n\n请先关闭该程序的所有实例，然后单击“确定”继续，或单击“取消”退出。",
    "AbortRetryIgnoreSelectAction": "选择操作",
    "RetryCancelSelectAction": "选择操作",
    "AdminPrivilegesRequired": "安装 [name] 需要管理员权限。",
    "AboutSetupTitle": "关于安装程序",
    # 卸载
    "UninstallAppTitle": "卸载",
    "UninstallAppFullTitle": "%1 卸载",
    "UninstallingLabel": "卸载程序正在从以下文件夹中删除文件，请稍候...",
    "UninstallConfirm": "确定要卸载 [name] 吗？",
    "DeleteFileFailed": "删除文件失败:",
    "FileReplaceFailed": "替换文件失败:",
}

lines = src.splitlines(keepends=True)
replaced = set()
for i, line in enumerate(lines):
    if "=" not in line:
        continue
    key, _, value = line.partition("=")
    key = key.strip()
    if key in T:
        prefix = line[:len(line) - len(value)]
        # 把翻译里的真实换行还原成 .isl 需要的字面 \n 转义序列
        text = T[key].replace("\r\n", "\\n").replace("\n", "\\n")
        lines[i] = prefix + text + "\n"
        replaced.add(key)

out = "".join(lines)
(HERE / "ChineseSimplified.isl").write_text(out, encoding="utf-8")
print(f"已翻译 {len(replaced)} / {len(T)} 项")
miss = sorted(set(T) - replaced)
if miss:
    print("未命中:", miss)
