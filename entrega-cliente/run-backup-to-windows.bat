@echo off
setlocal
wsl -d Ubuntu -u saavedra -- bash -lc "cd /opt/saavedra-pos && bash /opt/saavedra-pos/backup-to-windows.sh"
if %ERRORLEVEL% NEQ 0 exit /b %ERRORLEVEL%
exit /b 0
