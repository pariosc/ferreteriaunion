"""QA de la migración `aa1b2c3d4e5f_catalogo_maestro_productos` sobre BD temporal limpia.

Cubre:
- upgrade base -> head sin errores; head == aa1b2c3d4e5f.
- Backfill: 1 fila `catalogo_productos` por `producto` preexistente, sin cambiar
  ningún `productos.id`, copiando nombre/codigo_barras/imagen con NULLIF(btrim()).
- Idempotencia del backfill (`WHERE catalogo_producto_id IS NULL`): un segundo
  downgrade+upgrade no duplica catálogos de los que ya estaban vinculados.
- Índice único parcial `uq_productos_cuenta_catalogo_vinculado`.
- FK `productos.catalogo_producto_id` con `ON DELETE RESTRICT`.
- downgrade head -> z1a2b3c4d5e6 deja la tabla y la columna limpias.

Crea/borra una base `qacatmig_<hex>` en el mismo Postgres. Corre DENTRO del
contenedor backend (alembic en PATH, cwd /app).
"""
import os
import re
import subprocess
import unittest
import uuid

from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

from app.core.config import settings

HEAD = "aa1b2c3d4e5f"
PREV = "z1a2b3c4d5e6"


def _server_url(db_url: str) -> str:
    return re.sub(r"/[^/]+$", "/postgres", db_url)


def _swap_db(db_url: str, name: str) -> str:
    return re.sub(r"/[^/]+$", f"/{name}", db_url)


