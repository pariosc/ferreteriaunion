# Backup general con Google Drive

## Arquitectura para VPS

La subida a Google Drive se hace vía `rclone` (ver `app/core/rclone_backup.py`),
no con un cliente OAuth2 propio. Antes de este cambio el backend hablaba
directo con la API de Drive usando credenciales OAuth registradas en Google
Cloud Console; se reemplazó porque eso exigía tener dominio público + HTTPS ya
funcionando antes de poder conectar (el callback OAuth no acepta IP ni
localhost en VPS) y crear un proyecto de Google Cloud por instalación. rclone
usa su propia app registrada, así que el login de Google nunca pasa por
Google Cloud Console y funciona desde el día uno.

El servicio dedicado `backup-worker` sigue corriendo el scheduler de
respaldos (`backup_scheduler_loop`), separado del proceso web `backend` — esto
permite mostrar el estado en Superadmin y aplicar la retención desde el
sistema con una única configuración desplegable en Docker. La configuración
de rclone (`rclone.conf`) vive en un volumen Docker persistente montado en
`/root/.config/rclone`, **compartido entre `backend` y `backup-worker`**: el
primero es quien autoriza el remote (endpoint `/config/backup/drive/authorize`)
y también sube de forma síncrona cuando el superadmin usa "Generar ahora"; el
segundo es quien sube en la corrida automática nocturna.

## Política aplicada

- Una ejecución automática diaria, por defecto a las `22:00` de Bolivia.
- Si falla, realiza hasta 3 intentos en el día separados por 30 minutos.
- Tres archivos `.dump` locales como recuperación rápida.
- Tres archivos `.fubackup` locales cifrados con BD, imágenes y manifiesto.
- En Google Drive se conserva la unión de 7 copias diarias, 4 semanales y 3 mensuales.
- No se crean copias repetidas para cada grupo: un mismo archivo puede ser diario, semanal y mensual.
- El respaldo es general para todo el sistema, no uno por administrador.
- La copia de Drive usa `.fubackup` e incluye base PostgreSQL, imágenes de productos y manifiesto SHA-256.

## Preparar Google Drive (sin Google Cloud Console)

1. (Opcional pero recomendado) Crear una cuenta Gmail dedicada para los
   respaldos y activar la verificación en dos pasos. Una cuenta Google
   dispone de hasta 15 GB gratuitos.
2. En **tu propia computadora** (no en el VPS, porque hace falta un navegador
   real) instalar rclone (rclone.org/downloads) y correr:

   ```bash
   rclone authorize "drive"
   ```

3. Se abre el navegador pidiendo iniciar sesión con la cuenta de Drive.
   rclone pide el alcance `drive.file` (solo administra la carpeta y archivos
   que él mismo crea).
4. La terminal imprime un bloque JSON al terminar. Copiarlo completo.
5. Completar en `.env` del backend (solo esta variable, nada de OAuth):

   ```dotenv
   BACKUP_ENCRYPTION_KEY=...
   ```

   Generarla con:

   ```bash
   python3 -c "import secrets; print(secrets.token_urlsafe(48))"
   ```

6. Recrear `backend` y `backup-worker`, entrar como superadmin a **Backups**,
   en la tarjeta "Google Drive" completar el nombre del remote (ej. `gdrive`)
   y carpeta opcional, pegar el token del paso 4 en "Token de rclone
   authorize", pulsar **Autorizar**, luego **Guardar remote/carpeta** y
   **Probar conexión**, y por último activar **Subir backups automáticos**.

El token queda guardado en `rclone.conf` dentro del volumen persistente, no en
la base de datos de la aplicación.

## Recuperación

- Los `.dump` locales se restauran con el flujo existente cuando `ENABLE_DB_RESTORE=true`.
- Un `.fubackup` descargado de Drive también puede subirse en Restaurar; el backend valida el cifrado y SHA-256, restaura PostgreSQL y repone las imágenes incluidas.
- Guardar `BACKUP_ENCRYPTION_KEY`, `SECRET_KEY` y el `.env` en un gestor de contraseñas fuera del servidor. Cambiar `BACKUP_ENCRYPTION_KEY` hace ilegibles las copias anteriores.
- Probar una restauración periódicamente en un entorno aislado antes de depender del respaldo en producción.
- La prueba de aceptación debe confirmar tanto el `.dump` local como el
  `.fubackup` remoto y una restauración aislada.
- En producción `ENABLE_DB_RESTORE` debe permanecer en `false` y habilitarse
  únicamente durante una recuperación planificada. El flujo crea una copia
  preventiva, bloquea operaciones y usa una transacción única de PostgreSQL.
