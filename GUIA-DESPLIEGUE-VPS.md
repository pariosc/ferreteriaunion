# Guía de despliegue en VPS — Ferretería Unión y proxy central

## Imagen del frontend para el VPS compartido

```bash
docker build --build-arg API_UPSTREAM=ferreteria_union_backend:8000 -t ferreteria-union-frontend:VERSION frontend_pos
```

Si usas `frontend_pos/Dockerfile.prebuilt`, pasa el mismo `--build-arg API_UPSTREAM=ferreteria_union_backend:8000` junto con el contexto del frontend compilado.

Incluye `frontend_pos/verificar-frontend-vps.sh` como `verificar-frontend-vps.sh` en el paquete. En el actualizador, llama al verificador con la imagen candidata después de `docker load` y antes de modificar `.env` o ejecutar migraciones. Cuando el paquete completo trae una nueva versión, actualiza `FRONTEND_IMAGE` junto con `APP_VERSION` si ya existe esa variable. Conserva las etiquetas `rollback-upstream-*` durante la limpieza de imágenes.

Para comprobar manualmente la imagen candidata, usa este comando.

```bash
sh frontend_pos/verificar-frontend-vps.sh ferreteria-union-frontend:VERSION
```

Para reemplazar únicamente el frontend, configura `FRONTEND_IMAGE` con la etiqueta candidata y conserva `APP_VERSION` para el backend y el trabajador de respaldo. Si regeneras el paquete del VPS, conserva esta referencia en el servicio `frontend`.

```yaml
image: ${FRONTEND_IMAGE:-ferreteria-union-frontend:${APP_VERSION}}
```

Desde la carpeta de producción, con el respaldo y la imagen anterior disponibles, aplica el cambio con `docker compose --env-file .env -f docker-compose.prod.yml up -d --no-deps --no-build --pull never --wait frontend`.


Fecha de preparación y despliegue: **2026-09-15**.

Esta guía documenta la arquitectura acordada para alojar inicialmente tres sistemas en un solo VPS:

- Ferretería Unión.
- Saavedra Colors.
- OPEXCC.

## 1. Datos del servidor

| Dato | Valor |
|---|---|
| Distribución | Debian GNU/Linux 13 (trixie) |
| Arquitectura | `x86_64` / `linux/amd64` |
| Usuario SSH | `oscar` |
| Dominio de Ferretería | `ferreteriaunion.duckdns.org` |
| Correo ACME | `ferreteriaunionweb@gmail.com` |
| Proxy público | Caddy `2.11.4-alpine` |
| Docker | Docker Engine con Compose v2 |
| Huella SSH ED25519 verificada | `SHA256:FmJcx/LbCPW9YNaO4fE3jGjVnfrRYavEM72Q7l+UoGA` |

## 2. Arquitectura general

Caddy es el único servicio que publica puertos en el VPS. Decide a qué aplicación enviar cada solicitud según el dominio.

```text
Internet
   │
   ├── HTTP 80
   └── HTTPS 443
          │
       Caddy central
          │
          ├── ferreteria_union_frontend:80
          ├── ferreteria_union_backend:8000
          ├── saavedracolors_frontend:80
          ├── saavedracolors_backend:8000
          ├── opexcc_frontend:80
          └── opexcc_backend:8000
```

Cada aplicación mantiene una red privada para backend, PostgreSQL y workers. Los frontend y backend que Caddy necesita alcanzar también se conectan a la red externa compartida `proxy_publica`.

PostgreSQL nunca debe conectarse a `proxy_publica`.

## 3. Contrato de puertos

Los puertos internos pueden repetirse porque cada contenedor tiene una dirección IP y un alias Docker diferentes.

| Servicio | Puerto interno | Publicado en el VPS |
|---|---:|---|
| Frontend de cada sistema | `80` | No |
| Backend de cada sistema | `8000` | No |
| PostgreSQL de cada sistema | `5432` | No |
| Caddy HTTP | `80/tcp` | Sí |
| Caddy HTTPS | `443/tcp` y `443/udp` | Sí |

En frontend, backend y PostgreSQL se puede utilizar `expose` para documentar los puertos, pero no debe utilizarse `ports`.

Ejemplo correcto:

```yaml
backend:
  expose:
    - "8000"
```

Ejemplo incorrecto:

```yaml
backend:
  ports:
    - "8000:8000"
```

Los alias reservados son:

