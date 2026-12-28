@echo off
rem Stops the Equity Advisor app (only a Python process serving it on port 8000).
powershell -NoProfile -Command "$c=Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1; if($c){$p=Get-Process -Id $c.OwningProcess -ErrorAction SilentlyContinue; if($p -and $p.ProcessName -match '^(py|pyw|python|pythonw)'){Stop-Process -Id $p.Id -Force; 'Equity Advisor stopped.'} else {'Port 8000 is used by another program; nothing was stopped.'}} else {'Equity Advisor was not running.'}"
timeout /t 3 >nul
