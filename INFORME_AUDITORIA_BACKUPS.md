# Auditoría del Sistema de Backups

> **Actualización posterior a la auditoría:** los hallazgos de este documento
> describen el estado inicial. Las correcciones ya se aplicaron: copia local
> `.dump` + `.fubackup`, snapshot estable y validado, copia PC con permiso
> persistente mientras el panel Superadmin está activo, OAuth corregido,
> restauración controlada y scheduler Docker separado en `backup-worker`.
> La política vigente es diaria a las **22:00 de Bolivia**. La referencia
> operativa actual es `backend_pos/docs/backup_google_drive.md`.

## Fecha

2026-09-14.

## Resumen ejecutivo

El sistema actual tiene un backup global administrado por `superadmin`, pero no coincide completamente con el flujo descrito:

| Tipo | Estado actual | Observación |
|---|---|---|
| Servidor local | Implementado | Genera `.dump` de PostgreSQL y conserva 3 copias. No incluye fotos en la copia local. |
| Copia automática en PC | No implementada | No existe File System Access API ni selector persistente de carpeta en frontend. |
| Google Drive | Implementado parcialmente/operativo | Usa Google Drive API con OAuth directo desde el servidor, no rclone. Incluye BD, fotos y manifiesto cifrado. |
| Restauración | Implementada | Acepta `.dump`, `.backup` y `.fubackup`; requiere `ENABLE_DB_RESTORE=true`. |

## Hallazgos principales

### 1. Backup del servidor

Código principal:

- `backend_pos/app/modules/config/router.py`
- `backend_pos/app/modules/config/backup_service.py`
- `backend_pos/app/main.py`

Comportamiento real:

- Scheduler dentro del proceso FastAPI.
- Zona horaria `America/La_Paz`.
- Ejecuta `pg_dump -Fc`.
- Guarda archivos `ferreteria_union_backup_YYYYMMDD_HHMMSS.dump`.
- Conserva las 3 copias locales más recientes.
- Usa lock advisory de PostgreSQL para evitar ejecuciones simultáneas.
- Reintenta hasta 3 intentos diarios, separados por 30 minutos.
- La copia local contiene solo la base PostgreSQL.

Discrepancias:

- El valor por defecto del código es `22:00`, no `20:38`.
- La documentación también indica `22:00`.
- En la base Docker auditada no existen claves `BACKUP_AUTOMATICO_*`; por tanto, actualmente no hay una programación guardada activa en esa base.
- El backup local no es `.zip` y no incluye imágenes de productos.
- Las imágenes se incorporan únicamente al paquete cifrado `.fubackup` usado para Drive.

### 2. Backup automático en la PC

No se encontró implementación de:

- `showDirectoryPicker()`.
- File System Access API.
- Permiso persistente de carpeta.
- Descarga automática ante evento WebSocket de nuevo backup.
- Copia local desde el navegador.
- Indicador de navegador compatible Chrome/Edge.
- Estado de permiso o botón “Reactivar acceso”.

La pantalla actual solo permite:

- Descargar manualmente un `.dump`.
- Ejecutar un backup en el directorio del servidor.
- Restaurar un archivo seleccionado manualmente.

### 3. Google Drive

La implementación actual no usa rclone.

Usa directamente:

- Google OAuth.
- Scope `drive.file`.
- `GOOGLE_DRIVE_CLIENT_ID`.
- `GOOGLE_DRIVE_CLIENT_SECRET`.
- `GOOGLE_DRIVE_REDIRECT_URI`.
- Refresh token cifrado con `SECRET_KEY`.
- `BACKUP_ENCRYPTION_KEY` para cifrar el paquete.

El paquete remoto:

- Usa extensión `.fubackup`.
- Incluye `database.dump`.
- Incluye imágenes de productos.
- Incluye `manifest.json`.
- Valida SHA-256 y tamaños al restaurar.
- Usa AES-256-GCM.

Retención actual:

- 7 copias diarias.
- 4 copias semanales ISO.
- 3 copias mensuales.
- Se eliminan los archivos fuera de la unión de esos periodos.

### 4. Permisos

Los endpoints de backup están protegidos para `superadmin`:

- `/config/backup`.
- `/config/backup/settings`.
- `/config/backup/run-configured`.
- `/config/backup/restore`.
- OAuth de Google Drive.
- Desconexión de Google Drive.

La configuración compartida del modal general todavía muestra opciones de backup a usuarios administradores, aunque el backend debe rechazarlos. Para evitar confusión, la UI de backups debería mostrarse exclusivamente en el panel de Superadmin.

### 5. Restauración

La restauración:

- Está deshabilitada si `ENABLE_DB_RESTORE` no está activo.
- Mata conexiones PostgreSQL antes de ejecutar `pg_restore`.
- Usa `--clean`, `--if-exists`, `--exit-on-error`, `--no-owner`, `--no-acl`.
- Restaura imágenes solo desde `.fubackup`.
- Tiene cooldown de 5 minutos por superadmin.
- Requiere contraseña del superadmin.

Riesgo operativo: restaurar sobre la base activa es destructivo. Debe existir una confirmación más explícita y preferiblemente un procedimiento de restauración aislada para pruebas.

## Estado de la pantalla actual

### Panel Superadmin Backups

Existe:

- Configuración de directorio y hora.
- Activación del scheduler.
- Estado de última ejecución.
- Conexión OAuth de Google Drive.
- Activación de subida automática.
- Ejecución manual.
- Descarga manual solo de BD.

Falta o debe corregirse:

- Cargar por defecto la hora acordada `20:38` si esa es la política final.
- Mostrar claramente que el backup local no incluye imágenes.
- Mostrar estado de cada tipo de backup por separado.
- Mostrar tamaño y nombre del último archivo.
- Mostrar retención local y remota.
- Agregar prueba de conexión y prueba de restauración.
- Ocultar configuración de backups del modal de administradores normales.

## Recomendación

No implementar rclone encima de la integración actual sin una decisión explícita. La integración directa con Google Drive ya cubre OAuth, cifrado, retención, subida reanudable y restauración; agregar rclone duplicaría configuración y credenciales.

La política recomendada debe definir explícitamente:

1. Hora del backup del servidor: confirmar `20:38` o mantener `22:00`.
2. Si el backup local debe incluir fotos, generar un paquete `.fubackup` local además del `.dump`.
3. Si se desea implementar copia automática en PC mediante navegador.
4. Si se mantiene Google Drive directo o se reemplaza por rclone.
5. Si la restauración se permitirá en producción o solo en un entorno aislado.

## Conclusión

El backup global de servidor y Google Drive tienen una base sólida y están correctamente orientados a Superadmin. Sin embargo, el flujo de copia automática al PC no existe, la hora `20:38` no está configurada en la base auditada y el backup local no contiene fotografías. Es necesario cerrar esas decisiones antes de declarar los tres tipos de respaldo como funcionalmente completos.

El plan para cerrar estas brechas está en `PLAN_IMPLEMENTACION_BACKUPS.md`.
