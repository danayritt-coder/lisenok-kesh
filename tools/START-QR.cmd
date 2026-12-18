@echo off
setlocal
chcp 65001 >nul
set "PYTHONUTF8=1"
cd /d "%~dp0.." || exit /b 1
set "LISENOK_PYTHON=.venv\Scripts\python.exe"
if not exist "%LISENOK_PYTHON%" (
  echo Для подготовки проекта один раз откройте START-VK.cmd в основной папке.
  pause
  exit /b 1
)
echo Starting read-only QR navigation on your local network.
echo Keep this window open. Ctrl+C stops the QR server.
"%LISENOK_PYTHON%" -m app.navigation_server
pause
