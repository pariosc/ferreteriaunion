# Saavedra POS - Paquete de Entrega Windows + WSL

## Estructura esperada en la PC del cliente

Copiar todo este contenido a:

`/opt/saavedra-pos`

Archivos minimos:

- `docker-compose.prod.yml`
- `.env`
- `build-images.sh` (solo proveedor)
- `backup.sh`
- `backup-to-windows.sh`
- `run-backup.bat`
- `run-backup-to-windows.bat`
- `start-pos.bat`
- `update-pos.bat`
- `start.sh`
- `stop.sh`
- `migrate.sh`
- `update.sh`
- `saavedra-pos-images.tar`

## 1. Cargar imagenes Docker

### Si sos el proveedor y vas a generarlas

Desde tu maquina:

```bash
bash build-images.sh
bash export-images.sh
```

### En la PC del cliente

Dentro de WSL, en `/opt/saavedra-pos`:

```bash
bash import-images.sh
```

## 2. Crear archivo `.env`

Copiar desde `.env.example`:

```bash
cp .env.example .env
```

Editar valores reales.

## 3. Levantar el sistema

```bash
bash start.sh
```

Antes de entregar en produccion, seguir tambien la checklist:

```text
DEPLOYMENT_CHECKLIST.md
```

## 4. Aplicar migraciones

```bash
bash migrate.sh
```

## 5. Acceso

- En la PC del cliente: `http://localhost`
- En otro dispositivo de la red: `http://IP_DE_LA_PC`

### Acceso por Tailscale

Para pocos usuarios internos y sin dominio publico, usar Tailscale. Ver guia completa en:

```text
backend_pos/deploy/TAILSCALE.md
```

En ese modo se recomienda configurar en `.env`:

```env
FRONTEND_HTTP_BIND=127.0.0.1:8080
ALLOWED_ORIGINS=https://NOMBRE-MAQUINA.TAILNET.ts.net
```

## 6. Comandos de soporte

Levantar:

```bash
bash start.sh
```

Parar:

```bash
bash stop.sh
```

Actualizar despues de cargar imagenes nuevas:

```bash
bash update.sh
```

Ver estado:

```bash
docker compose -f docker-compose.prod.yml ps
```

Ver logs:

```bash
docker compose -f docker-compose.prod.yml logs -f
```

## 7. Respaldo automatico

### Respaldo desde la app a un flash USB

Modo simple recomendado para Windows/WSL: copiar la ruta del USB visible desde WSL y pegarla en la app.

Si el flash aparece en Windows como unidad `E:`, desde WSL normalmente sera:

```text
/mnt/e
```

Entonces puedes crear una carpeta en el flash, por ejemplo `RespaldosPOS`, y en la app usar:

```text
/mnt/e/RespaldosPOS
```

Para este modo, `.env` debe tener:

```env
BACKUP_ALLOWED_ROOTS=/app/backups,/mnt
BACKUP_HOST_MOUNT_PATH=/mnt
```

Antes de levantar Docker, verificar que la ruta exista y corresponda al flash. Si la ruta no existe, Docker podria crear una carpeta local con ese nombre y el respaldo no quedaria en el USB.

Alternativa mas cerrada: montar solo una carpeta especifica del USB:

```env
BACKUP_USB_HOST_PATH=/mnt/e/RespaldosPOS
BACKUP_ALLOWED_ROOTS=/app/backups
```

Y en la app usar:

```text
/app/backups/usb
```

Ejemplos utiles:

- Linux/WSL con USB montado manualmente: `/mnt/usb-pos`
- USB visible en Windows como unidad E: `/mnt/e/RespaldosPOS`
- Carpeta local de Windows accesible desde WSL: `/mnt/c/RespaldosPOS`

La restauracion de base de datos queda apagada por seguridad:

```env
ENABLE_DB_RESTORE=false
```

Para restaurar, cambiar temporalmente a `true`, reiniciar el backend, restaurar, y volver a dejarlo en `false`.

### Script Linux dentro de WSL

Archivo:

```text
/opt/saavedra-pos/backup.sh
```

Hace lo siguiente:

- genera un `.dump`
- lo comprime a `.dump.gz`
- guarda en `/opt/saavedra-pos/backups/`
- elimina respaldos con más de 7 días

### Script Windows para Task Scheduler

Archivo:

```text
run-backup.bat
```

### Variante con copia a Windows

Si querés además una copia visible en Windows:

```text
run-backup-to-windows.bat
```

Eso guarda también en:

```text
C:\RespaldosPOS
```

Antes de usarlo, editar:

- `Ubuntu` por el nombre real de la distro WSL si cambió
- `TU_USUARIO` por el usuario Linux real

### Probar manualmente

Desde Windows:

```bat
run-backup.bat
```

### Programarlo en Task Scheduler

Crear una tarea con:

- Programa/script: ruta a `run-backup.bat`
- Trigger: diario
- Hora recomendada: cierre de tienda o noche

Ejemplo recomendado:

- todos los días a las `20:00`

Los archivos quedarán en:

```text
/opt/saavedra-pos/backups/
```

Y opcionalmente también en:

```text
C:\RespaldosPOS
```

## 8. Autoarranque recomendado en Windows

Tambien puedes usar directamente:

```text
start-pos.bat
```

en Task Scheduler si prefieres que Windows ejecute un `.bat` en vez del comando `wsl` manual.

## 8.1 Script de actualización desde Windows

Archivo:

```text
update-pos.bat
```

Sirve para ejecutar desde Windows una actualización del stack ya cargado en WSL.

Crear una tarea en Windows Task Scheduler con:

Programa:

```text
wsl
```

Argumentos:

```text
-d Ubuntu -u TU_USUARIO -- bash -lc "/opt/saavedra-pos/start.sh"
```

## 9. Notas

- Postgres queda expuesto solo a `127.0.0.1:5433`
- El frontend queda en puerto `80`
- El backend queda en puerto `8000`
- Si cambias imagenes, volver a ejecutar `import-images.sh` y luego `update.sh`
