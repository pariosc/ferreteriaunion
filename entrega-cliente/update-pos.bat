@echo off
setlocal
set "WSL_DISTRO=Ubuntu"
set "WSL_USER=saavedra"
set "POS_DIR=/opt/saavedra-pos"
wsl -d %WSL_DISTRO% -u %WSL_USER% -- bash -lc "cd %POS_DIR% && bash %POS_DIR%/update.sh"
if %ERRORLEVEL% NEQ 0 exit /b %ERRORLEVEL%
exit /b 0
