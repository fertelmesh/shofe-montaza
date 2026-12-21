@echo off
if not exist "%~dp0install.ps1" goto zip
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1"
set KOD=%ERRORLEVEL%
pause
exit /b %KOD%

:zip
echo.
echo INSTALIRAJ.bat je pokrenut iz ZIP-a koji jos nije raspakiran.
echo Desni klik na ZIP, "Izdvoji sve" (Extract All), pa dvoklik na INSTALIRAJ.bat u raspakiranoj mapi.
echo.
pause
exit /b 2
