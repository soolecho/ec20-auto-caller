@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo ============================================
echo  Inno Setup 制作安装包
echo ============================================

if not exist "build2\main.dist\main.exe" (
    echo [错误] 未找到 build2\main.dist\main.exe
    echo 请先运行 build_exe.bat 打包 exe
    pause
    exit /b 1
)

set ISCC="C:\Users\Administrator\AppData\Local\Programs\Inno Setup 6\ISCC.exe"
if not exist %ISCC% (
    echo [错误] 未找到 Inno Setup: %ISCC%
    pause
    exit /b 1
)

%ISCC% setup.iss

if errorlevel 1 (
    echo.
    echo [错误] 安装包制作失败！
    pause
    exit /b 1
)

echo.
echo ============================================
echo  安装包已生成: installer\EC20_Caller_Setup_1.0.0.exe
echo ============================================
pause
