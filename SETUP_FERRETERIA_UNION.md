# Setup Ferreteria Union

## Arquitectura

- Frontend: Angular en `frontend_pos/`, servido en Docker con Nginx.
- Backend: FastAPI en `backend_pos/`, servido con Uvicorn.
- Base de datos: PostgreSQL 17 en servicio Docker `db`.
- Migraciones: Alembic en `backend_pos/alembic/`.

## Puertos

- Frontend HTTPS: `https://localhost:4300` -> contenedor `443`.
- Backend: `http://127.0.0.1:9000` -> contenedor `8000`.

PostgreSQL y pgAdmin no publican puertos host por defecto para evitar choques con otros proyectos.

Convención local del proyecto:

- `4300`: frontend HTTPS, usado por `ng serve --ssl` o por el frontend Docker, no ambos a la vez.
- `9000`: backend en host.
- `8000`: backend interno del contenedor y red Docker; no usarlo como URL frontend en host.

## Docker

El Compose declara `name: ferreteria-union`. Tambien se recomienda usar siempre `-p ferreteria-union`.

### Levantar

```bash
docker compose -p ferreteria-union up -d
```

Si estas desarrollando con `yarn start` en `frontend_pos`, levanta solo backend y base de datos para evitar choque en `4300`:

```bash
docker compose -p ferreteria-union up -d db backend
```

Para usar el frontend Docker en `4300`, primero detén cualquier `ng serve` que esté ocupando ese puerto.

### Levantar Reconstruyendo

```bash
docker compose -p ferreteria-union up -d --build
```

### Estado

```bash
docker compose -p ferreteria-union ps
```

### Logs

```bash
docker compose -p ferreteria-union logs -f
```

### Detener

```bash
docker compose -p ferreteria-union down
```

No usar `down -v` como operacion normal: `-v` elimina los volumenes persistentes, incluida la base de datos.

## Recursos Docker

- Project name: `ferreteria-union`.
- Servicios por defecto: `frontend`, `backend`, `db`. `pgadmin` queda en perfil opcional `tools`.
- Red: `ferreteria-union_ferreteria_union_network`.
- Volumen PostgreSQL: `ferreteria-union_ferreteria_union_postgres_data`.
- Otros volumenes: `ferreteria-union_ferreteria_union_product_images`, `ferreteria-union_ferreteria_union_backups`.

## Base De Datos

- DB: `ferreteria_union`.
- Usuario: `ferreteria_union_app`.
- Host interno Docker: `db`.
- Puerto interno: `5432`.
- Puerto host: no publicado por defecto.
- `DATABASE_URL` en Docker: `postgresql://ferreteria_union_app:<password>@db:5432/ferreteria_union`.
- `DATABASE_URL` local: solo aplica si expones PostgreSQL manualmente.

Las credenciales reales deben estar solo en `.env`, que esta excluido de Git. Usar `.env.example` como plantilla sin secretos reales.

## Migraciones

Ejecutar migraciones dentro del backend Docker:

```bash
docker compose -p ferreteria-union exec backend alembic upgrade head
```

Seed minimo de desarrollo:

```bash
docker compose -p ferreteria-union exec backend python -m app.core.seed
```

El seed crea permisos, roles, sucursal principal y usuario admin de desarrollo. No copia datos reales de Saavedra Colors.

## Desarrollo Frontend

Instalar dependencias con Yarn, respetando el lockfile:

```bash
cd frontend_pos
yarn install --frozen-lockfile
```

Ejecutar Angular en desarrollo:

```bash
cd frontend_pos
yarn start
```

El proxy de desarrollo esta en `frontend_pos/proxy.conf.json` y apunta a `http://localhost:9000`.

Compilar Angular:

```bash
cd frontend_pos
yarn build
```

## Desarrollo Backend

Crear entorno virtual local:

```bash
cd backend_pos
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

Ejecutar FastAPI localmente usando `.env`:

```bash
cd backend_pos
.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 9000
```

Para desarrollo local fuera de Docker, expone PostgreSQL manualmente solo si lo necesitas.

## CORS Y API

- CORS permitido por defecto: `https://localhost:4300`, `https://127.0.0.1:4300`.
- En Docker/Nginx, el frontend usa rutas relativas y Nginx proxyea al servicio interno `backend:8000`.
- En `ng serve`, `proxy.conf.json` proxyea al backend host `http://localhost:9000`.

No mezclar URLs:

- Navegador: `https://localhost:4300`.
- API desde navegador/dev proxy: rutas relativas (`/auth`, `/inventory`, etc.) hacia `http://localhost:9000`.
- API dentro de Docker/Nginx: `http://backend:8000`.
- Base de datos dentro Docker: `db:5432`.

## Verificacion Rapida

```bash
curl http://127.0.0.1:9000/
curl -I http://127.0.0.1:9000/docs
curl -k -I https://localhost:4300/
docker compose -p ferreteria-union exec db psql -U ferreteria_union_app -d ferreteria_union -c 'select current_database(), current_user;'
```
