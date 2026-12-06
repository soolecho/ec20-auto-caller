@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo ============================================
echo  Nuitka 打包 EC20 自动拨号工具
echo ============================================

set PYEXE=C:\Program Files\Python312\python.exe

"%PYEXE%" -m nuitka ^
  --standalone ^
  --enable-plugin=pyqt6 ^
  --lto=no ^
  --disable-cache=ccache ^
  --windows-console-mode=disable ^
  --windows-icon-from-ico=app.ico ^
  --company-name="ChunfengYuLu" ^
  --product-name="EC20 Auto Caller ByChunfengYuLu" ^
  --file-version=1.0.0.0 ^
  --product-version=1.0.0.0 ^
  --file-description="EC20 自动拨号语音播报工具 By春风予Lu" ^
  --include-data-files=app.ico=app.ico ^
  --output-dir=build2 ^
  --remove-output ^
  main.py

if errorlevel 1 (
    echo.
    echo [错误] Nuitka 打包失败！
    pause
    exit /b 1
)

echo.
echo ============================================
echo  打包完成: build2\main.dist\main.exe
echo ============================================
pause
