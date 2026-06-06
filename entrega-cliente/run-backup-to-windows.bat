@echo off
setlocal
set "WSL_DISTRO=Ubuntu"
set "WSL_USER=saavedra"
set "POS_DIR=/opt/saavedra-pos"
set "LOGFILE=%~dp0backup-to-windows-log.txt"

echo ============================================== > "%LOGFILE%"
echo Saavedra POS - Backup a Windows >> "%LOGFILE%"
echo Fecha: %date% %time% >> "%LOGFILE%"
echo ============================================== >> "%LOGFILE%"

echo Ejecutando backup con copia a Windows...
wsl -d %WSL_DISTRO% -u %WSL_USER% -- bash -lc "cd %POS_DIR% && bash %POS_DIR%/backup-to-windows.sh" >> "%LOGFILE%" 2>&1

if %ERRORLEVEL% NEQ 0 (
  echo.
  echo ERROR: el backup con copia a Windows fallo.
  echo Revisa el archivo: %LOGFILE%
  echo.
  type "%LOGFILE%"
  pause
  exit /b %ERRORLEVEL%
)

echo.
echo Backup completado correctamente.
echo Copia guardada en C:\RespaldosPOS
echo Log guardado en: %LOGFILE%
echo.
type "%LOGFILE%"
pause
exit /b 0
