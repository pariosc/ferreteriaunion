# Plan de Implementación y Cierre de Backups

## Estado

- **Estado:** implementado; pendiente prueba de aceptación en VPS y restauración aislada.
- **Base:** `INFORME_AUDITORIA_BACKUPS.md`.
- **Alcance:** terminar los tres destinos de respaldo administrados exclusivamente por `superadmin`.
- **Zona horaria:** `America/La_Paz`.
- **Hora acordada:** todos los días a las `22:00` de Bolivia.

## Objetivo final

El sistema debe generar un respaldo general del sistema y distribuirlo de forma segura a:

1. Volumen local del servidor.
2. Carpeta elegida en una computadora del usuario mediante navegador compatible.
3. Google Drive configurado desde Superadmin.

Todos los destinos deben partir del mismo archivo de respaldo generado por el backend. No se debe generar una copia distinta o parcial por tienda.

## Decisiones de arquitectura

### Fuente de verdad

El backend genera el respaldo. El frontend nunca genera dumps ni accede directamente a PostgreSQL.

Cada ejecución produce:

- `.dump`: recuperación rápida de PostgreSQL.
- `.fubackup`: paquete cifrado con PostgreSQL, imágenes y manifiesto SHA-256.

El `.fubackup` será el archivo distribuible a PC y Google Drive. El `.dump` se conserva localmente para restauración rápida.

### Contenido del paquete

```text
database.dump
product-images/
manifest.json
```

El manifiesto debe incluir:

- versión del formato;
- fecha Bolivia;
- tamaño y SHA-256 de la base;
- cantidad y bytes de imágenes;
- nombre del sistema;
- identificador de ejecución.

### Formato de nombres

```text
ferreteria_union_backup_YYYYMMDD_HHMMSS.dump
ferreteria_union_backup_YYYYMMDD_HHMMSS.fubackup
```

## Tipo 1: backup local del servidor

### Comportamiento

- Ejecución automática diaria a las `22:00` Bolivia.
- Todos los días de la semana.
- Hasta 3 intentos diarios con separación de 30 minutos si falla.
- Conserva las 3 copias `.dump` más recientes.
- Conserva también las 3 copias `.fubackup` locales más recientes para que el servidor tenga BD e imágenes.
- El backup local debe registrarse con estado `ok`, `partial` o `error`.

### Cambios backend

Archivos principales:

- `backend_pos/app/modules/config/router.py`.
- `backend_pos/app/modules/config/backup_service.py`.
- `backend_pos/app/main.py`.
- `backend_pos/app/core/config.py`.

Cambios:

- Mantener un único valor por defecto de `22:00`.
- Generar `.dump` y `.fubackup` en la misma ejecución.
- Incluir fotos en la copia local cifrada.
- Aplicar retención local separada para `.dump` y `.fubackup`.
- Emitir evento `backup_completed` después de commit, con nombre, tamaño, fecha y estado, sin exponer secretos.
- Mantener lock advisory para impedir ejecuciones simultáneas.
- Mantener reintentos y registrar el último error.
- Verificar espacio disponible antes de generar el paquete.

## Tipo 2: copia automática en una PC

### Comportamiento funcional

Desde Superadmin:

1. Elegir carpeta con `showDirectoryPicker()`.
2. Conceder permiso de escritura.
3. Mostrar carpeta seleccionada y estado del permiso.
4. Detectar nuevos backups mediante WebSocket y una comprobación inicial.
5. Descargar el `.fubackup` desde el backend.
6. Guardarlo en la carpeta elegida.
7. Evitar duplicados por nombre o identificador de ejecución.
8. Mostrar fecha, tamaño y resultado de la última copia.

El navegador debe advertir claramente:

- Solo funciona en Chrome y Edge compatibles.
- Requiere HTTPS o localhost.
- La pestaña debe estar abierta cuando se genera el backup.
- Si la PC está apagada, esa copia no se descarga automáticamente.
- La carpeta y permiso quedan asociados a ese navegador y equipo.
- Cada PC debe configurarse individualmente.

### API backend

Agregar endpoints exclusivos de `superadmin`:

- `GET /config/backup/latest`.
- `GET /config/backup/download/{filename}`.
- `GET /config/backup/pc/status` si se necesita persistir el último estado por navegador.

Validaciones:

- El archivo debe pertenecer al directorio permitido.
- Solo se permiten nombres generados por el sistema.
- No aceptar rutas arbitrarias.
- Responder `404` si el backup ya no existe.
- No exponer `.dump` si el flujo de PC requiere únicamente `.fubackup`.

### Cambios frontend

Archivos principales:

- `frontend_pos/src/app/pages/superadmin/backups-superadmin.ts`.
- `frontend_pos/src/app/services/websocket.service.ts` o servicio de sincronización existente.
- `frontend_pos/src/app/services/cache-invalidation.service.ts`, si corresponde.

Agregar:

- Tarjeta `Respaldo automático en esta PC`.
- Botón `Elegir carpeta en esta PC`.
- Botón `Reactivar acceso`.
- Estado `Conectado`, `Permiso pendiente`, `Permiso revocado` o `No compatible`.
- Último archivo copiado y último error.
- Copia inicial del backup más reciente después de conceder permiso.
- Listener para `backup_completed`.
- Cola para no iniciar dos descargas simultáneas.
- Verificación de nombre/tamaño antes de escribir.
- Liberación de referencias y suscripciones en `ngOnDestroy`.

## Tipo 3: Google Drive

### Decisión

Se conserva la integración directa actual con Google Drive API. No se agregará rclone en esta fase porque duplicaría OAuth, credenciales, retención y monitoreo.

### Comportamiento

