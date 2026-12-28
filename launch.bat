@echo off
rem Opens the Equity Advisor in your browser. Run by the desktop icon, with no window.
cd /d "%~dp0"

rem 0. Get the latest app code from GitHub (a few seconds; skipped quietly when offline).
if exist "launch.bat.new" (move /y "launch.bat.new" "launch.bat" >nul & start "" wscript.exe "%~dp0Equity Advisor.vbs" & exit /b 0)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\update.ps1" -Folder "%~dp0."
if exist "launch.bat.new" (move /y "launch.bat.new" "launch.bat" >nul & start "" wscript.exe "%~dp0Equity Advisor.vbs" & exit /b 0)
set /p APPVER=<"%~dp0VERSION"

rem 1. Is this copy already running? Then just open it. An older copy (for example from an earlier
rem    unzip) is stopped first, so you always see this version. Another program on port 8000 is left alone.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\app-status.ps1" -Folder "%~dp0." -Version "%APPVER%"
set STATUS=%errorlevel%
if %STATUS%==0 goto openit
if %STATUS%==3 (
  powershell -NoProfile -Command "Add-Type -AssemblyName PresentationFramework; [System.Windows.MessageBox]::Show('Another program is using port 8000, so Equity Advisor cannot start. Close that program and try again.','Equity Advisor') | Out-Null"
  exit /b 1
)

rem 2. Python must be installed.
where py >nul 2>nul
if errorlevel 1 (
  powershell -NoProfile -Command "Add-Type -AssemblyName PresentationFramework; [System.Windows.MessageBox]::Show('Python was not found. Install Python 3.11 or newer from python.org and tick Add Python to PATH, then open Equity Advisor again.','Equity Advisor') | Out-Null"
  exit /b 1
)

rem 3. First run, or requirements changed: install libraries in a visible window (once).
set NEEDDEPS=0
if not exist ".deps-ok" set NEEDDEPS=1
if exist ".deps-ok" fc /b requirements.txt .deps-ok >nul 2>nul || set NEEDDEPS=1
if %NEEDDEPS%==1 (
  start "Equity Advisor - first-time setup" /wait cmd /c "echo Installing libraries for Equity Advisor (one time, about a minute)... & py -m pip install --disable-pip-version-check -q -r requirements.txt && copy /y requirements.txt .deps-ok >nul || (echo. & echo Setup failed. Check your internet connection and try again. & pause)"
  if not exist ".deps-ok" exit /b 1
)

rem 4. Start the app server in the background and wait for it (up to 60 seconds).
start "" /b py app\server.py >> launch-log.txt 2>&1
powershell -NoProfile -Command "for($i=0;$i -lt 60;$i++){try{(Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8000/api/snapshot -TimeoutSec 2)|Out-Null; exit 0}catch{Start-Sleep 1}}; exit 1"
if errorlevel 1 (
  powershell -NoProfile -Command "Add-Type -AssemblyName PresentationFramework; [System.Windows.MessageBox]::Show('The app did not start. Details are in launch-log.txt in the app folder.','Equity Advisor') | Out-Null"
  exit /b 1
)

:openit
start "" http://127.0.0.1:8000

rem 5. Once a day, refresh every stock in the background. The app shows progress and adds stocks as they finish.
powershell -NoProfile -Command "if((Test-Path output\snapshot.json) -and ((Get-Item output\snapshot.json).LastWriteTime.Date -eq (Get-Date).Date) -and ((Get-Content output\snapshot.json -TotalCount 12 | Out-String) -notmatch 'screener-capture') -and ((Get-Content output\snapshot.json -TotalCount 12 | Out-String) -match 'complete.: true') -and ((Get-Content output\snapshot.json -TotalCount 12 | Out-String) -match '%APPVER%')){exit 0}else{exit 1}"
if errorlevel 1 py cli.py build >> launch-log.txt 2>&1
exit /b 0
