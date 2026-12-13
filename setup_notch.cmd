@echo off
setlocal
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup_notch.ps1" %*
if errorlevel 1 (
  echo.
  echo Setup non riuscito. Leggi il messaggio sopra.
  pause
  exit /b 1
)
endlocal
