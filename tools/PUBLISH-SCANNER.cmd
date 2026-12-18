@echo off
if /I "%~1"=="--prepare-only" (
  call "%~dp0DEPLOY-MINIAPP-VK.cmd" --prepare-only
) else (
  call "%~dp0DEPLOY-MINIAPP-VK.cmd" --production
)
exit /b %errorlevel%