| Sistema | Frontend | Backend |
|---|---|---|
| Ferretería Unión | `ferreteria_union_frontend` | `ferreteria_union_backend` |
| Saavedra Colors | `saavedracolors_frontend` | `saavedracolors_backend` |
| OPEXCC | `opexcc_frontend` | `opexcc_backend` |

## 4. Estructura del VPS

```text
/srv/
├── proxy/
├── ferreteria-union/
│   └── data/
│       ├── backups/
│       ├── manual-backups/
│       ├── uploads/
│       └── configs/
├── saavedracolors/
│   └── data/
│       ├── backups/
│       ├── manual-backups/
│       ├── uploads/
│       └── configs/
└── opexcc/
    └── data/
        ├── backups/
        ├── manual-backups/
        ├── uploads/
        └── configs/
```

PostgreSQL utiliza volúmenes Docker independientes. No se copia su directorio vivo como backup; las copias válidas de la base de datos se generan con `pg_dump`.

La estructura se crea desde el paquete del proxy:

```bash
chmod +x preparar-estructura-vps.sh
./preparar-estructura-vps.sh
```

## 5. Firewall

Reglas necesarias:

```bash
sudo ufw allow 80/tcp comment 'Caddy HTTP'
sudo ufw allow 443/tcp comment 'Caddy HTTPS'
sudo ufw allow 443/udp comment 'Caddy HTTP3'
sudo ufw status
```

SSH debe continuar permitido. No se deben abrir `5432`, `8000` ni puertos de frontend adicionales.

## 6. Paquetes de entrega

### Proxy central

Archivo:

```text
entrega-vps-proxy-central.zip
```

SHA-256 correspondiente a esta entrega:

```text
724d51ce94265b05b879023f3355905783b056aa04a71b05b866849734d2e066
```

### Ferretería Unión

Archivo:

```text
entrega-vps-produccion.zip
```

SHA-256 correspondiente a esta entrega:

```text
2503656c9d4193c9345311835ccebc06fd71d70a4675f16533a7158b34d9d02c
```

Cuando se genere una entrega nueva, estas sumas cambiarán y se deben consultar en los archivos `.sha256` nuevos.

## 7. Transferencia al VPS

Los comandos de transferencia se ejecutan desde la computadora local, donde el prompt es parecido a:

```text
oscar@oscar:~$
```

No se deben ejecutar desde el VPS, cuyo prompt es parecido a:

```text
oscar@v2202609418742520609:~$
```

Para conexiones inestables se recomienda `rsync`, porque puede reanudar la transferencia:

```bash
cd /home/oscar/Escritorio/ferreteriaunion
rsync -avP ./entrega-vps-proxy-central.zip oscar@ferreteriaunion.duckdns.org:/home/oscar/
rsync -avP ./entrega-vps-produccion.zip oscar@ferreteriaunion.duckdns.org:/home/oscar/
```

El espacio antes de `oscar@` es obligatorio. Nunca colocar el destino SSH en una línea separada. Un comando incompleto como este puede copiar el ZIP encima del archivo `.sha256` local:

```bash
# No ejecutar
scp entrega-vps-produccion.zip entrega-vps-produccion.zip.sha256
```

Si el checksum fue sobrescrito, se puede verificar directamente el ZIP en el VPS con:

```bash
sha256sum entrega-vps-produccion.zip
```

Después de comparar visualmente la suma esperada, se reconstruye el archivo:

```bash
sha256sum entrega-vps-produccion.zip > entrega-vps-produccion.zip.sha256
sha256sum -c entrega-vps-produccion.zip.sha256
```

## 8. Instalación del proxy central

Primero verificar el paquete:

```bash
cd ~
sha256sum entrega-vps-proxy-central.zip
unzip -t entrega-vps-proxy-central.zip | tail -1
```

Si `unzip` no está instalado:

```bash
sudo apt update
sudo apt install -y unzip
```

Extraer, preparar `/srv` y copiar el proxy:

```bash
cd ~
unzip -q entrega-vps-proxy-central.zip
cd entrega-vps-proxy-central
chmod +x *.sh
./preparar-estructura-vps.sh
cp -a . /srv/proxy/
```

Configurar e instalar:

```bash
cd /srv/proxy
./configurar.sh
cat .env
./instalar.sh
```

La configuración pública esperada es:

```dotenv
ACME_EMAIL=ferreteriaunionweb@gmail.com
FERRETERIA_DOMAIN=ferreteriaunion.duckdns.org
HTTP_PORT=80
HTTPS_PORT=443
```

El proxy crea la red externa `proxy_publica`. Debe instalarse antes que las aplicaciones.

Ferretería está activa en:

