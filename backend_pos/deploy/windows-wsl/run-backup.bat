@echo off
setlocal

REM Ejecuta backup dentro de WSL2
REM Cambia Ubuntu por el nombre real de tu distro si hace falta
REM Cambia TU_USUARIO por el usuario Linux que configuraste en WSL

wsl -d Ubuntu -u TU_USUARIO -- bash -lc "cd /opt/saavedra-pos && export $(grep -v '^#' .env | xargs) && bash /opt/saavedra-pos/backup.sh"

if %ERRORLEVEL% NEQ 0 (
  echo Backup finalizo con error.
  exit /b %ERRORLEVEL%
)

echo Backup completado correctamente.
exit /b 0
