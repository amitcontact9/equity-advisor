@echo off
cd /d "%~dp0"
powershell -NoProfile -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop')+'\Equity Advisor.lnk'); $s.TargetPath='wscript.exe'; $s.Arguments='\"'+(Join-Path (Get-Location) 'Equity Advisor.vbs')+'\"'; $s.WorkingDirectory=(Get-Location).Path; $s.IconLocation='imageres.dll,152'; $s.Save()"
echo.
echo Done. You now have an "Equity Advisor" icon on your desktop.
pause