```text
/srv/proxy/sites-enabled/ferreteriaunion.caddy
```

Las plantillas inactivas de los otros sistemas están en:

```text
/srv/proxy/sites-available/saavedracolors.caddy.example
/srv/proxy/sites-available/opexcc.caddy.example
```

No se deben activar hasta conocer sus dominios, rutas backend, WebSocket, archivos y callbacks.

## 9. Instalación de Ferretería Unión

Verificar el paquete:

```bash
cd ~
sha256sum entrega-vps-produccion.zip
unzip -t entrega-vps-produccion.zip | tail -1
```

Extraer y copiar:

```bash
cd ~
unzip -q entrega-vps-produccion.zip
cp -a ~/entrega-vps-produccion/. /srv/ferreteria-union/
cd /srv/ferreteria-union
chmod +x *.sh
```

Generar las credenciales de producción:

```bash
./configurar.sh ferreteriaunion.duckdns.org ferreteriaunionweb@gmail.com
```

El script genera contraseñas y claves aleatorias. Se debe guardar de inmediato la contraseña inicial de `superadmin`. Nunca se debe compartir por chat ni publicar el contenido de `.env`.

Verificar permisos y valores públicos:

```bash
stat -c '%a %n' .env
grep -E '^(APP_VERSION|DOMAIN|ALLOWED_ORIGINS)=' .env
```

El archivo `.env` debe tener permiso `600`.

Instalar:

```bash
./instalar.sh
```

El instalador:

1. Verifica el archivo de imágenes.
2. Carga las imágenes Docker.
3. Inicia PostgreSQL.
4. Ejecuta las migraciones Alembic.
5. Crea o verifica `superadmin`.
6. Inicia backend, frontend y `backup-worker`.
7. Comprueba el endpoint `/health`.
8. Activa el respaldo automático diario (22:00 hora Bolivia) apuntando a `/host-backups`, iniciando sesión como `superadmin` contra la propia API.

## 10. Validación posterior

Estado de la aplicación:

```bash
cd /srv/ferreteria-union
./estado.sh
```

Se espera:

- Backend `healthy`.
- Frontend `healthy`.
- PostgreSQL `healthy`.
- `backup-worker` activo.
- Respuesta `{"status":"ok"}`.
- Migración Alembic en `head`.
- Superadmin > Backups muestra `Activo diariamente: Sí` y directorio `/host-backups` (lo activó `instalar.sh`).

Prueba HTTPS del backend:

```bash
curl -fsS https://ferreteriaunion.duckdns.org/health
```

Prueba HTTPS del frontend:

```bash
curl -sSI https://ferreteriaunion.duckdns.org/ | head -5
```

Se espera `HTTP/2 200`.

Verificación de puertos públicos:

```bash
sudo ss -ltnp | grep -E ':(80|443|5432|8000)\b'
```

Sólo deben aparecer listeners en `80` y `443`. En `docker compose ps`, valores como `8000/tcp`, `5432/tcp` o `80/tcp` sin una flecha son puertos internos y no están publicados.

## 11. Backups

`instalar.sh` ya activó el respaldo automático diario apuntando a `/host-backups` (el bind-mount `data/backups`). Confirmarlo en Superadmin > Backups: `Activo diariamente` en `Sí`, directorio `/host-backups`, hora `22:00`. Si algo falló durante la instalación, se puede activar a mano desde esa misma pantalla.

Lo que sigue siendo manual es Google Drive: requiere correr `rclone authorize "drive"` en tu propia computadora (no en el VPS), así que ningún script lo hace por vos. Desde Superadmin > Backups, pegar el token en la tarjeta "Google Drive", pulsar "Autorizar", guardar el remote/carpeta y activar "Subir backups automáticos" (ver `backend_pos/docs/backup_google_drive.md` para el detalle). Sin este paso, el respaldo cifrado sólo existe dentro del mismo VPS.

Crear un backup manual (sin cifrar, para copiar a mano fuera del VPS antes de una actualización):

```bash
cd /srv/ferreteria-union
./backup-manual.sh
```

El backup produce:

- Dump PostgreSQL en formato personalizado.
- Archivo TAR de imágenes de productos.
- Manifiesto SHA-256.

Listar los resultados:

```bash
find data/manual-backups -maxdepth 1 -type f -printf '%f  %s bytes\n'
```

Verificar el manifiesto desde la carpeta del backup:

```bash
cd /srv/ferreteria-union/data/manual-backups
sha256sum -c ferreteria_union_FECHA_UTC.sha256
```