- OAuth de cuenta dedicada.
- Scope limitado `drive.file`.
- Refresh token cifrado con `SECRET_KEY`.
- `.fubackup` cifrado con `BACKUP_ENCRYPTION_KEY`.
- Subida resumible con reintentos.
- Retención: 7 diarias, 4 semanales y 3 mensuales.
- No subir duplicados por periodo.
- Mostrar cuenta, último upload, estado y error.

### Cambios necesarios

- Mantener el flujo OAuth actual.
- Cambiar la ejecución para subir el mismo `.fubackup` generado localmente, evitando crear paquetes duplicados.
- Validar que `BACKUP_ENCRYPTION_KEY` no esté vacía antes de activar Drive.
- Añadir botón `Probar conexión` sin generar backup completo.
- Añadir botón `Probar subida` usando un archivo controlado o el último backup existente.
- Mostrar cantidad de archivos retenidos y eliminados.

## Permisos y frontend

### Solo Superadmin

Debe poder:

- ver configuración;
- cambiar hora y activación;
- ejecutar ahora;
- configurar PC;
- conectar/desconectar Drive;
- restaurar;
- ver errores y retención.

### Admin normal y vendedor

- No deben ver tarjetas de gestión de backup.
- No deben recibir controles de directorio, Drive, restauración ni ejecución manual.
- Si existe acceso al modal general de configuración, la sección de backups debe ocultarse con `canPage`/`canAction` y no solo CSS.
- El backend debe seguir rechazando cualquier intento directo.

## Restauración

### Reglas

- Solo `superadmin`.
- Contraseña válida siempre.
- Confirmación explícita con archivo, fecha y advertencia de sobrescritura.
- Cooldown por usuario.
- Rechazar archivos fuera de extensión y tamaño permitido.
- Validar manifiesto, cifrado, SHA-256, tamaño e imágenes.
- Registrar auditoría de quién restauró, cuándo y qué archivo.

### Procedimiento recomendado

1. Crear backup actual antes de restaurar.
2. Bloquear temporalmente operaciones de vendedores.
3. Terminar conexiones activas.
4. Restaurar BD.
5. Restaurar imágenes si es `.fubackup`.
6. Verificar `/health`, migración, login y conteos básicos.
7. Reabrir operación.

La restauración aislada en staging debe probarse periódicamente. No se debe declarar un backup válido sin probar recuperación.

## Configuración propuesta

```text
BACKUP_AUTOMATICO_ENABLED=true
BACKUP_AUTOMATICO_TIME=22:00
BACKUP_AUTOMATICO_DAYS=0,1,2,3,4,5,6
BACKUP_AUTOMATICO_DIRECTORY=/app/backups
BACKUP_ENCRYPTION_KEY=<secreto fuera del servidor>
```

Google Drive:

```text
GOOGLE_DRIVE_CLIENT_ID=...
GOOGLE_DRIVE_CLIENT_SECRET=...
GOOGLE_DRIVE_REDIRECT_URI=https://dominio/config/backup/google-drive/callback
```

## Fases de implementación

### B1: servidor local

- Unificar la hora en `22:00`.
- Generar `.dump` y `.fubackup`.
- Incluir imágenes en copia local cifrada.
- Ajustar retención y estados.
- Agregar pruebas de archivo, manifiesto e integridad.

### B2: PC

- Implementar API de último backup y descarga segura.
- Implementar File System Access API.
- Implementar permisos, eventos, cola y estado visual.
- Probar Chrome/Edge en Windows, Linux y macOS cuando sea posible.

### B3: Drive

- Validar conexión y prueba de subida.
- Reutilizar paquete local.
- Verificar retención real con archivos de prueba.
- Probar token vencido, error de red y falta de clave.

### B4: permisos y UX

- Ocultar backup del modal de usuarios normales.
- Mejorar panel Superadmin con tres tarjetas independientes.
- Mostrar estados de servidor, PC y Drive por separado.
- Añadir indicadores de último éxito y último error.

### B5: restauración y aceptación

- Ejecutar restauración en base aislada.
- Validar imágenes, hash y conteos.
- Registrar auditoría.
- Documentar procedimiento de emergencia.

## Pruebas de aceptación

- Backup automático se ejecuta a las `22:00` Bolivia.
- Se generan `.dump` y `.fubackup`.
- `.fubackup` contiene BD, imágenes y manifiesto válido.
- Se conservan las cantidades de retención configuradas.
- La PC configurada recibe un backup nuevo con la pestaña abierta.
- La PC apagada no genera falsos estados de éxito.
- Drive recibe el paquete y aplica retención.
- Un fallo de Drive no marca como fallido el backup local; debe quedar `partial`.
- Admin normal recibe `403` y no ve la configuración.
- Restauración valida contraseña, cifrado, hash e imágenes.
- Restauración aislada recupera el sistema correctamente.

## Criterio de cierre

La funcionalidad se considerará terminada únicamente cuando los tres destinos funcionen, el panel Superadmin muestre estados independientes y exista una restauración aislada comprobada.

## Registro de implementación

### Primera entrega ejecutada

- `.dump` y `.fubackup` local con BD, imágenes y manifiesto.
- Hora inicial `22:00`, editable desde Superadmin.
- API de último backup y descarga segura para PC.
- Copia PC con File System Access API y evento WebSocket.
- Credenciales OAuth de Drive configurables desde la página y almacenadas cifradas.
- Integración directa Google Drive conservada; no se usa rclone.
- Gestión de backups restringida visualmente a Superadmin.
- Pruebas de cifrado, manifiesto, restauración de imágenes, retención y subida reanudable aprobadas.
- Build frontend aprobado.

Pendiente operativo: ingresar las credenciales OAuth de Google Cloud, configurar `BACKUP_ENCRYPTION_KEY`, ejecutar un backup real y probar restauración aislada.
