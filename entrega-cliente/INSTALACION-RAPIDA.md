# Instalacion Rapida - Saavedra POS (Windows 10 Pro + WSL2)

Esta guia rapida esta pensada especificamente para una PC con **Windows 10 Pro**.

## Requisitos previos

- Windows 10 Pro
- Virtualizacion activada en BIOS/UEFI
- Usuario con permisos de administrador en Windows
- Conexion a internet para la instalacion inicial

## 0. Preparar Windows 10 Pro

Abrir PowerShell como administrador y ejecutar:

```powershell
wsl --install
```

Si Ubuntu no queda instalado automaticamente:

```powershell
wsl --install -d Ubuntu
```

Reiniciar si Windows lo pide.

Luego abrir Ubuntu, crear el usuario Linux y seguir.

Si WSL no queda habilitado correctamente, verificar en "Activar o desactivar las caracteristicas de Windows" que esten activadas:

- Subsistema de Windows para Linux
- Plataforma de maquina virtual

### Ver nombre exacto de la distro

```powershell
wsl -l -v
```

Confirmar que aparezca `Ubuntu`. Si aparece otro nombre, ese mismo nombre debe ir en los `.bat`.

## 1. Editar los `.bat`

Revisar al inicio de estos archivos:

- `start-pos.bat`
- `update-pos.bat`
- `run-backup.bat`
- `run-backup-to-windows.bat`

los valores:

- `WSL_DISTRO=Ubuntu`
- `WSL_USER=saavedra`
- `POS_DIR=/opt/saavedra-pos`

Cambiar solo si el nombre de la distro, el usuario Linux o la ruta de instalacion son distintos.

## 2. Copiar carpeta

Copiar esta carpeta completa a:

```bash
/opt/saavedra-pos
```

## 3. Copiar imagenes

Poner `saavedra-pos-images.tar` dentro de `/opt/saavedra-pos`

## 4. Cargar imagenes

En WSL:

```bash
cd /opt/saavedra-pos
bash import-images.sh
```

## 4.1 Preparar Docker en WSL

En Ubuntu WSL:

```bash
sudo nano /etc/wsl.conf
```

Poner:

```ini
[boot]
systemd=true
```

Luego en Windows:

```powershell
wsl --shutdown
```

Volver a abrir Ubuntu y ejecutar:

```bash
sudo systemctl enable docker
sudo systemctl start docker
docker info
```

Si Docker presenta problemas de red dentro de WSL:

```bash
sudo update-alternatives --set iptables /usr/sbin/iptables-legacy
sudo update-alternatives --set ip6tables /usr/sbin/ip6tables-legacy
```

Si `docker compose version` falla, instalar Docker dentro de Ubuntu antes de continuar.

## 5. Crear `.env`

```bash
cp .env.cliente-ejemplo .env
```

Editar credenciales si hace falta.

## 6. Levantar sistema

```bash
bash start.sh
bash migrate.sh
bash seed.sh
```

## 7. Abrir en navegador

```text
http://localhost
```

## 7.1 Primer ingreso

Credenciales iniciales despues de ejecutar `seed.sh`:

```text
usuario: admin
contraseña: admin
```

Cambiar la contraseña apenas ingreses.

## 8. Programar automatico

### Autoarranque
Usar en Task Scheduler:

```text
start-pos.bat
```

Ejecutarlo como **Administrador**.

### Backup diario
Usar en Task Scheduler:

```text
run-backup-to-windows.bat
```

Ejecutarlo como **Administrador**.

Si falla, revisar el archivo:

```text
backup-to-windows-log.txt
```

Hora recomendada:

```text
20:00
```

## 9. Carpeta de respaldos en Windows

```text
C:\RespaldosPOS
```

## 10. Resumen rapido

1. Instalar WSL2 y Ubuntu
2. Instalar Docker dentro de Ubuntu
3. Copiar esta carpeta a `/opt/saavedra-pos`
4. Poner `saavedra-pos-images.tar` en esa carpeta
5. Ejecutar `bash import-images.sh`
6. Crear `.env`
7. Ejecutar `bash start.sh`
8. Ejecutar `bash migrate.sh`
9. Ejecutar `bash seed.sh`
10. Entrar por `http://localhost`
