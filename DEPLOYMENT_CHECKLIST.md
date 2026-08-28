# Checklist Operativo De Despliegue

Usar esta lista antes de entregar o poner en produccion una instalacion del POS.

## 1. Entorno

- Copiar el paquete a `/opt/saavedra-pos` en WSL.
- Crear `.env` desde `.env.example`.
- Cambiar `POSTGRES_PASSWORD` por una contrasena real.
- Cambiar `SECRET_KEY` por un valor aleatorio largo.
- Confirmar que `ENABLE_DB_RESTORE=false`.
- Confirmar que no hay `.env` reales dentro del repositorio ni del paquete publico.

## 2. Acceso

- Para Tailscale, apuntar el proxy al frontend HTTPS local `https://127.0.0.1:4300`.
- Para Tailscale, configurar `ALLOWED_ORIGINS` exactamente igual a la URL HTTPS MagicDNS del navegador.
- Ejecutar `sudo tailscale serve --https=443 https+insecure://127.0.0.1:4300`.
- Verificar acceso desde un dispositivo autorizado: `https://NOMBRE-MAQUINA.TAILNET.ts.net`.
- No publicar el backend `:8000` ni PostgreSQL a internet.

## 3. Backup USB

- Conectar el flash USB antes de levantar Docker.
- Crear una carpeta de backups en el USB, por ejemplo `RespaldosPOS`.
- En WSL verificar la ruta real, por ejemplo `/mnt/e/RespaldosPOS`.
- En `.env` usar `BACKUP_ALLOWED_ROOTS=/app/backups,/mnt` y `BACKUP_HOST_MOUNT_PATH=/mnt`.
- En la app configurar la ruta de backup como `/mnt/e/RespaldosPOS`.
- Ejecutar un backup manual desde la app.
- Confirmar que el archivo `.dump` aparece fisicamente en el USB.
- Programar backup automatico en horario de cierre.

## 4. Base De Datos

- Cargar imagenes Docker con `bash import-images.sh` si es una PC cliente.
- Levantar con `bash start.sh`.
- Aplicar migraciones con `bash migrate.sh`.
- Verificar contenedores con `docker compose -f docker-compose.prod.yml ps`.
- Revisar logs iniciales con `docker compose -f docker-compose.prod.yml logs -f`.

## 5. Prueba Funcional Minima

- Iniciar sesion como admin.
- Cambiar la contrasena temporal del usuario si aplica.
- Crear o verificar sucursal, almacen y caja.
- Crear un producto normal y subir imagen JPG/PNG/WebP menor a 5 MB.
- Abrir caja.
- Hacer una venta simple.
- Imprimir ticket 80mm.
- Hacer una nota carta.
- Crear preparado con anticipo.
- Imprimir comprobante de preparado.
- Cobrar preparado desde POS y verificar que el ticket muestre `Total venta`, `A cuenta aplicado` y `TOTAL COBRADO`.
- Cerrar caja y revisar reporte Z.
- Generar backup manual y confirmar archivo en USB.

## 6. Seguridad Final

- Confirmar `ALLOWED_ORIGINS` sin localhost en produccion Tailscale/cloud.
- Confirmar `ENABLE_DB_RESTORE=false` despues de cualquier restauracion.
- Confirmar que `backend` publica solo `127.0.0.1:9000:8000`, no `8000:8000`, en produccion.
- Confirmar headers de seguridad activos en `frontend_pos/nginx.conf`.
- Confirmar que los usuarios tienen permisos minimos necesarios.
