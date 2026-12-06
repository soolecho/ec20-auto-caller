# EC20 自动拨号语音播报工具 By春风予Lu

基于移远 EC20 4G 模块的 Windows 桌面工具：批量拨号、接通后自动播放指定语音、对方挂断自动进入下一个。PyQt6 界面，右下角托盘常驻。

> 作者：春风予Lu

## 功能

- 导入电话号码（txt / csv / 直接粘贴）
- 设置通话时长、拨号间隔、接通超时
- 播放指定语音文件（wav/mp3/flac/ogg，自动转成 EC20 UAC 要求的 8kHz 单声道）
- 对方中途挂断自动检测并进入下一个号码
- 循环播放语音直到挂断
- 设置自动保存到配置文件，下次打开直接载入
- 系统托盘：单击/双击切换窗口，右键菜单操作，任务完成气泡通知

## 硬件

- 移远 EC20 语音版模组（推荐 `EC20CEFAGR08A03M4G`，含 UAC/PCM/VoLTE）
- MiniPCIe 转 USB 板或 USB 一体板 + 天线
- 开通语音功能的 SIM 卡（物联卡/流量卡通常不行）

## 快速开始

1. 装驱动：运行 `drivers/` 里的官方驱动 `setup.exe`（或从移远官网下载）
2. 插上模块，设备管理器出现 `Quectel USB AT Port`，记下 COM 号
3. 开启 UAC 声卡（放音的关键）：
   - 用串口工具或本程序「检测模组」发 `AT+QCFG="USBCFG"`，确认返回 10 个参数
   - 点「检测模组 / 开启 UAC」，程序会自动写入配置并重启模块
   - 等待约 10 秒，重插 USB，再点一次按钮完成第二步
   - 设备管理器出现 `AC Interface` 声卡即成功
4. 打开程序，选好串口和音频设备，导入号码、选语音文件，先用自己的号码测试

详细步骤见 `drivers/安装说明.md`。

## 从源码运行

```bash
pip install -r requirements.txt
python main.py
```

依赖：Python 3.12 + PyQt6 / pyserial / sounddevice / soundfile / numpy

## 自己打包

**本地（Nuitka）**：
```bat
build_exe.bat        :: 生成 build2\main.dist\main.exe
build_installer.bat  :: 生成中文安装包
```

**GitHub Actions**：
推送 `v*` 标签（如 `v1.0.0`）会自动用 Nuitka + Inno Setup 打包，
并把安装包和便携版发布到 Releases；也可在 Actions 页面手动触发。

## 配置文件

设置保存在 `%APPDATA%\EC20_Caller\config.json`，包含串口、音频设备、号码列表、语音文件路径和所有时间参数。

## 合规提示

请仅拨打自己的号码或已获对方同意的号码，不得用于批量骚扰或营销外呼。
