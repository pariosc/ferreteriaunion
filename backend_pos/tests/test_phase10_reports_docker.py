import json
import unittest
from datetime import date
from decimal import Decimal
from uuid import uuid4
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from sqlalchemy import text

from app.core.database import SessionLocal
from app.core.security import create_access_token, get_password_hash
from app.core.seed import seed_permisos
from app.modules.auth.models import CuentaAdmin, Rol, Usuario
from app.modules.interadmin import models as inter_models
from app.modules.inventory import models as inv_models
from app.modules.sales import models as sales_models


class HttpResponse:
    def __init__(self, status_code, text):
        self.status_code = status_code
        self.text = text

    def json(self):
        return json.loads(self.text) if self.text else None


class RealHttpClient:
    def __init__(self, base_url="http://127.0.0.1:8000"):
        self.base_url = base_url.rstrip("/")

    def get(self, path, headers=None, params=None):
        qs = f"?{urlencode(params, doseq=True)}" if params else ""
        req_headers = {"Content-Type": "application/json"}
        if headers:
            req_headers.update(headers)
        req = Request(f"{self.base_url}{path}{qs}", headers=req_headers, method="GET")
        try:
            with urlopen(req, timeout=30) as resp:
                return HttpResponse(resp.status, resp.read().decode("utf-8"))
        except HTTPError as exc:
            return HttpResponse(exc.code, exc.read().decode("utf-8"))


