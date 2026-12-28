@echo off
title Personal Equity Advisor
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (
  echo Python was not found. Install Python 3.11 or newer from python.org and tick "Add Python to PATH", then double-click start.bat again.
  pause
  exit /b 1
)
echo Installing libraries (first time only, takes a minute)...
py -m pip install --disable-pip-version-check -q -r requirements.txt
if errorlevel 1 (
  echo.
  echo Could not install the libraries. Check your internet connection, then double-click start.bat again.
  pause
  exit /b 1
)
echo.
rem Get the latest app code from GitHub, then stop an older copy if one is still running.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\update.ps1" -Folder "%~dp0."
if exist "launch.bat.new" move /y "launch.bat.new" "launch.bat" >nul
set /p APPVER=<"%~dp0VERSION"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\app-status.ps1" -Folder "%~dp0." -Version "%APPVER%"
if %errorlevel%==0 (
  echo This version is already running. Opening it.
  start "" http://127.0.0.1:8000
  exit /b 0
)
if %errorlevel%==3 (
  echo Another program is using port 8000. Close it and try again.
  pause
  exit /b 1
)
py cli.py run
pause
