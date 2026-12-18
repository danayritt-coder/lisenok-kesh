@echo off
setlocal
chcp 65001 >nul
set "PYTHONUTF8=1"
cd /d "%~dp0.." || exit /b 1
set "LISENOK_TUNNEL=tools\cloudflared.exe"
if exist "%LISENOK_TUNNEL%" goto run
where cloudflared >nul 2>nul
if errorlevel 1 (
  echo Для временной HTTPS-ссылки требуется cloudflared.
  echo Инструкция: docs\MINIAPP.md
  echo Установите cloudflared или положите официальный cloudflared.exe в папку tools этого проекта.
  pause
  exit /b 1
)
set "LISENOK_TUNNEL=cloudflared"
:run
set "LISENOK_PYTHON=.venv\Scripts\python.exe"
if not exist "%LISENOK_PYTHON%" (
  echo Для подготовки проекта один раз откройте START-VK.cmd в основной папке.
  pause
  exit /b 1
)
"%LISENOK_PYTHON%" -m app.miniapp_local --check
if errorlevel 1 (
  pause
  exit /b 1
)
echo Сначала запустите tools\START-MINIAPP-LOCAL.cmd и оставьте его открытым.
echo Ниже появится временная ссылка https://...trycloudflare.com.
echo Укажите её в VK как тестовый URL мини-приложения.
echo Туннель направлен только на страницу сканера, порт 8766.
"%LISENOK_TUNNEL%" tunnel --url http://127.0.0.1:8766
pause