class Phase10ReportsDockerTests(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        self.db = SessionLocal()
        seed_permisos(self.db)
        self.db.commit()
        self.prefix = f"QA10_{uuid4().hex[:10]}"
        self.client = RealHttpClient()
        self.today = date.today().isoformat()
        self._setup_data()

    def tearDown(self):
        try:
            self._cleanup()
        finally:
            self.db.close()

    def _token(self, user):
        return {"Authorization": f"Bearer {create_access_token({'sub': str(user.id)})}"}

    def _next_sale_number(self):
        return int(self.db.execute(text("SELECT nextval('venta_numero_seq')")).scalar())

    def _setup_data(self):
        p = self.prefix
        rol_admin = self.db.query(Rol).filter(Rol.nombre == "admin").first()

        self.cuenta_a = CuentaAdmin(codigo=f"{p}_A", nombre=f"Cuenta A {p}")
        self.cuenta_b = CuentaAdmin(codigo=f"{p}_B", nombre=f"Cuenta B {p}")
        self.db.add_all([self.cuenta_a, self.cuenta_b])
        self.db.flush()

        self.sucursal_a = inv_models.Sucursal(nombre=f"{p} Sucursal A", cuenta_admin_id=self.cuenta_a.id)
        self.sucursal_b = inv_models.Sucursal(nombre=f"{p} Sucursal B", cuenta_admin_id=self.cuenta_b.id)
        self.db.add_all([self.sucursal_a, self.sucursal_b])
        self.db.flush()

        self.almacen_a = inv_models.Almacen(nombre=f"{p} Almacen A", sucursal_id=self.sucursal_a.id, cuenta_admin_id=self.cuenta_a.id)
        self.almacen_b = inv_models.Almacen(nombre=f"{p} Almacen B", sucursal_id=self.sucursal_b.id, cuenta_admin_id=self.cuenta_b.id)
        self.db.add_all([self.almacen_a, self.almacen_b])
        self.db.flush()

        self.proveedor_a = inv_models.Proveedor(nombre=f"{p} Proveedor A", cuenta_admin_id=self.cuenta_a.id)
        self.proveedor_b = inv_models.Proveedor(nombre=f"{p} Proveedor B", cuenta_admin_id=self.cuenta_b.id)
        self.db.add_all([self.proveedor_a, self.proveedor_b])
        self.db.flush()

        self.producto_a = inv_models.Producto(
            codigo=f"{p}_VEND_A", nombre=f"Producto Vendido A {p}", cuenta_admin_id=self.cuenta_a.id,
            proveedor_id=self.proveedor_a.id, precio_compra=Decimal("99"), precio_venta=Decimal("10"),
            stock_minimo=Decimal("5"), equivalencia_litros=Decimal("2"), esta_activo=True,
        )
        self.producto_b = inv_models.Producto(
            codigo=f"{p}_VEND_B", nombre=f"Producto Vendido B {p}", cuenta_admin_id=self.cuenta_b.id,
            proveedor_id=self.proveedor_b.id, precio_compra=Decimal("99"), precio_venta=Decimal("10"),
            stock_minimo=Decimal("5"), esta_activo=True,
        )
        self.producto_sin_rotacion = inv_models.Producto(
            codigo=f"{p}_SINROT_A", nombre=f"Sin Rotacion A {p}", cuenta_admin_id=self.cuenta_a.id,
            proveedor_id=self.proveedor_a.id, precio_compra=Decimal("99"), precio_venta=Decimal("20"),
            stock_minimo=Decimal("0"), esta_activo=True,
        )
        self.db.add_all([self.producto_a, self.producto_b, self.producto_sin_rotacion])
        self.db.flush()

        self.presentacion_a = inv_models.ProductoPresentacion(
            producto_id=self.producto_a.id, cuenta_admin_id=self.cuenta_a.id, nombre="Caja",
            factor_unidad_base=Decimal("3"), permite_compra=True, permite_venta=True, es_base=False,
        )
        self.presentacion_b = inv_models.ProductoPresentacion(
            producto_id=self.producto_b.id, cuenta_admin_id=self.cuenta_b.id, nombre="Unidad",
            factor_unidad_base=Decimal("1"), permite_compra=True, permite_venta=True, es_base=True,
        )
        self.presentacion_sin_rotacion = inv_models.ProductoPresentacion(
            producto_id=self.producto_sin_rotacion.id, cuenta_admin_id=self.cuenta_a.id, nombre="Unidad",
            factor_unidad_base=Decimal("1"), permite_compra=True, permite_venta=True, es_base=True,
        )
        self.db.add_all([self.presentacion_a, self.presentacion_b, self.presentacion_sin_rotacion])
        self.db.flush()

        self.admin_a = Usuario(
            nombre_usuario=f"{p}_admin_a", nombre_completo=f"Admin A {p}", correo=f"{p}_a@test.com",
            password_hash=get_password_hash("password123"), rol_id=rol_admin.id,
            cuenta_admin_id=self.cuenta_a.id, sucursal_id=self.sucursal_a.id, esta_activo=True,
        )
        self.admin_b = Usuario(
            nombre_usuario=f"{p}_admin_b", nombre_completo=f"Admin B {p}", correo=f"{p}_b@test.com",
            password_hash=get_password_hash("password123"), rol_id=rol_admin.id,
            cuenta_admin_id=self.cuenta_b.id, sucursal_id=self.sucursal_b.id, esta_activo=True,
        )
        self.db.add_all([self.admin_a, self.admin_b])
        self.db.flush()

        self.cliente_a = sales_models.Cliente(cuenta_admin_id=self.cuenta_a.id, nombre_completo=f"Cliente A {p}", nit="123")
        self.cliente_b = sales_models.Cliente(cuenta_admin_id=self.cuenta_b.id, nombre_completo=f"Cliente B {p}", nit="456")
        self.db.add_all([self.cliente_a, self.cliente_b])
        self.db.flush()

        venta_a = sales_models.Venta(
            numero_nota=self._next_sale_number(), sucursal_id=self.sucursal_a.id, usuario_id=self.admin_a.id, cobrado_por_id=self.admin_a.id,
            almacen_id=self.almacen_a.id, cliente_id=self.cliente_a.id, total_bruto=Decimal("30"), total=Decimal("30"),
            metodo_pago="efectivo", anulada=False,
        )
        venta_b = sales_models.Venta(
            numero_nota=self._next_sale_number(), sucursal_id=self.sucursal_b.id, usuario_id=self.admin_b.id, cobrado_por_id=self.admin_b.id,
            almacen_id=self.almacen_b.id, cliente_id=self.cliente_b.id, total_bruto=Decimal("70"), total=Decimal("70"),
            metodo_pago="efectivo", anulada=False,
        )
        self.db.add_all([venta_a, venta_b])
        self.db.flush()
        self.db.add_all([
            sales_models.DetalleVenta(
                venta_id=venta_a.id, producto_id=self.producto_a.id, presentacion_id=self.presentacion_a.id,
                cantidad=Decimal("1"), cantidad_presentacion=Decimal("1"), cantidad_base=Decimal("3"),
                factor_unidad_base_snapshot=Decimal("3"), producto_codigo_snapshot=f"{p}_SNAP_A",
                producto_nombre_snapshot=f"Snapshot A {p}", costo_unitario=Decimal("5"), precio_unitario=Decimal("30"), subtotal=Decimal("30"),
            ),
            sales_models.DetalleVenta(
                venta_id=venta_b.id, producto_id=self.producto_b.id, presentacion_id=self.presentacion_b.id,
                cantidad=Decimal("7"), cantidad_base=Decimal("7"), costo_unitario=Decimal("2"), precio_unitario=Decimal("10"), subtotal=Decimal("70"),
            ),
        ])

        lote_vendido = inv_models.Lote(almacen_id=self.almacen_a.id, numero_lote=f"{p}_LOTE_VEND_A", usuario_id=self.admin_a.id)
        lote_sin_rotacion = inv_models.Lote(almacen_id=self.almacen_a.id, numero_lote=f"{p}_LOTE_SINROT_A", usuario_id=self.admin_a.id)
        self.db.add_all([lote_vendido, lote_sin_rotacion])
        self.db.flush()
        self.lote_item_vendido = inv_models.LoteItem(
            lote_id=lote_vendido.id, producto_id=self.producto_a.id, cantidad_original=Decimal("4"),
            cantidad_restante=Decimal("4"), costo_unitario=Decimal("2"),
        )
        self.db.add_all([
            self.lote_item_vendido,
            inv_models.LoteItem(
                lote_id=lote_sin_rotacion.id, producto_id=self.producto_sin_rotacion.id, cantidad_original=Decimal("5"),
                cantidad_restante=Decimal("5"), costo_unitario=Decimal("4"),
            ),
        ])
        self.db.add_all([
            inv_models.Stock(producto_id=self.producto_a.id, almacen_id=self.almacen_a.id, cantidad=Decimal("4")),
            inv_models.Stock(producto_id=self.producto_b.id, almacen_id=self.almacen_b.id, cantidad=Decimal("4")),
            inv_models.Stock(producto_id=self.producto_sin_rotacion.id, almacen_id=self.almacen_a.id, cantidad=Decimal("5")),
        ])
        self.db.flush()

        self.db.add_all([
            inv_models.MovimientoStock(
                tipo="entrada", producto_id=self.producto_a.id, almacen_id=self.almacen_a.id, cantidad=Decimal("3"),
                precio_compra=Decimal("4"), usuario_id=self.admin_a.id, proveedor_id=self.proveedor_a.id,
            ),
            inv_models.MovimientoStock(
                tipo="entrada", producto_id=self.producto_b.id, almacen_id=self.almacen_b.id, cantidad=Decimal("20"),
                precio_compra=Decimal("10"), usuario_id=self.admin_b.id, proveedor_id=self.proveedor_b.id,
            ),
        ])

        transferencia = inter_models.TransferenciaInteradmin(
            cuenta_origen_id=self.cuenta_a.id, cuenta_destino_id=self.cuenta_b.id, almacen_origen_id=self.almacen_a.id,
            estado="enviada", creado_por=self.admin_a.id,
        )
        self.db.add(transferencia)
        self.db.flush()
        item = inter_models.TransferenciaInteradminItem(
            transferencia_id=transferencia.id, producto_origen_id=self.producto_a.id, cantidad_base=Decimal("3"),
            costo_transferencia_base=Decimal("2"),
        )
        self.db.add(item)
        self.db.flush()
        self.db.add(inter_models.TransferenciaInteradminLoteOrigen(
            item_id=item.id, lote_item_origen_id=self.lote_item_vendido.id, cantidad_reservada=Decimal("3"),
            costo_origen_snapshot=Decimal("2"), estado="reservada",
        ))
        self.db.commit()

        self.h_admin_a = self._token(self.admin_a)
        self.h_admin_b = self._token(self.admin_b)

    def _cleanup(self):
        self.db.rollback()
        p = f"{self.prefix}%"
        contains_p = f"%{self.prefix}%"
        self.db.execute(text("DELETE FROM transferencia_interadmin_lotes_origen WHERE item_id IN (SELECT i.id FROM transferencia_interadmin_items i JOIN transferencias_interadmin t ON t.id = i.transferencia_id WHERE t.cuenta_origen_id IN (SELECT id FROM cuentas_admin WHERE codigo LIKE :p) OR t.cuenta_destino_id IN (SELECT id FROM cuentas_admin WHERE codigo LIKE :p))"), {"p": p})
        self.db.execute(text("DELETE FROM transferencia_interadmin_items WHERE transferencia_id IN (SELECT id FROM transferencias_interadmin WHERE cuenta_origen_id IN (SELECT id FROM cuentas_admin WHERE codigo LIKE :p) OR cuenta_destino_id IN (SELECT id FROM cuentas_admin WHERE codigo LIKE :p))"), {"p": p})
        self.db.execute(text("DELETE FROM transferencias_interadmin WHERE cuenta_origen_id IN (SELECT id FROM cuentas_admin WHERE codigo LIKE :p) OR cuenta_destino_id IN (SELECT id FROM cuentas_admin WHERE codigo LIKE :p)"), {"p": p})
        self.db.execute(text("DELETE FROM movimientos_stock WHERE producto_id IN (SELECT id FROM productos WHERE codigo LIKE :p)"), {"p": p})
        self.db.execute(text("DELETE FROM detalle_ventas WHERE venta_id IN (SELECT id FROM ventas WHERE usuario_id IN (SELECT id FROM usuarios WHERE nombre_usuario LIKE :p))"), {"p": p})
        self.db.execute(text("DELETE FROM ventas WHERE usuario_id IN (SELECT id FROM usuarios WHERE nombre_usuario LIKE :p)"), {"p": p})
        self.db.execute(text("DELETE FROM lote_items WHERE lote_id IN (SELECT id FROM lotes WHERE numero_lote LIKE :p)"), {"p": p})
        self.db.execute(text("DELETE FROM lotes WHERE numero_lote LIKE :p"), {"p": p})
        self.db.execute(text("DELETE FROM stock WHERE producto_id IN (SELECT id FROM productos WHERE codigo LIKE :p)"), {"p": p})
        self.db.execute(text("DELETE FROM producto_presentaciones WHERE producto_id IN (SELECT id FROM productos WHERE codigo LIKE :p)"), {"p": p})
        self.db.execute(text("DELETE FROM productos WHERE codigo LIKE :p"), {"p": p})
        self.db.execute(text("DELETE FROM clientes WHERE nombre_completo LIKE :p"), {"p": contains_p})
        self.db.execute(text("DELETE FROM proveedores WHERE cuenta_admin_id IN (SELECT id FROM cuentas_admin WHERE codigo LIKE :p)"), {"p": p})
        self.db.execute(text("DELETE FROM usuarios WHERE nombre_usuario LIKE :p"), {"p": p})
        self.db.execute(text("DELETE FROM sucursal_almacenes WHERE sucursal_id IN (SELECT id FROM sucursales WHERE nombre LIKE :p)"), {"p": p})
        self.db.execute(text("DELETE FROM almacenes WHERE nombre LIKE :p"), {"p": p})
        self.db.execute(text("DELETE FROM sucursales WHERE nombre LIKE :p"), {"p": p})
        self.db.execute(text("DELETE FROM cuentas_admin WHERE codigo LIKE :p"), {"p": p})
        self.db.commit()

    def _get(self, path, headers=None, **params):
        res = self.client.get(path, headers=headers or self.h_admin_a, params=params)
        self.assertEqual(res.status_code, 200, res.text)
        return res.json()

    def test_01_producto_por_cliente_uses_base_units_and_tenant_scope(self):
        data = self._get("/reports/producto-por-cliente", desde=self.today, hasta=self.today, producto_ids=[str(self.producto_a.id)])
        self.assertEqual(len(data["rows"]), 1)
        self.assertEqual(data["rows"][0]["cliente_nombre"], self.cliente_a.nombre_completo)
        self.assertEqual(Decimal(str(data["rows"][0]["cantidad_total"])), Decimal("3"))
        self.assertEqual(Decimal(str(data["rows"][0]["litros_total"])), Decimal("6"))

    def test_02_margen_por_producto_uses_base_units_and_sale_snapshots(self):
        data = self._get("/reports/margen-por-producto", desde=self.today, hasta=self.today)
        row = next(r for r in data["rows"] if r["producto_id"] == str(self.producto_a.id))
        self.assertEqual(row["producto_codigo"], f"{self.prefix}_SNAP_A")
        self.assertEqual(Decimal(str(row["cantidad_total"])), Decimal("3"))
        self.assertEqual(Decimal(str(row["ventas_bs"])), Decimal("30.0"))
        self.assertEqual(Decimal(str(row["costo_bs"])), Decimal("15.0"))
        self.assertEqual(Decimal(str(row["ganancia_bs"])), Decimal("15.0"))

    def test_03_top_clientes_excludes_other_tenant_sales(self):
        data = self._get("/reports/top-clientes", desde=self.today, hasta=self.today)
        nombres = [r["cliente_nombre"] for r in data["rows"]]
        self.assertIn(self.cliente_a.nombre_completo, nombres)
        self.assertNotIn(self.cliente_b.nombre_completo, nombres)

    def test_04_top_proveedores_ventas_uses_base_units_and_tenant_scope(self):
        data = self._get("/reports/top-proveedores-ventas", desde=self.today, hasta=self.today)
        self.assertEqual(len(data["rows"]), 1)
        row = data["rows"][0]
        self.assertEqual(row["proveedor_nombre"], self.proveedor_a.nombre)
        self.assertEqual(Decimal(str(row["unidades_total"])), Decimal("3"))
        self.assertEqual(Decimal(str(row["ganancia_bs"])), Decimal("15.0"))

    def test_05_compras_por_proveedor_excludes_other_tenant_movements(self):
        data = self._get("/reports/compras-por-proveedor", desde=self.today, hasta=self.today)
        self.assertEqual(Decimal(str(data["resumen_total_bs"])), Decimal("12.0"))
        self.assertEqual(data["resumen_compras_count"], 1)
        self.assertEqual(data["por_proveedor"][0]["proveedor_nombre"], self.proveedor_a.nombre)

    def test_06_productos_sin_rotacion_values_stock_with_fifo_lots(self):
        data = self._get("/reports/productos-sin-rotacion", desde=self.today, hasta=self.today)
        row = next(r for r in data["rows"] if r["producto_id"] == str(self.producto_sin_rotacion.id))
        self.assertEqual(Decimal(str(row["stock_total"])), Decimal("5"))
        self.assertEqual(Decimal(str(row["valor_stock_bs"])), Decimal("20.0"))

    def test_07_stock_critico_reports_reserved_available_and_shortage(self):
        data = self._get("/reports/stock-critico")
        row = next(r for r in data["rows"] if r["producto_id"] == str(self.producto_a.id))
        self.assertEqual(Decimal(str(row["stock"])), Decimal("4"))
        self.assertEqual(Decimal(str(row["reservado"])), Decimal("3"))
        self.assertEqual(Decimal(str(row["disponible"])), Decimal("1"))
        self.assertEqual(Decimal(str(row["faltante"])), Decimal("4"))
        self.assertEqual(row["estado"], "critico")

    def test_08_stock_critico_excludes_other_tenant_products(self):
        data = self._get("/reports/stock-critico")
        codigos = [r["producto_codigo"] for r in data["rows"]]
        self.assertIn(self.producto_a.codigo, codigos)
        self.assertNotIn(self.producto_b.codigo, codigos)


if __name__ == "__main__":
    unittest.main()
