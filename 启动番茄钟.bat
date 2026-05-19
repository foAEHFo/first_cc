@echo off
cd /d "%~dp0"
echo 启动番茄钟...
start pythonw pomodoro.py
echo 番茄钟已在后台运行
timeout /t 2 /nobreak >nul
