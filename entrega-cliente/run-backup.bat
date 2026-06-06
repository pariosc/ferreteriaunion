@echo off
setlocal
set "WSL_DISTRO=Ubuntu"
set "WSL_USER=saavedra"
set "POS_DIR=/opt/saavedra-pos"
set "LOGFILE=%~dp0backup-log.txt"

echo ============================================== > "%LOGFILE%"
echo Saavedra POS - Backup manual >> "%LOGFILE%"
echo Fecha: %date% %time% >> "%LOGFILE%"
echo ============================================== >> "%LOGFILE%"

echo Ejecutando backup...
wsl -d %WSL_DISTRO% -u %WSL_USER% -- bash -lc "cd %POS_DIR% && bash %POS_DIR%/backup.sh" >> "%LOGFILE%" 2>&1

if %ERRORLEVEL% NEQ 0 (
  echo.
  echo ERROR: el backup fallo.
  echo Revisa el archivo: %LOGFILE%
  echo.
  type "%LOGFILE%"
  pause
  exit /b %ERRORLEVEL%
)

echo.
echo Backup completado correctamente.
echo Log guardado en: %LOGFILE%
echo.
type "%LOGFILE%"
pause
exit /b 0
