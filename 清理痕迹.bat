@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo.
echo ==========================================
echo   屏幕翻译 · 清理痕迹
echo ==========================================
echo.

taskkill /f /im pythonw.exe >nul 2>&1

echo [1] 删除配置文件（含 API Key）...
if exist config.json ( del /f /q config.json & echo     已删除 config.json ) else ( echo     无 )

echo [2] 删除 Python 缓存...
if exist __pycache__ ( rmdir /s /q __pycache__ & echo     已删除 __pycache__ ) else ( echo     无 )

echo [3] 删除临时截图...
if exist _*.png ( del /f /q _*.png & echo     已删除 ) else ( echo     无 )

echo [4] 清空剪贴板...
powershell -NoProfile -Command "Set-Clipboard -Value $null" >nul 2>&1
echo     已清空

echo.
echo 说明：models\ 里的 OCR 模型（41 MB）是程序运行必需的，
echo       删除后下次启动需要重新下载，所以默认保留。
echo.
echo 完成。
pause
