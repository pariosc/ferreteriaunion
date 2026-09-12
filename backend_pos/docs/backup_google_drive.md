# Backup general con Google Drive

## Política aplicada

- Una ejecución automática diaria, por defecto a las `22:00` de Bolivia.
- Tres archivos `.dump` locales como recuperación rápida.
- En Google Drive se conserva la unión de 7 copias diarias, 4 semanales y 3 mensuales.
- No se crean copias repetidas para cada grupo: un mismo archivo puede ser diario, semanal y mensual.
- El respaldo es general para todo el sistema, no uno por administrador.
- La copia de Drive usa `.fubackup` e incluye base PostgreSQL, imágenes de productos y manifiesto SHA-256.

## Preparar Google Cloud y Gmail

1. Crear una cuenta Gmail dedicada para los respaldos y activar la verificación en dos pasos.
2. En Google Cloud crear un proyecto y habilitar **Google Drive API**.
3. Configurar la pantalla de consentimiento OAuth. Para que el `refresh_token` no venza cada 7 días, publicar la app en modo **Producción**; se puede limitar el acceso a la cuenta dedicada.
4. Crear credenciales OAuth tipo **Aplicación web**.
5. Registrar como URI autorizada exactamente el valor que tendrá `GOOGLE_DRIVE_REDIRECT_URI`, por ejemplo:

   `https://pos.tudominio.com/config/backup/google-drive/callback`

6. Completar en `.env`:

   ```dotenv
   GOOGLE_DRIVE_CLIENT_ID=...
   GOOGLE_DRIVE_CLIENT_SECRET=...
   GOOGLE_DRIVE_REDIRECT_URI=https://pos.tudominio.com/config/backup/google-drive/callback
   BACKUP_ENCRYPTION_KEY=...
   ```

   La clave se puede generar con:

   ```bash
   python3 -c "import secrets; print(secrets.token_urlsafe(48))"
   ```

7. Reiniciar/recrear el backend, entrar como superadmin a **Backups**, pulsar **Conectar Google Drive**, autorizar la cuenta y activar **Subir backups automáticos**.

La aplicación solicita `drive.file`: solo administra la carpeta y archivos que ella misma crea. El token de actualización se guarda cifrado con `SECRET_KEY`.

## Recuperación

- Los `.dump` locales se restauran con el flujo existente cuando `ENABLE_DB_RESTORE=true`.
- Un `.fubackup` descargado de Drive también puede subirse en Restaurar; el backend valida el cifrado y SHA-256, restaura PostgreSQL y repone las imágenes incluidas.
- Guardar `BACKUP_ENCRYPTION_KEY`, `SECRET_KEY` y el `.env` en un gestor de contraseñas fuera del servidor. Cambiar `BACKUP_ENCRYPTION_KEY` hace ilegibles las copias anteriores.
- Probar una restauración periódicamente en un entorno aislado antes de depender del respaldo en producción.