Los archivos de base de datos e imágenes deben responder `OK`.

Un backup que sólo existe dentro del mismo VPS no protege frente a pérdida total del servidor. Se debe conservar al menos una copia externa y posteriormente configurar el respaldo cifrado en Google Drive.

La variable `BACKUP_ENCRYPTION_KEY` del `.env` es imprescindible para restaurar backups cifrados. Debe conservarse fuera del VPS de manera segura.

## 12. Operación diaria

Estado:

```bash
cd /srv/ferreteria-union
./estado.sh
```

Logs del backend:

```bash
./logs.sh backend
```

Logs del trabajador de backups:

```bash
./logs.sh backup-worker
```

Estado del proxy:

```bash
cd /srv/proxy
./estado.sh
```

Reiniciar únicamente el backend:

```bash
cd /srv/ferreteria-union
docker compose --env-file .env -f docker-compose.prod.yml restart backend
```

## 13. Actualizaciones

Antes de una actualización:

```bash
cd /srv/ferreteria-union
./backup-manual.sh
```

Copiar los archivos de la nueva entrega sin reemplazar ni publicar `.env` ni borrar `data`. Después ejecutar:

```bash
./actualizar.sh
```

El script verifica imágenes, realiza un backup, actualiza la versión, aplica migraciones y comprueba `/health`.

La actualización `2026-09-15.1` marca al `superadmin` existente para cambio obligatorio. En el siguiente ingreso se utiliza la contraseña actual y el sistema exige definir una nueva antes de habilitar cualquier otra pantalla. La migración no reemplaza ni revela la contraseña vigente.

Nunca ejecutar:

```bash
docker compose down -v
```

La opción `-v` elimina volúmenes persistentes y puede borrar la base de datos, imágenes o certificados.

## 14. Incorporación de Saavedra Colors y OPEXCC

Cada nuevo sistema debe cumplir:

- Compose con nombre único.
- Red privada propia.
- Volumen PostgreSQL propio.
- Frontend interno en `80`.
- Backend interno en `8000`.
- PostgreSQL interno en `5432`.
- Ninguna publicación `ports`.
- Alias únicos en `proxy_publica`.
- CORS restringido a su dominio HTTPS.
- Health checks.
- Migraciones y backup manual probados.
- Logs rotados.
- Producción sin debug ni credenciales predeterminadas.

Antes de activar un sitio nuevo en Caddy se deben documentar:

- Dominio.
- Alias y puerto de frontend.
- Alias y puerto de backend.
- Rutas REST.
- Rutas WebSocket.
- Archivos estáticos o subidos.
- Callbacks OAuth.
- Endpoint de salud.

Después de agregar un archivo a `sites-enabled`, validar Caddy antes de recrearlo:

```bash
cd /srv/proxy
docker compose --env-file .env -f docker-compose.yml run --rm --no-deps caddy caddy validate --config /etc/caddy/Caddyfile
./actualizar.sh
```

## 15. Checklist antes de uso real

- Ingresar con `superadmin`.
- Crear el usuario administrador habitual.
- Reservar `superadmin` para emergencias.
- Probar una venta completa.
- Probar apertura y cierre de caja.
- Probar impresión.
- Probar inventario.
- Probar cámara, QR y código de barras desde HTTPS.
- Confirmar carga y visualización de imágenes.
- Probar corrección, devolución y anulación según las reglas de caja.
- Confirmar un backup manual recuperable.
- Confirmar que el backup automático diario está activo (lo hace `instalar.sh`; verificar en Superadmin > Backups).
- Autorizar Google Drive (rclone) desde Superadmin > Backups (paso manual, es la única copia fuera del VPS).
- Guardar una copia segura de `.env` y `BACKUP_ENCRYPTION_KEY` fuera del VPS.

## 16. Alta de una cuenta administrativa y su dueño

Superadmin administra las empresas del sistema, pero no debe gestionar diariamente a todos sus empleados. El flujo correcto es:

```text
Superadmin
   └── crea Cuenta administrativa
          └── crea Administrador dueño
                 └── el dueño crea administradores, vendedores y empleados
```

Desde **Superadmin → Administradores**, una cuenta nueva se crea junto con:

- Nombre completo del administrador dueño.
- Nombre de usuario.
- Correo.
- Teléfono opcional.
- Rol `admin` y marca protegida de dueño.
- Contraseña temporal de un solo uso.
- Cambio obligatorio de contraseña en el primer ingreso.

La cuenta y el dueño se guardan en una sola transacción. Si el usuario o correo están duplicados, tampoco queda una cuenta empresarial vacía.

