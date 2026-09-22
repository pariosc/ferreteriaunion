"""Concurrencia real con conexiones PostgreSQL independientes y DB temporal.

RUN_CASHIER_CONCURRENCY_TEST=1 .venv/bin/python -m unittest tests.test_cashier_concurrency_db -v

La base qa_cajero_* se crea, migra a head y elimina al terminar. No utiliza
ni modifica las tablas de la base de desarrollo o de producción.
"""

import json
import os
import socket
import subprocess
import sys
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from pathlib import Path
from threading import Barrier
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import NullPool

from app.core.config import settings
from app.core.database import engine as app_engine
from app.core.security import create_access_token
from app.modules.auth.models import CuentaAdmin, Permiso, Rol, Usuario
from app.modules.inventory import models as inv
from app.modules.sales import cashier, crud, models as sales, schemas

@unittest.skipUnless(os.getenv("RUN_CASHIER_CONCURRENCY_TEST") == "1", "Requiere PostgreSQL local y opt-in")
class CashierConcurrencyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if (app_engine.url.host not in {"localhost", "127.0.0.1"}
                or settings.ENVIRONMENT.lower() in {"production", "prod"}):
            raise unittest.SkipTest("La prueba solo puede crear una base temporal en PostgreSQL local de desarrollo")
        cls.database_name = f"qa_cajero_{uuid4().hex[:12]}"
        cls.test_engine = None
        with app_engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
            conn.execute(text(f"CREATE DATABASE {cls.database_name}"))
        try:
            cls.test_engine = create_engine(
                app_engine.url.set(database=cls.database_name), poolclass=NullPool,
                connect_args={"options": "-c timezone=UTC"},
            )
            env = {
                **os.environ,
                "DATABASE_URL": make_url(settings.DATABASE_URL).set(
                    database=cls.database_name,
                ).render_as_string(hide_password=False),
                "ENVIRONMENT": "development",
            }

            def migrar(revision):
                resultado = subprocess.run(
                    [sys.executable, "-m", "alembic", "upgrade", revision],
                    cwd=Path(__file__).resolve().parents[1], env=env,
                    capture_output=True, text=True, timeout=180,
                )
                if resultado.returncode:
                    raise AssertionError(f"Falló la migración {revision} en la base temporal:\n{resultado.stderr[-4000:]}")

            migrar("i9c0d1e2f3a4")
            cls._crear_venta_legacy()
            migrar("head")
            cls.SessionLocal = sessionmaker(bind=cls.test_engine, expire_on_commit=False)
            with cls.SessionLocal.begin() as db:
                for codigo, nombre in (("cajero", "Cajero"), ("caja_cobrar", "Cobrar en caja")):
                    if not db.query(Permiso).filter_by(codigo=codigo).first():
                        db.add(Permiso(codigo=codigo, nombre=nombre))
        except BaseException:
            cls._drop_database()
            raise

    @classmethod
    def _crear_venta_legacy(cls):
        """Datos anteriores al nuevo cajero para probar backfill y permisos."""
        prefix = uuid4().hex[:10]
        with cls.test_engine.begin() as conn:
            def insertar(sql, **params):
                return conn.execute(text(sql), params).scalar_one()

            admin_rol = insertar(
                "INSERT INTO roles (nombre) VALUES ('admin') RETURNING id",
            )
            vendedor_rol = insertar(
                "INSERT INTO roles (nombre) VALUES ('vendedor') RETURNING id",
            )
            cuenta = insertar(
                "INSERT INTO cuentas_admin (nombre, codigo) VALUES (:n, :c) RETURNING id",
                n="QA legado", c=f"QALG_{prefix}",
            )
            sucursal = insertar(
                "INSERT INTO sucursales (nombre, cuenta_admin_id) VALUES (:n, :c) RETURNING id",
                n="QA sucursal legada", c=cuenta,
            )
            almacen = insertar(
                "INSERT INTO almacenes (nombre, cuenta_admin_id, sucursal_id) VALUES (:n, :c, :s) RETURNING id",
                n="QA almacén legado", c=cuenta, s=sucursal,
            )
            vendedor = insertar("""
                INSERT INTO usuarios (nombre_usuario, correo, password_hash, rol_id, cuenta_admin_id, sucursal_id)
                VALUES (:n, :e, 'test', :r, :c, :s) RETURNING id
            """, n=f"qalg_v_{prefix}", e=f"qalg_v_{prefix}@test.local", r=vendedor_rol, c=cuenta, s=sucursal)
            cajero = insertar("""
                INSERT INTO usuarios (nombre_usuario, correo, password_hash, rol_id, cuenta_admin_id, sucursal_id)
                VALUES (:n, :e, 'test', :r, :c, :s) RETURNING id
            """, n=f"qalg_c_{prefix}", e=f"qalg_c_{prefix}@test.local", r=admin_rol, c=cuenta, s=sucursal)
            caja = insertar("""
                INSERT INTO sesiones_caja (usuario_id, sucursal_id, monto_apertura, estado)
                VALUES (:u, :s, 0, 'cerrada') RETURNING id
            """, u=cajero, s=sucursal)
            con_caja = insertar("""
                INSERT INTO ventas (numero_nota, sucursal_id, usuario_id, almacen_id,
                                    sesion_caja_id, total, metodo_pago)
                VALUES (nextval('venta_numero_seq'), :s, :u, :a, :c, 10, 'efectivo') RETURNING id
            """, s=sucursal, u=vendedor, a=almacen, c=caja)
            sin_caja = insertar("""
                INSERT INTO ventas (numero_nota, sucursal_id, usuario_id, almacen_id,
                                    total, metodo_pago)
                VALUES (nextval('venta_numero_seq'), :s, :u, :a, 10, 'efectivo') RETURNING id
            """, s=sucursal, u=vendedor, a=almacen)
            for codigo in ("caja", "caja_abrir", "caja_cerrar"):
                permiso = insertar(
                    "INSERT INTO permisos (codigo, nombre) VALUES (:c, :n) RETURNING id",
                    c=codigo, n=codigo,
                )
                conn.execute(text("INSERT INTO rol_permisos (rol_id, permiso_id) VALUES (:r, :p)"), {
                    "r": vendedor_rol, "p": permiso,
                })
            cls.legacy = {
                "venta_con_caja": con_caja,
                "venta_sin_caja": sin_caja,
                "vendedor": vendedor,
                "cajero": cajero,
            }

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls, "database_name"):
            cls._drop_database()

    @classmethod
    def _drop_database(cls):
        if cls.test_engine is not None:
            cls.test_engine.dispose()
        # El nombre siempre se genera aquí; jamás se acepta un identificador externo.
        with app_engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
            conn.execute(text(f"DROP DATABASE IF EXISTS {cls.database_name}"))

    def _fixture(self, cantidad_primera=Decimal("2"), cantidad_segunda=None):
        prefix = uuid4().hex[:12]
        with self.SessionLocal() as db:
            vendedor_rol = Rol(nombre=f"qa_v_{prefix}")
            cajero_rol = Rol(nombre=f"qa_c_{prefix}")
            cuenta = CuentaAdmin(nombre="QA concurrencia cajero", codigo=f"QA_{prefix}")
            db.add_all([vendedor_rol, cajero_rol, cuenta])
            db.flush()
            cajero_rol.permisos = db.query(Permiso).filter(
                Permiso.codigo.in_(["cajero", "caja_cobrar"])
            ).all()
            sucursal = inv.Sucursal(nombre="QA sucursal", cuenta_admin_id=cuenta.id)
            db.add(sucursal)
            db.flush()
            almacen = inv.Almacen(nombre="QA almacén", cuenta_admin_id=cuenta.id, sucursal_id=sucursal.id)
            db.add(almacen)
            db.flush()
            vendedor = Usuario(
                nombre_usuario=f"qa_v_{prefix}", correo=f"qa_v_{prefix}@test.local",
                password_hash="test", rol_id=vendedor_rol.id,
                cuenta_admin_id=cuenta.id, sucursal_id=sucursal.id,
            )
            cajeros = [
                Usuario(
                    nombre_usuario=f"qa_c{n}_{prefix}", correo=f"qa_c{n}_{prefix}@test.local",
                    password_hash="test", rol_id=cajero_rol.id,
                    cuenta_admin_id=cuenta.id, sucursal_id=sucursal.id,
                )
                for n in (1, 2)
            ]
            producto = inv.Producto(
                codigo=f"QA_{prefix}", nombre="Producto concurrente",
                cuenta_admin_id=cuenta.id, precio_compra=Decimal("4"),
                precio_venta=Decimal("10"), controlar_stock=True,
            )
            db.add_all([vendedor, *cajeros, producto])
            db.flush()
            presentacion = inv.ProductoPresentacion(
                cuenta_admin_id=cuenta.id, producto_id=producto.id,
                nombre="Unidad", factor_unidad_base=Decimal("1"), es_base=True,
            )
            lote = inv.Lote(almacen_id=almacen.id, numero_lote=f"QA_{prefix}")
            db.add_all([presentacion, lote])
            db.flush()
            db.add_all([
                inv.SucursalProducto(
                    cuenta_admin_id=cuenta.id, sucursal_id=sucursal.id, producto_id=producto.id,
                ),
                inv.SucursalPresentacionPrecio(
                    cuenta_admin_id=cuenta.id, sucursal_id=sucursal.id,
                    presentacion_id=presentacion.id, precio_venta=Decimal("10"),
                ),
                inv.Stock(producto_id=producto.id, almacen_id=almacen.id, cantidad=Decimal("10")),
                inv.LoteItem(
                    lote_id=lote.id, producto_id=producto.id, costo_unitario=Decimal("4"),
                    cantidad_original=Decimal("10"), cantidad_restante=Decimal("10"),
                ),
                *[
                    sales.SesionCaja(
                        usuario_id=cajero.id, sucursal_id=sucursal.id,
                        monto_apertura=Decimal("0"), estado="abierta",
                    )
                    for cajero in cajeros
                ],
            ])
            sesiones = []
            for cantidad in (cantidad_primera, cantidad_segunda):
                if cantidad is None:
                    continue
                pos = sales.PosSession(
                    usuario_id=vendedor.id, sucursal_id=sucursal.id,
                    almacen_id=almacen.id, estado="abierta", version=1,
                )
                db.add(pos)
                db.flush()
                db.add(sales.PosSessionItem(
                    session_id=pos.id, producto_id=producto.id,
                    presentacion_id=presentacion.id, cantidad=cantidad,
                    precio_unitario=Decimal("10"), subtotal=cantidad * Decimal("10"),
                    costo_unitario=Decimal("4"), es_componente_auto=False,
                ))
                sesiones.append(pos.id)
            db.commit()
            return {
                "vendedor": vendedor.id,
                "cajeros": [cajero.id for cajero in cajeros],
                "sesiones": sesiones,
                "sucursal": sucursal.id,
                "producto": producto.id,
                "presentacion": presentacion.id,
                "almacen": almacen.id,
            }

    def test_migracion_preserva_ventas_y_actualiza_permisos(self):
        with self.test_engine.connect() as conn:
            cobrado_con_caja = conn.execute(text("SELECT cobrado_por_id FROM ventas WHERE id = :id"), {
                "id": self.legacy["venta_con_caja"],
            }).scalar_one()
            cobrado_sin_caja = conn.execute(text("SELECT cobrado_por_id FROM ventas WHERE id = :id"), {
                "id": self.legacy["venta_sin_caja"],
            }).scalar_one()
            self.assertEqual(cobrado_con_caja, self.legacy["cajero"])
            self.assertEqual(cobrado_sin_caja, self.legacy["vendedor"])
            permisos_vendedor = set(conn.execute(text("""
                SELECT p.codigo FROM permisos p JOIN rol_permisos rp ON rp.permiso_id = p.id
                JOIN roles r ON r.id = rp.rol_id WHERE r.nombre = 'vendedor'
            """)).scalars())
            permisos_admin = set(conn.execute(text("""
                SELECT p.codigo FROM permisos p JOIN rol_permisos rp ON rp.permiso_id = p.id
                JOIN roles r ON r.id = rp.rol_id WHERE r.nombre = 'admin'
            """)).scalars())
            self.assertTrue({"caja", "caja_abrir", "caja_cerrar", "cajero", "caja_cobrar"}.isdisjoint(permisos_vendedor))
            self.assertIn("ventas_enviar_caja", permisos_vendedor)
            self.assertTrue({"cajero", "caja_cobrar"}.issubset(permisos_admin))

    def _correr_bajo_bloqueo(self, tabla, fila_id, workers):
        tag = f"qa_cashier_{uuid4().hex[:10]}"
        barrera = Barrier(len(workers))

        def run(index, worker):
            with self.SessionLocal() as db:
                db.execute(text("SELECT set_config('application_name', :tag, true)"), {"tag": f"{tag}_{index}"})
                barrera.wait(timeout=10)
                try:
                    result = worker(db)
                    return ("ok", result)
                except HTTPException as exc:
                    db.rollback()
                    return ("http", exc.status_code, exc.detail)
                finally:
                    db.rollback()

        with self.test_engine.connect() as blocker:
            txn = blocker.begin()
            blocker.execute(text(f"SELECT id FROM {tabla} WHERE id = :id FOR UPDATE"), {"id": fila_id})
            try:
                with ThreadPoolExecutor(max_workers=len(workers)) as pool:
                    futures = [pool.submit(run, index, worker) for index, worker in enumerate(workers)]
                    deadline = time.monotonic() + 15
                    waiters = 0
                    while time.monotonic() < deadline:
                        with self.test_engine.connect() as observer:
                            waiters = observer.execute(text("""
                                SELECT count(*) FROM pg_stat_activity
                                WHERE application_name LIKE :tag AND wait_event_type = 'Lock'
                            """), {"tag": f"{tag}_%"}).scalar_one()
                        if waiters == len(workers):
                            break
                        time.sleep(0.05)
                    txn.commit()
                    self.assertEqual(waiters, len(workers), "Las dos transacciones no compitieron por el bloqueo")
                    return [future.result(timeout=15) for future in futures]
            finally:
                if txn.is_active:
                    txn.rollback()

    def test_dos_cajeros_no_pueden_tomar_la_misma_nota(self):
        datos = self._fixture()
        with self.SessionLocal() as db:
            vendedor = db.get(Usuario, datos["vendedor"])
            enviada = cashier.enviar_a_caja(db, datos["sesiones"][0], vendedor, 1)
            version = enviada.version

        resultados = self._correr_bajo_bloqueo(
            "pos_sessions", datos["sesiones"][0], [
                lambda db, cajero_id=cajero_id: cashier.tomar_orden(
                    db, datos["sesiones"][0], cajero_id, version,
                ).tomado_por_id
                for cajero_id in datos["cajeros"]
            ],
        )
        self.assertEqual(sorted(resultado[0] for resultado in resultados), ["http", "ok"])
        self.assertEqual([r[1] for r in resultados if r[0] == "http"], [409])
        with self.SessionLocal() as db:
            pos = db.get(sales.PosSession, datos["sesiones"][0])
            self.assertEqual(pos.estado, "en_cobro")
            self.assertIn(pos.tomado_por_id, datos["cajeros"])

    def test_dos_notas_no_pueden_reservar_el_mismo_stock(self):
        datos = self._fixture(Decimal("7"), Decimal("7"))
        resultados = self._correr_bajo_bloqueo(
            "stock",
            self._stock_id(datos["producto"], datos["almacen"]),
            [
                lambda db, pos_id=pos_id: cashier.enviar_a_caja(
                    db, pos_id, db.get(Usuario, datos["vendedor"]), 1,
                ).id
                for pos_id in datos["sesiones"]
            ],
        )
        self.assertEqual(sorted(resultado[0] for resultado in resultados), ["http", "ok"])
        self.assertEqual([r[1] for r in resultados if r[0] == "http"], [409])
        with self.SessionLocal() as db:
            reservas = db.query(sales.PosSessionReserva).filter(
                sales.PosSessionReserva.session_id.in_(datos["sesiones"]),
                sales.PosSessionReserva.estado == "reservada",
            ).all()
            self.assertEqual(sum((r.cantidad_reservada for r in reservas), Decimal("0")), Decimal("7"))
            estados = [db.get(sales.PosSession, pos_id).estado for pos_id in datos["sesiones"]]
            self.assertEqual(sorted(estados), ["abierta", "pendiente_cobro"])
            stock = db.query(inv.Stock).filter_by(
                producto_id=datos["producto"], almacen_id=datos["almacen"],
            ).one()
            self.assertEqual(stock.cantidad, Decimal("10"))

    def test_cobro_y_venta_directa_no_sobrevendan_stock_reservado(self):
        datos = self._fixture(Decimal("7"))
        with self.SessionLocal() as db:
            vendedor = db.get(Usuario, datos["vendedor"])
            enviada = cashier.enviar_a_caja(db, datos["sesiones"][0], vendedor, 1)
            tomada = cashier.tomar_orden(db, enviada.id, datos["cajeros"][0], enviada.version)
            version = tomada.version

        def cobrar(db):
            cajero = db.get(Usuario, datos["cajeros"][0])
            return cashier.cobrar_orden(db, datos["sesiones"][0], cajero, schemas.OrdenCobroCobrar(
                version=version,
                pagos=[schemas.PagoVentaCreate(
                    metodo_pago="efectivo", monto=Decimal("70"), monto_recibido=Decimal("70"),
                )],
            )).id

        def venta_directa(db):
            return crud.crear_venta(db, schemas.VentaCreate(
                sucursal_id=datos["sucursal"], almacen_id=datos["almacen"],
                total=Decimal("40"),
                detalles=[schemas.DetalleVentaCreate(
                    producto_id=datos["producto"], presentacion_id=datos["presentacion"],
                    cantidad=Decimal("4"), precio_unitario=Decimal("10"), subtotal=Decimal("40"),
                )],
                pagos=[schemas.PagoVentaCreate(
                    metodo_pago="efectivo", monto=Decimal("40"), monto_recibido=Decimal("40"),
                )],
            ), datos["cajeros"][1]).id

        resultados = self._correr_bajo_bloqueo(
            "stock", self._stock_id(datos["producto"], datos["almacen"]),
            [cobrar, venta_directa],
        )
        self.assertEqual(resultados[0][0], "ok", resultados)
        self.assertEqual(resultados[1][0:2], ("http", 409), resultados)
        with self.SessionLocal() as db:
            stock = db.query(inv.Stock).filter_by(
                producto_id=datos["producto"], almacen_id=datos["almacen"],
            ).one()
            self.assertEqual(stock.cantidad, Decimal("3"))
            lote = db.query(inv.LoteItem).filter_by(producto_id=datos["producto"]).one()
            self.assertEqual(lote.cantidad_restante, Decimal("3"))
            self.assertEqual(db.query(sales.Venta).filter_by(sucursal_id=datos["sucursal"]).count(), 1)
            self.assertEqual(db.get(sales.PosSession, datos["sesiones"][0]).estado, "cobrada")

    def test_dos_procesos_http_no_toman_la_misma_nota(self):
        datos = self._fixture()
        with self.SessionLocal() as db:
            enviada = cashier.enviar_a_caja(
                db, datos["sesiones"][0], db.get(Usuario, datos["vendedor"]), 1,
            )
            version = enviada.version

        procesos = []
        puertos = []
        tag = f"qa_http_{uuid4().hex[:8]}"
        try:
            for index in (1, 2):
                with socket.socket() as sock:
                    sock.bind(("127.0.0.1", 0))
                    puerto = sock.getsockname()[1]
                env = {
                    **os.environ,
                    # database.py añade su propio options de zona horaria; pasar
                    # la URL del engine duplicaría ese parámetro en el worker.
                    "DATABASE_URL": make_url(settings.DATABASE_URL).set(
                        database=self.database_name,
                    ).render_as_string(hide_password=False),
                    "SECRET_KEY": settings.SECRET_KEY,
                    "ENVIRONMENT": "development",
                    "BACKUP_SCHEDULER_ENABLED": "false",
                    "PGAPPNAME": f"{tag}_{index}",
                }
                proceso = subprocess.Popen(
                    [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1",
                     "--port", str(puerto), "--log-level", "error"],
                    env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                )
                procesos.append(proceso)
                puertos.append(puerto)

            for puerto in puertos:
                deadline = time.monotonic() + 15
                while time.monotonic() < deadline:
                    try:
                        with urlopen(f"http://127.0.0.1:{puerto}/health", timeout=1) as respuesta:
                            if respuesta.status == 200:
                                break
                    except OSError:
                        time.sleep(0.1)
                else:
                    self.fail(f"El proceso HTTP local en el puerto {puerto} no inició")

            def concurrir_http(accion, payload, cajero_ids):
                barrera = Barrier(2)

                def solicitar(index):
                    token = create_access_token({"sub": str(cajero_ids[index])})
                    solicitud = Request(
                        f"http://127.0.0.1:{puertos[index]}/sales/cajero/ordenes/{datos['sesiones'][0]}/{accion}",
                        data=json.dumps(payload).encode(), method="POST",
                        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                    )
                    barrera.wait(timeout=10)
                    try:
                        with urlopen(solicitud, timeout=15) as respuesta:
                            return respuesta.status, respuesta.read().decode()
                    except HTTPError as exc:
                        return exc.code, exc.read().decode()

                with self.test_engine.connect() as blocker:
                    txn = blocker.begin()
                    blocker.execute(text("SELECT id FROM pos_sessions WHERE id = :id FOR UPDATE"), {
                        "id": datos["sesiones"][0],
                    })
                    try:
                        with ThreadPoolExecutor(max_workers=2) as pool:
                            futuros = [pool.submit(solicitar, index) for index in range(2)]
                            deadline = time.monotonic() + 5
                            waiters = 0
                            actividad = []
                            while time.monotonic() < deadline:
                                with self.test_engine.connect() as observer:
                                    actividad = observer.execute(text("""
                                        SELECT application_name, wait_event_type FROM pg_stat_activity
                                        WHERE datname = current_database() AND application_name LIKE :tag
                                    """), {"tag": f"{tag}_%"}).all()
                                    waiters = sum(tipo == "Lock" for _, tipo in actividad)
                                if waiters == 2:
                                    break
                                time.sleep(0.05)
                            txn.commit()
                            respuestas = [futuro.result(timeout=15) for futuro in futuros]
                            self.assertEqual(waiters, 2, f"Los procesos no compitieron: {actividad}; respuestas: {respuestas}")
                            return respuestas
                    finally:
                        if txn.is_active:
                            txn.rollback()

            respuestas = concurrir_http("tomar", {"version": version}, datos["cajeros"])
            self.assertEqual(sorted(estado for estado, _ in respuestas), [200, 409], respuestas)
            with self.SessionLocal() as db:
                pos = db.get(sales.PosSession, datos["sesiones"][0])
                self.assertEqual(pos.estado, "en_cobro")
                self.assertIn(pos.tomado_por_id, datos["cajeros"])
                cajero_ganador = pos.tomado_por_id
                version_cobro = pos.version

            respuestas_cobro = concurrir_http("cobrar", {
                "version": version_cobro,
                "pagos": [{"metodo_pago": "efectivo", "monto": "20", "monto_recibido": "20"}],
            }, [cajero_ganador, cajero_ganador])
            self.assertEqual([estado for estado, _ in respuestas_cobro], [200, 200], respuestas_cobro)
            ventas_ids = [json.loads(cuerpo)["id"] for _, cuerpo in respuestas_cobro]
            self.assertEqual(ventas_ids[0], ventas_ids[1], "El reintento debe devolver la misma venta")
            with self.SessionLocal() as db:
                self.assertEqual(db.query(sales.Venta).filter_by(sucursal_id=datos["sucursal"]).count(), 1)
                self.assertEqual(db.query(sales.PagoVenta).filter_by(venta_id=UUID(ventas_ids[0])).count(), 1)
                stock = db.query(inv.Stock).filter_by(
                    producto_id=datos["producto"], almacen_id=datos["almacen"],
                ).one()
                self.assertEqual(stock.cantidad, Decimal("8"))

            otro_cajero = next(c for c in datos["cajeros"] if c != cajero_ganador)
            token_otro = create_access_token({"sub": str(otro_cajero)})
            solicitud_ajena = Request(
                f"http://127.0.0.1:{puertos[0]}/sales/cajero/ordenes/{datos['sesiones'][0]}/cobrar",
                data=json.dumps({"version": version_cobro, "pagos": []}).encode(), method="POST",
                headers={"Authorization": f"Bearer {token_otro}", "Content-Type": "application/json"},
            )
            with self.assertRaises(HTTPError) as error_ajeno:
                urlopen(solicitud_ajena, timeout=10)
            self.assertEqual(error_ajeno.exception.code, 409)
        finally:
            for proceso in procesos:
                proceso.terminate()
            for proceso in procesos:
                try:
                    proceso.communicate(timeout=5)
                except subprocess.TimeoutExpired:
                    proceso.kill()
                    proceso.communicate(timeout=5)

    def _stock_id(self, producto_id, almacen_id):
        with self.SessionLocal() as db:
            return db.query(inv.Stock.id).filter_by(producto_id=producto_id, almacen_id=almacen_id).scalar()
