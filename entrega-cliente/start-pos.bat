@echo off
setlocal

net session >nul 2>&1
if %ERRORLEVEL% NEQ 0 (
  echo Este script debe ejecutarse como Administrador.
  pause
  exit /b 1
)

echo Iniciando motor de Docker...
wsl -d Ubuntu -u root -e service docker start
timeout /t 3 /nobreak >nul

echo Creando puente de red para otros dispositivos...
for /f "tokens=1" %%a in ('wsl -d Ubuntu -- hostname -I') do set WSL_IP=%%a
netsh interface portproxy delete v4tov4 listenport=80 listenaddress=0.0.0.0 >nul 2>&1
netsh interface portproxy add v4tov4 listenport=80 listenaddress=0.0.0.0 connectport=80 connectaddress=%WSL_IP%
powershell -Command "if (-not (Get-NetFirewallRule -DisplayName 'Saavedra POS HTTP' -ErrorAction SilentlyContinue)) { New-NetFirewallRule -DisplayName 'Saavedra POS HTTP' -Direction Inbound -Action Allow -Protocol TCP -LocalPort 80 | Out-Null }"

echo Iniciando Saavedra POS...
wsl -d Ubuntu -u saavedra -- bash -lc "cd /opt/saavedra-pos && bash /opt/saavedra-pos/start.sh"

if %ERRORLEVEL% NEQ 0 (
  echo Error al iniciar el sistema POS.
  pause
  exit /b %ERRORLEVEL%
)

echo Listo. Ya puedes entrar desde otros dispositivos.
pause
exit /b 0
