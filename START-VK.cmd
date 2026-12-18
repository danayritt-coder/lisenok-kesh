@echo off
setlocal
chcp 65001 >nul
set "PYTHONUTF8=1"
cd /d "%~dp0" || exit /b 1
set "LISENOK_PYTHON=.venv\Scripts\python.exe"
if not exist ".env" (
  echo Не найден .env рядом с START-VK.cmd.
  echo Верните файл настроек. При первой установке скопируйте .env.example в .env и заполните VK_TOKEN.
  pause
  exit /b 1
)
if not exist "%LISENOK_PYTHON%" (
  echo Создаю окружение КЭШ в папке проекта…
  python -m venv .venv
  if errorlevel 1 goto setup_failed
)
"%LISENOK_PYTHON%" -c "import fastapi, httpx, openpyxl, uvicorn, python_multipart, qrcode, PIL, tzdata" >nul 2>nul
if errorlevel 1 (
  echo Устанавливаю библиотеки КЭШ. Для первой установки нужен интернет.
  "%LISENOK_PYTHON%" -m pip --disable-pip-version-check install -r requirements.txt
  if errorlevel 1 goto setup_failed
)
"%LISENOK_PYTHON%" -u -m app.local %*
if errorlevel 1 (
  pause
  exit /b 1
)
exit /b 0

:setup_failed
echo Не удалось подготовить КЭШ. Проверьте установку Python 3.13 и подключение к интернету.
pause
exit /b 1
