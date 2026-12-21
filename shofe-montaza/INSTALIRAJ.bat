@echo off
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1"
set KOD=%ERRORLEVEL%
pause
exit /b %KOD%
