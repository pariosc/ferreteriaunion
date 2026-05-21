@echo off
setlocal

REM Actualiza el sistema POS dentro de WSL2
REM Cambia Ubuntu por el nombre real de tu distro si hace falta
REM Cambia TU_USUARIO por tu usuario Linux real

wsl -d Ubuntu -u TU_USUARIO -- bash -lc "cd /opt/saavedra-pos && bash /opt/saavedra-pos/update.sh"

if %ERRORLEVEL% NEQ 0 (
  echo Error al actualizar el sistema POS.
  exit /b %ERRORLEVEL%
)

echo Sistema POS actualizado correctamente.
exit /b 0
