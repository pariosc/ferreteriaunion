"""Prueba de integración opt-in contra PostgreSQL local, siempre reversible.

RUN_CASHIER_DB_TEST=1 .venv/bin/python -m unittest tests.test_cashier_workflow_db -v
"""

import os
import unittest
from decimal import Decimal
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.database import engine
from app.modules.auth.models import CuentaAdmin, Rol, Usuario
from app.modules.inventory import models as inv
from app.modules.sales import cashier, models as sales, router as sales_router, schemas


@unittest.skipUnless(os.getenv("RUN_CASHIER_DB_TEST") == "1", "Requiere PostgreSQL local y opt-in")
class CashierDatabaseTests(unittest.TestCase):
    def setUp(self):
        self.connection = engine.connect()
        self.transaction = self.connection.begin()
        self.db = Session(bind=self.connection, join_transaction_mode="create_savepoint")

    def tearDown(self):
        self.db.close()
        self.transaction.rollback()
        self.connection.close()

    def test_reserva_y_cobro_fifo_sin_persistir(self):
        db = self.db
        prefix = uuid4().hex[:12]
        rol_vendedor = db.query(Rol).filter(Rol.nombre == "vendedor").one()
        rol_admin = db.query(Rol).filter(Rol.nombre == "admin").one()
        cuenta = CuentaAdmin(nombre="Prueba caja", codigo=f"QA_CAJA_{prefix}")
        db.add(cuenta)
        db.flush()
        sucursal = inv.Sucursal(nombre="Prueba caja", cuenta_admin_id=cuenta.id)
        db.add(sucursal)
        db.flush()
        almacen = inv.Almacen(nombre="Prueba caja", cuenta_admin_id=cuenta.id, sucursal_id=sucursal.id)
        db.add(almacen)
        vendedor = Usuario(
            nombre_usuario=f"qa_v_{prefix}", correo=f"qa_v_{prefix}@test.local",
            password_hash="test", rol_id=rol_vendedor.id, cuenta_admin_id=cuenta.id,
            sucursal_id=sucursal.id,
        )
        cajero = Usuario(
            nombre_usuario=f"qa_c_{prefix}", correo=f"qa_c_{prefix}@test.local",
            password_hash="test", rol_id=rol_admin.id, cuenta_admin_id=cuenta.id,
            sucursal_id=sucursal.id,
        )
        producto = inv.Producto(
            codigo=f"QA_{prefix}", nombre="Producto de caja", cuenta_admin_id=cuenta.id,
            precio_compra=Decimal("4"), precio_venta=Decimal("10"), controlar_stock=True,
        )
        db.add_all([vendedor, cajero, producto])
        db.flush()
        presentacion = inv.ProductoPresentacion(
            cuenta_admin_id=cuenta.id, producto_id=producto.id,
            nombre="Unidad", factor_unidad_base=Decimal("1"), es_base=True,
        )
        db.add(presentacion)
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
            sales.SesionCaja(
                usuario_id=cajero.id, sucursal_id=sucursal.id, monto_apertura=Decimal("0"), estado="abierta",
            ),
        ])
        lote = inv.Lote(almacen_id=almacen.id, numero_lote=f"QA_{prefix}")
        db.add(lote)
        db.flush()
        item_lote = inv.LoteItem(
            lote_id=lote.id, producto_id=producto.id,
            costo_unitario=Decimal("4"), cantidad_original=Decimal("10"), cantidad_restante=Decimal("10"),
        )
        session = sales.PosSession(
            usuario_id=vendedor.id, sucursal_id=sucursal.id, almacen_id=almacen.id,
            estado="abierta", version=1,
        )
        db.add_all([item_lote, session])
        db.flush()
        db.add(sales.PosSessionItem(
            session_id=session.id, producto_id=producto.id, presentacion_id=presentacion.id,
            cantidad=Decimal("2"), precio_unitario=Decimal("10"), subtotal=Decimal("20"),
            costo_unitario=Decimal("4"), es_componente_auto=False,
        ))
        db.flush()

        enviada = cashier.enviar_a_caja(db, session.id, vendedor, session.version)
        self.assertEqual(enviada.estado, "pendiente_cobro")
        self.assertEqual(len(enviada.codigo_cobro), 6)
        self.assertTrue(enviada.codigo_cobro.isdecimal())
        self.assertEqual(len(enviada.reservas), 1)
        self.assertEqual(enviada.reservas[0].cantidad_reservada, Decimal("2"))
        stock = db.query(inv.Stock).filter_by(producto_id=producto.id, almacen_id=almacen.id).one()
        self.assertEqual(stock.cantidad, Decimal("10"))

        otra = sales.PosSession(
            usuario_id=vendedor.id, sucursal_id=sucursal.id, almacen_id=almacen.id,
            estado="abierta", version=1,
        )
        db.add(otra)
        db.flush()
        db.add(sales.PosSessionItem(
            session_id=otra.id, producto_id=producto.id, presentacion_id=presentacion.id,
            cantidad=Decimal("9"), precio_unitario=Decimal("10"), subtotal=Decimal("90"),
            costo_unitario=Decimal("4"), es_componente_auto=False,
        ))
        db.flush()
        with self.assertRaises(HTTPException) as stock_error:
            cashier.enviar_a_caja(db, otra.id, vendedor, otra.version)
        self.assertEqual(stock_error.exception.status_code, 409)
        self.assertEqual(otra.estado, "abierta")
        otra.items[0].cantidad = Decimal("1")
        otra.items[0].subtotal = Decimal("10")
        db.flush()
        segunda = cashier.enviar_a_caja(db, otra.id, vendedor, otra.version)
        self.assertEqual(int(segunda.codigo_cobro), int(enviada.codigo_cobro) + 1)

        tomada = cashier.tomar_orden(db, session.id, cajero.id, enviada.version)
        venta = cashier.cobrar_orden(db, session.id, cajero, schemas.OrdenCobroCobrar(
            version=tomada.version,
            pagos=[schemas.PagoVentaCreate(metodo_pago="efectivo", monto=Decimal("20"), monto_recibido=Decimal("20"))],
        ))
        self.assertEqual(venta.usuario_id, vendedor.id)
        self.assertEqual(venta.cobrado_por_id, cajero.id)
        self.assertEqual(venta.sesion_caja.usuario_id, cajero.id)
        self.assertEqual(stock.cantidad, Decimal("8"))
        self.assertEqual(db.get(inv.LoteItem, item_lote.id).cantidad_restante, Decimal("8"))
        self.assertEqual(cashier.obtener_orden(db, session.id).estado, "cobrada")
        historial = sales_router.listar_historial_cobros(sucursal.id, db=db, current_user=cajero)
        self.assertEqual(historial["total"], 1)
        self.assertEqual(historial["items"][0]["codigo_cobro"], enviada.codigo_cobro)
        self.assertEqual(historial["items"][0]["pagos"][0]["monto"], 20.0)
        self.assertEqual(sales_router.listar_historial_cobros(sucursal.id, metodo_pago="efectivo", db=db, current_user=cajero)["total"], 1)
        self.assertEqual(sales_router.listar_historial_cobros(sucursal.id, metodo_pago="qr", db=db, current_user=cajero)["total"], 0)
        self.assertEqual(sales_router.listar_historial_cobros(sucursal.id, search=enviada.codigo_cobro, db=db, current_user=cajero)["total"], 1)
        paginada = sales_router.listar_historial_cobros(sucursal.id, skip=1, limit=1, db=db, current_user=cajero)
        self.assertEqual(paginada["total"], 1)
        self.assertEqual(paginada["items"], [])
        venta.sesion_caja.estado = "cerrada"
        db.flush()
        self.assertEqual(sales_router.listar_historial_cobros(sucursal.id, db=db, current_user=cajero)["total"], 1)

        rol_cajero = db.query(Rol).filter(Rol.nombre == "vendedor_cajero").one()
        otro_cajero = Usuario(
            nombre_usuario=f"qa_oc_{prefix}", correo=f"qa_oc_{prefix}@test.local",
            password_hash="test", rol_id=rol_cajero.id,
            cuenta_admin_id=cuenta.id, sucursal_id=sucursal.id,
        )
        db.add(otro_cajero)
        db.flush()
        self.assertEqual(sales_router.listar_historial_cobros(sucursal.id, db=db, current_user=otro_cajero)["total"], 0)

        cuenta_ajena = CuentaAdmin(nombre="Otra cuenta caja", codigo=f"QA_CAJA_OTRA_{prefix}")
        db.add(cuenta_ajena)
        db.flush()
        admin_ajeno = Usuario(
            nombre_usuario=f"qa_aj_{prefix}", correo=f"qa_aj_{prefix}@test.local",
            password_hash="test", rol_id=rol_admin.id, cuenta_admin_id=cuenta_ajena.id,
        )
        db.add(admin_ajeno)
        db.flush()
        with self.assertRaises(HTTPException) as scope_error:
            sales_router.listar_historial_cobros(sucursal.id, db=db, current_user=admin_ajeno)
        self.assertEqual(scope_error.exception.status_code, 403)
        self.assertEqual(cashier.cobrar_orden(db, session.id, cajero, schemas.OrdenCobroCobrar(pagos=[])).id, venta.id)
        with self.assertRaises(HTTPException) as error:
            cashier.tomar_orden(db, session.id, cajero.id, None)
        self.assertEqual(error.exception.status_code, 409)
