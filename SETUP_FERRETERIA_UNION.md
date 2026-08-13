# Setup Ferreteria Union

## Arquitectura

- Frontend: Angular en `frontend_pos/`, servido en Docker con Nginx.
- Backend: FastAPI en `backend_pos/`, servido con Uvicorn.
- Base de datos: PostgreSQL 17 en servicio Docker `db`.
- Migraciones: Alembic en `backend_pos/alembic/`.

## Puertos

- Frontend: `http://localhost:4300` -> contenedor `80`.
- Backend: `http://localhost:8100` -> contenedor `8000`.
- FastAPI docs: `http://localhost:8100/docs`.
- PostgreSQL: `127.0.0.1:5434` -> contenedor `5432`.
- pgAdmin: `http://127.0.0.1:5051` -> contenedor `80`.

Se usa `5434` para PostgreSQL porque `5433` ya estaba ocupado por el proyecto heredado activo.

## Docker

El Compose declara `name: ferreteria-union`. Tambien se recomienda usar siempre `-p ferreteria-union`.

### Levantar

```bash
docker compose -p ferreteria-union up -d
```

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
- Servicios: `frontend`, `backend`, `db`, `pgadmin`.
- Red: `ferreteria-union_ferreteria_union_network`.
- Volumen PostgreSQL: `ferreteria-union_ferreteria_union_postgres_data`.
- Otros volumenes: `ferreteria-union_ferreteria_union_product_images`, `ferreteria-union_ferreteria_union_backups`.

## Base De Datos

- DB: `ferreteria_union`.
- Usuario: `ferreteria_union_app`.
- Host interno Docker: `db`.
- Puerto interno: `5432`.
- Puerto host: `5434`.
- `DATABASE_URL` en Docker: `postgresql://ferreteria_union_app:<password>@db:5432/ferreteria_union`.
- `DATABASE_URL` local: `postgresql://ferreteria_union_app:<password>@localhost:5434/ferreteria_union`.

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
yarn start --port 4300
```

El proxy de desarrollo esta en `frontend_pos/proxy.conf.json` y apunta a `http://localhost:8100`.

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
.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8100
```

Para desarrollo local, PostgreSQL puede seguir ejecutandose en Docker con el puerto host `5434`.

## CORS Y API

- CORS permitido por defecto: `http://localhost:4300`, `http://127.0.0.1:4300`.
- En Docker/Nginx, el frontend usa rutas relativas y Nginx proxyea al servicio interno `backend:8000`.
- En `ng serve`, `proxy.conf.json` proxyea al backend host `http://localhost:8100`.

## Verificacion Rapida

```bash
curl http://localhost:8100/
curl -I http://localhost:8100/docs
curl -I http://localhost:4300/
docker compose -p ferreteria-union exec db psql -U ferreteria_union_app -d ferreteria_union -c 'select current_database(), current_user;'
```
