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

## 4. Aplicar migraciones

```bash
bash migrate.sh
```

## 5. Acceso

- En la PC del cliente: `http://localhost`
- En otro dispositivo de la red: `http://IP_DE_LA_PC`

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
