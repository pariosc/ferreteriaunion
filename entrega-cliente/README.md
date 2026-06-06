# Saavedra POS - Instalacion Cliente (Windows 10 Pro + WSL2)

Esta carpeta es la version limpia del paquete para instalar en una PC del cliente con **Windows 10 Pro** usando **WSL2 + Ubuntu + Docker dentro de WSL**.

## Antes de empezar en Windows 10 Pro

### Requisitos del host Windows

- Windows 10 Pro actualizado
- Virtualizacion activada en BIOS/UEFI
- Permisos de administrador en Windows
- Conexion a internet durante la instalacion inicial

### 1. Abrir PowerShell como Administrador

Ejecutar:

```powershell
wsl --install
```

Si ese comando no instala Ubuntu automaticamente, ejecutar luego:

```powershell
wsl --install -d Ubuntu
```

Reiniciar la PC si Windows lo pide.

Si WSL no instala correctamente, verificar que esten habilitadas estas caracteristicas de Windows:

- **Subsistema de Windows para Linux**
- **Plataforma de maquina virtual**

### 2. Verificar estado de WSL

```powershell
wsl --status
```

### 3. Ver nombre exacto de la distro

```powershell
wsl -l -v
```

Debes confirmar que aparezca algo como:

```text
Ubuntu
```

Si el nombre es distinto, ese mismo nombre hay que usarlo en los `.bat`.

### 4. Abrir Ubuntu y crear usuario Linux

La primera vez Ubuntu pedirá:

- nombre de usuario Linux
- contraseña Linux

Ese nombre es el que luego usarás en los `.bat` como `TU_USUARIO`.

### 5. Instalar Docker dentro de Ubuntu

En Ubuntu:

```bash
sudo apt update && sudo apt upgrade -y
sudo apt install -y ca-certificates curl gnupg lsb-release
sudo mkdir -p /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg | sudo gpg --dearmor -o /etc/apt/keyrings/docker.gpg
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo $VERSION_CODENAME) stable" | sudo tee /etc/apt/sources.list.d/docker.list > /dev/null
sudo apt update
sudo apt install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo usermod -aG docker $USER
```

Cerrar Ubuntu y volver a abrirlo.

### 6. Activar systemd en WSL

```bash
sudo nano /etc/wsl.conf
```

Poner:

```ini
[boot]
systemd=true
```

Volver a PowerShell y ejecutar:

```powershell
wsl --shutdown
```

Abrir Ubuntu otra vez y ejecutar:

```bash
sudo systemctl enable docker
sudo systemctl start docker
docker info
docker compose version
```

### 7. Corregir iptables para Docker en Ubuntu 22.04 (recomendado)

Si Docker da problemas de red dentro de WSL, ejecutar:

```bash
sudo update-alternatives --set iptables /usr/sbin/iptables-legacy
sudo update-alternatives --set ip6tables /usr/sbin/ip6tables-legacy
```

## Contenido

- `docker-compose.prod.yml`
- `.env.cliente-ejemplo`
- `ensure-docker.sh`
- `start.sh`
- `stop.sh`
- `migrate.sh`
- `seed.sh`
- `update.sh`
- `backup.sh`
- `backup-to-windows.sh`
- `build-images.sh` (solo proveedor)
- `export-images.sh` (solo proveedor)
- `import-images.sh`
- `start-pos.bat`
- `update-pos.bat`
- `run-backup.bat`
- `run-backup-to-windows.bat`
- `CHECKLIST-INSTALACION.md`

## Flujo rapido

### En tu maquina

```bash
bash build-images.sh
bash export-images.sh
```

Importante: si hiciste cambios en backend o frontend, siempre debes volver a ejecutar ambos pasos.
En especial, el frontend Angular actual genera su build dentro de `dist/.../browser/`.
Si usas una imagen vieja, al abrir `http://localhost` puede aparecer la pagina por defecto de nginx en vez del login.

Eso genera:

```text
saavedra-pos-images.tar
```

### En la PC del cliente (Windows 10 Pro + WSL)

Copiar esta carpeta completa a:

```text
/opt/saavedra-pos
```

Luego:

```bash
bash import-images.sh
cp .env.cliente-ejemplo .env
bash start.sh
bash migrate.sh
bash seed.sh
```

## Preparacion de WSL

Antes de la entrega final, en Ubuntu WSL:

```bash
sudo nano /etc/wsl.conf
```

Contenido:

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

## Desde Windows

- Iniciar sistema: `start-pos.bat`
- Actualizar sistema: `update-pos.bat`
- Backup diario: `run-backup-to-windows.bat`

Todos los `.bat` deben ejecutarse como **Administrador**.

Los scripts de backup generan logs en la misma carpeta:

- `backup-log.txt`
- `backup-to-windows-log.txt`

## Notas

- Editar los `.bat` si la distro o usuario WSL son distintos a los valores por defecto
- La app queda en `http://localhost`
- Los backups con copia en Windows quedan en `C:\RespaldosPOS`
- Usar `.env.cliente-ejemplo` como base para produccion
- Primer acceso por defecto despues de `seed.sh`:
  - usuario: `admin`
  - contraseña: `admin`
- Cambiar la contraseña del admin apenas ingreses por primera vez

## Que editar en los `.bat`

Archivos a editar:

- `start-pos.bat`
- `update-pos.bat`
- `run-backup.bat`
- `run-backup-to-windows.bat`

Al inicio de cada archivo ajustar, si hace falta:

- `WSL_DISTRO=Ubuntu` por el nombre real de la distro WSL (ver `wsl -l -v`)
- `WSL_USER=saavedra` por el usuario Linux creado al abrir Ubuntu
- `POS_DIR=/opt/saavedra-pos` solo si se instala en otra ruta

Ejemplo:

```bat
set "WSL_DISTRO=Ubuntu"
set "WSL_USER=saavedra"
set "POS_DIR=/opt/saavedra-pos"
```

`start-pos.bat` ya está preparado para:

- iniciar Docker en WSL
- crear el `portproxy` para que otros dispositivos entren por la red local
- abrir la regla de firewall de Windows para el puerto 80

Debe ejecutarse como **Administrador**.

## Resumen operativo para Windows 10 Pro

1. Instalar WSL2 y Ubuntu
2. Instalar Docker dentro de Ubuntu
3. Copiar este paquete a `/opt/saavedra-pos`
4. Importar imagenes con `import-images.sh`
5. Crear `.env`
6. Ejecutar `start.sh`, `migrate.sh` y `seed.sh`
7. Entrar por `http://localhost`
8. Programar `start-pos.bat` y `run-backup-to-windows.bat` en Task Scheduler
