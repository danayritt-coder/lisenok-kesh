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
"%LISENOK_PYTHON%" -u -m app.miniapp_hosting
if errorlevel 1 (
  echo Подготовка остановлена. Файлы в VK не отправлялись.
  pause
  exit /b 1
)
if /I "%~1"=="--prepare-only" exit /b 0
where npm.cmd >nul 2>nul
if errorlevel 1 (
  echo Для загрузки в VK установите Node.js LTS с npm и снова откройте этот файл.
  pause
  exit /b 1
)
cd /d ".miniapp-vk" || goto failed
call npm.cmd install --ignore-scripts --no-audit --no-fund --cache .npm-cache
if errorlevel 1 goto failed
echo Если VK запросит вход, откройте ссылку oauth.vk.ru и подтвердите доступ в браузере.
echo В VK отправляется только сканер. Бот остаётся на ноутбуке.
if /I "%~1"=="--production" (
  node deploy.cjs --production
) else (
  node deploy.cjs
)
if errorlevel 1 goto failed
echo Проверьте подтверждение загрузки и адреса от VK выше.
pause
exit /b 0
:failed
echo Загрузка прервана. Подтверждения публикации от VK нет.
pause
exit /b 1
