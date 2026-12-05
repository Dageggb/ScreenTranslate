@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo.
echo ==========================================
echo   更新到 GitHub
echo ==========================================
echo.

git add -A
git -c core.quotepath=false status --short
echo.

set /p msg=请输入这次改了什么（直接回车用时间戳）:
if "%msg%"=="" set msg=更新 %date% %time%

echo %msg%> _msg.tmp
git -c i18n.commitEncoding=utf-8 commit -F _msg.tmp
del _msg.tmp
if errorlevel 1 (
  echo.
  echo 没有需要提交的改动。
  pause
  exit /b
)

echo.
echo 正在推送到 GitHub...
git push
if errorlevel 1 (
  echo.
  echo 推送失败，检查网络或密钥。
  pause
  exit /b
)

echo.
echo 完成：https://github.com/Dageggb/ScreenTranslate
pause