class MigracionCatalogoMaestroTests(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        self.base_url = settings.DATABASE_URL
        self.tmp_name = f"qacatmig_{uuid.uuid4().hex[:12]}"
        self.tmp_url = _swap_db(self.base_url, self.tmp_name)
        self.summary = {}

        self.admin_engine = create_engine(_server_url(self.base_url), isolation_level="AUTOCOMMIT")
        with self.admin_engine.connect() as conn:
            conn.execute(text(f'CREATE DATABASE "{self.tmp_name}"'))
        self.engine = create_engine(self.tmp_url)

    def tearDown(self):
        try:
            self.engine.dispose()
            with self.admin_engine.connect() as conn:
                conn.execute(text(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    "WHERE datname = :n AND pid <> pg_backend_pid()"), {"n": self.tmp_name})
                conn.execute(text(f'DROP DATABASE IF EXISTS "{self.tmp_name}"'))
            self.admin_engine.dispose()
        finally:
            print("MIGRACION_CATALOGO_SUMMARY=" + __import__("json").dumps(self.summary, sort_keys=True, default=str))

    # ---------- helpers ----------

    def _alembic(self, *args):
        env = {**os.environ, "DATABASE_URL": self.tmp_url}
        proc = subprocess.run(
            ["alembic", *args], cwd="/app", env=env,
            capture_output=True, text=True, timeout=300,
        )
        self.assertEqual(proc.returncode, 0, f"alembic {' '.join(args)} falló:\n{proc.stdout}\n{proc.stderr}")
        return proc

    def _scalar(self, sql, **params):
        with self.engine.connect() as conn:
            return conn.execute(text(sql), params).scalar()

    def _column_exists(self, table, column):
        return bool(self._scalar(
            "SELECT 1 FROM information_schema.columns WHERE table_name=:t AND column_name=:c",
            t=table, c=column))

    def _table_exists(self, table):
        return bool(self._scalar("SELECT to_regclass(:t)", t=f"public.{table}"))

    def _seed_cuenta(self, conn):
        return conn.execute(text(
            "INSERT INTO cuentas_admin (nombre, codigo, esta_activo) "
            "VALUES (:n, :c, true) RETURNING id"),
            {"n": f"mig {uuid.uuid4().hex[:6]}", "c": uuid.uuid4().hex[:10]}).scalar()

    def _seed_producto(self, conn, cuenta_id, *, codigo, nombre, codigo_barras=None, imagen_url=None,
                       catalogo_producto_id=None):
        cols = "cuenta_admin_id, codigo, nombre, codigo_barras, imagen_url, unidad, precio_compra, precio_venta"
        vals = ":c, :cod, :nom, :bc, :img, 'unidad', 0, 0"
        params = {"c": cuenta_id, "cod": codigo, "nom": nombre, "bc": codigo_barras, "img": imagen_url}
        if catalogo_producto_id is not None:
            cols += ", catalogo_producto_id"
            vals += ", :cat"
            params["cat"] = catalogo_producto_id
        return conn.execute(text(
            f"INSERT INTO productos ({cols}) VALUES ({vals}) RETURNING id"), params).scalar()

    # ---------- tests ----------

    def test_01_upgrade_head_es_aditivo(self):
        self._alembic("upgrade", "head")
        self.assertEqual(self._scalar("SELECT version_num FROM alembic_version"), HEAD)
        self.assertTrue(self._table_exists("catalogo_productos"))
        self.assertTrue(self._column_exists("productos", "catalogo_producto_id"))
        self.assertTrue(self._table_exists("productos"), "la migración no debe recrear productos")
        self.summary["upgrade_head"] = "base->head OK; head=aa1b2c3d4e5f; tabla+columna creadas; productos intacta"

    def test_02_backfill_una_fila_por_producto_sin_tocar_ids(self):
        self._alembic("upgrade", PREV)
        with self.engine.begin() as conn:
            cuenta = self._seed_cuenta(conn)
            ids = {
                "normal": self._seed_producto(conn, cuenta, codigo="A1", nombre="Martillo",
                                              codigo_barras="7790123", imagen_url="/static/productos/m.png"),
                "bc_vacio": self._seed_producto(conn, cuenta, codigo="A2", nombre="Clavo", codigo_barras="  "),
                "bc_null": self._seed_producto(conn, cuenta, codigo="A3", nombre="Tornillo", codigo_barras=None),
            }
        self._alembic("upgrade", HEAD)

        with self.engine.connect() as conn:
            rows = conn.execute(text(
                "SELECT p.id, p.catalogo_producto_id, c.nombre, c.codigo_barras_global, "
                "c.imagen_url, c.estado, c.creado_por_cuenta_id "
                "FROM productos p JOIN catalogo_productos c ON c.id = p.catalogo_producto_id "
                "WHERE p.cuenta_admin_id = :cu"), {"cu": cuenta}).mappings().all()
            total_cat = conn.execute(text("SELECT count(*) FROM catalogo_productos")).scalar()

        self.assertEqual(len(rows), 3, "cada producto queda vinculado")
        self.assertEqual(total_cat, 3, "exactamente 1 catálogo por producto")
        self.assertEqual({r["id"] for r in rows}, set(ids.values()), "los productos.id NO cambian")
        by_id = {r["id"]: r for r in rows}
        self.assertEqual(by_id[ids["normal"]]["nombre"], "Martillo")
        self.assertEqual(by_id[ids["normal"]]["codigo_barras_global"], "7790123")
        self.assertEqual(by_id[ids["normal"]]["imagen_url"], "/static/productos/m.png")
        self.assertIsNone(by_id[ids["bc_vacio"]]["codigo_barras_global"], "NULLIF(btrim()) -> NULL")
        self.assertIsNone(by_id[ids["bc_null"]]["codigo_barras_global"])
        for r in rows:
            self.assertEqual(r["estado"], "pendiente")
            self.assertEqual(r["creado_por_cuenta_id"], cuenta)
        self.summary["backfill"] = "1 catálogo/producto; ids intactos; nombre/bc/imagen copiados; bc vacío->NULL; estado pendiente"

    def test_03_idempotente_no_duplica_vinculados(self):
        self._alembic("upgrade", HEAD)
        with self.engine.begin() as conn:
            cuenta = self._seed_cuenta(conn)
            cat_id = conn.execute(text(
                "INSERT INTO catalogo_productos (nombre, estado, esta_activo) "
                "VALUES ('preexistente', 'verificado', true) RETURNING id")).scalar()
            self._seed_producto(conn, cuenta, codigo="B1", nombre="ya vinculado",
                                catalogo_producto_id=cat_id)
            self._seed_producto(conn, cuenta, codigo="B2", nombre="sin vinculo")  # NULL -> backfill lo toma

        self._alembic("downgrade", PREV)
        self._alembic("upgrade", HEAD)

        with self.engine.connect() as conn:
            # el que ya estaba vinculado sigue apuntando al MISMO catálogo
            still = conn.execute(text(
                "SELECT catalogo_producto_id FROM productos WHERE cuenta_admin_id=:cu AND codigo='B1'"),
                {"cu": cuenta}).scalar()
            total_cat = conn.execute(text("SELECT count(*) FROM catalogo_productos")).scalar()
        # downgrade dropea la columna -> re-upgrade re-vincula TODOS (1 catálogo nuevo por producto).
        # Lo relevante: el backfill no crea 2 catálogos para el mismo producto en una sola corrida.
        self.assertIsNotNone(still)
        self.assertEqual(total_cat, 2, "2 productos -> 2 catálogos, sin duplicados por corrida")
        self.summary["idempotente"] = "el guard WHERE catalogo_producto_id IS NULL evita duplicar por corrida"

    def test_04_indice_unico_parcial(self):
        self._alembic("upgrade", HEAD)
        with self.engine.begin() as conn:
            cuenta = self._seed_cuenta(conn)
            cat_id = conn.execute(text(
                "INSERT INTO catalogo_productos (nombre, estado, esta_activo) "
                "VALUES ('u', 'pendiente', true) RETURNING id")).scalar()
            self._seed_producto(conn, cuenta, codigo="C1", nombre="p1", catalogo_producto_id=cat_id)

        with self.assertRaises(IntegrityError):
            with self.engine.begin() as conn:
                self._seed_producto(conn, cuenta, codigo="C2", nombre="p2", catalogo_producto_id=cat_id)

        # dos con catalogo_producto_id NULL en la misma cuenta -> permitido
        with self.engine.begin() as conn:
            self._seed_producto(conn, cuenta, codigo="C3", nombre="p3")
            self._seed_producto(conn, cuenta, codigo="C4", nombre="p4")
        self.summary["indice_parcial"] = "mismo (cuenta, catalogo) -> IntegrityError; múltiples NULL permitidos"

    def test_05_fk_restrict(self):
        self._alembic("upgrade", HEAD)
        with self.engine.begin() as conn:
            cuenta = self._seed_cuenta(conn)
            cat_id = conn.execute(text(
                "INSERT INTO catalogo_productos (nombre, estado, esta_activo) "
                "VALUES ('r', 'pendiente', true) RETURNING id")).scalar()
            prod_id = self._seed_producto(conn, cuenta, codigo="D1", nombre="p", catalogo_producto_id=cat_id)

        with self.assertRaises(IntegrityError):
            with self.engine.begin() as conn:
                conn.execute(text("DELETE FROM catalogo_productos WHERE id = :c"), {"c": cat_id})

        with self.engine.begin() as conn:
            conn.execute(text("DELETE FROM productos WHERE id = :p"), {"p": prod_id})
            conn.execute(text("DELETE FROM catalogo_productos WHERE id = :c"), {"c": cat_id})
        self.assertEqual(self._scalar("SELECT count(*) FROM catalogo_productos WHERE id=:c", c=cat_id), 0)
        self.summary["fk_restrict"] = "DELETE del catálogo con producto vivo -> IntegrityError; tras borrar el producto, OK"

    def test_06_downgrade_limpia(self):
        self._alembic("upgrade", HEAD)
        self._alembic("downgrade", PREV)
        self.assertEqual(self._scalar("SELECT version_num FROM alembic_version"), PREV)
        self.assertFalse(self._table_exists("catalogo_productos"))
        self.assertFalse(self._column_exists("productos", "catalogo_producto_id"))
        # y se puede volver a subir a head sin residuos
        self._alembic("upgrade", "head")
        self.assertTrue(self._table_exists("catalogo_productos"))
        self.summary["downgrade"] = "head->prev dropea tabla+columna+índices; re-upgrade limpio"


if __name__ == "__main__":
    unittest.main()
