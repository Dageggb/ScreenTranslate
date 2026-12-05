@echo off
cd /d "%~dp0"
start "" "D:\Python312\pythonw.exe" -B "%~dp0main.py" --ephemeral
