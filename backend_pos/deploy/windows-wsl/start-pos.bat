@echo off
setlocal

REM Inicia el sistema POS dentro de WSL2
REM Cambia Ubuntu por el nombre real de tu distro si hace falta
REM Cambia TU_USUARIO por tu usuario Linux real

wsl -d Ubuntu -u TU_USUARIO -- bash -lc "cd /opt/saavedra-pos && bash /opt/saavedra-pos/start.sh"

if %ERRORLEVEL% NEQ 0 (
  echo Error al iniciar el sistema POS.
  exit /b %ERRORLEVEL%
)

echo Sistema POS iniciado correctamente.
exit /b 0