Para cuentas anteriores sin dueño, la tabla muestra **Sin dueño** y ofrece **Crear dueño**. Una cuenta admite como máximo un dueño; esta regla está protegida tanto en la aplicación como mediante un índice único de PostgreSQL.

El dueño no puede ser eliminado, desactivado ni degradado de rol. Superadmin puede utilizar **Recuperar acceso** para generar una contraseña temporal nueva, lo que vuelve a exigir cambio de contraseña en el próximo ingreso.

La contraseña generada por el instalador para `superadmin` también es una credencial temporal. En el primer ingreso se redirige obligatoriamente a `/cambiar-password` y los guards impiden navegar al resto del sistema hasta completar el cambio.

## 17. Catálogo común y proveedores múltiples

Desde la revisión `2026-09-16`, cada producto del catálogo común puede indicar un **proveedor referencial**. Es un texto global para búsqueda y revisión: no crea proveedores dentro de una cuenta ni comparte precios o condiciones comerciales privadas.

En el producto específico de cada empresa se pueden seleccionar varios proveedores y marcar exactamente uno como **principal**. El principal continúa alimentando sugerencias de pedido y compatibilidad con reportes anteriores. Cuando una entrada utiliza otro proveedor, el sistema lo agrega como alternativa y conserva al principal.

La migración `g7a8b9c0d1e2` convierte los proveedores históricos en relaciones principales. Las claves foráneas compuestas impiden asignar a un producto un proveedor perteneciente a otra cuenta administrativa.

Para cargar catálogos completos de proveedores:

- Importar al catálogo común con estado `pendiente` mientras los datos no estén revisados.
- Completar `proveedor_referencial` con el proveedor habitual.
- Cambiar a `verificado` después de revisar código, nombre, marca, clasificación y código de barras.
- Usar `inactivo` solamente para discontinuados, errores o duplicados que no deben ofrecerse para vinculación.
- Crear o activar el producto local únicamente cuando la empresa vaya a comprarlo o comercializarlo.

### Categorías por nombre en las plantillas

Desde la revisión `2026-09-17`, la plantilla de categorías globales exige únicamente `nombre`. Para crear una subcategoría se escribe el nombre de la principal en `categoria_padre`. El código estable sigue existiendo, pero es opcional, lo genera el sistema y queda oculto para no trasladar una responsabilidad técnica al usuario.

La plantilla del catálogo común clasifica productos mediante `categoria` y `subcategoria` por nombre. Tolera diferencias de mayúsculas, espacios y acentos. Una celda vacía conserva la clasificación al actualizar; `BORRAR` en `categoria` la elimina. El importador continúa aceptando las columnas antiguas `categoria_global_codigo` y `subcategoria_global_codigo`.

## 18. Reinicio total de datos del VPS

La revisión `2026-09-17.1` incorpora un procedimiento excepcional para descartar todos los datos operativos incorrectos del VPS y comenzar con una base limpia. Este procedimiento no se ejecuta durante una actualización normal.

```bash
cd /srv/ferreteria-union
./actualizar-y-reiniciar-base.sh REINICIAR-FERRETERIA-UNION
```

El script crea primero un backup recuperable de PostgreSQL e imágenes en `data/manual-backups`, carga la versión nueva, detiene temporalmente la aplicación, recrea el esquema, ejecuta migraciones y seed, verifica que no existan productos, catálogos ni ventas y vuelve a iniciar los servicios.

Se conservan `.env`, las claves criptográficas, los backups anteriores y los volúmenes Docker. Se eliminan los datos dentro de PostgreSQL y los archivos operativos de productos. Quedan creados nuevamente la cuenta, sucursal, almacén, roles, permisos y `superadmin`. La integración con Google Drive debe autorizarse otra vez desde la interfaz.

No uses este script para actualizaciones habituales ni ejecutes `docker compose down -v`.

## 19. Estado confirmado del despliegue inicial

Al finalizar el despliegue del 2026-09-15 se confirmó:

- Caddy saludable y HTTPS válido.
- Frontend accesible mediante `https://ferreteriaunion.duckdns.org`.
- Backend saludable mediante `/health`.
- PostgreSQL saludable y no publicado.
- Frontend y backend sin puertos publicados directamente.
- Migraciones en `e4f5a6b7c8d9 (head)`.
- `backup-worker` activo.
- Backup manual creado y verificado con SHA-256.
- Únicamente `80` y `443` escuchando públicamente.
- Inicio de sesión de `superadmin` visible y funcional.
