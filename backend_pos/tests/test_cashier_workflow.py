"""Regresiones de seguridad de cobros sin modificar datos de producción."""

import unittest
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

from fastapi import HTTPException

from app.modules.auth.models import Permiso, Rol, Usuario
from app.modules.sales import cashier, router


def usuario(nombre_rol, permisos):
    rol = Rol(nombre=nombre_rol)
    rol.permisos = [Permiso(codigo=code) for code in permisos]
    return Usuario(id=uuid4(), rol=rol)


class CashierPermissionTests(unittest.TestCase):
    def test_solo_admin_puede_corregir_movimientos_de_caja(self):
        admin = usuario("admin", [])
        superadmin = usuario("superadmin", [])
        vendedor_cajero = usuario("vendedor_cajero", ["caja", "caja_abrir", "caja_cerrar"])
        router._require_cash_movement_editor(admin)
        router._require_cash_movement_editor(superadmin)
        with self.assertRaises(HTTPException) as raised:
            router._require_cash_movement_editor(vendedor_cajero)
        self.assertEqual(raised.exception.status_code, 403)

    def test_snapshot_de_movimiento_exhibe_autor_motivo_y_valores(self):
        user = SimpleNamespace(nombre_completo="Admin QA", nombre_usuario="admin_qa")
        movement = SimpleNamespace(
            id=uuid4(), sesion_caja_id=uuid4(), tipo="egreso", monto=Decimal("25.00"),
            concepto="Compra de bolsas", comprobante="R-17", usuario_id=uuid4(),
            usuario=user, created_at="2026-10-08T12:00:00Z",
            auditorias=[SimpleNamespace(
                id=uuid4(), usuario_id=uuid4(), usuario=user, motivo="Monto mal digitado",
                valores_anteriores={"monto": "52.00"}, valores_nuevos={"monto": "25.00"},
                creado_en="2026-10-08T12:05:00Z",
            )],
        )
        data = router._movimiento_caja_response(movement)
        self.assertEqual(data["auditorias"][0]["usuario_nombre"], "Admin QA")
        self.assertEqual(data["auditorias"][0]["motivo"], "Monto mal digitado")
        self.assertEqual(data["auditorias"][0]["valores_anteriores"]["monto"], "52.00")
        self.assertEqual(data["auditorias"][0]["valores_nuevos"]["monto"], "25.00")

    def test_reporte_caja_suma_ingresos_y_egresos_una_vez(self):
        movimientos = [
            SimpleNamespace(tipo="ingreso", monto=Decimal("30.00")),
            SimpleNamespace(tipo="egreso", monto=Decimal("12.50")),
            SimpleNamespace(tipo="egreso", monto=Decimal("5.00")),
        ]
        resumen = router._resumir_flujo_movimientos_caja(movimientos)
        self.assertEqual(resumen["ingresos_manuales"], Decimal("30.00"))
        self.assertEqual(resumen["egresos"], Decimal("17.50"))
        self.assertEqual(resumen["flujo_neto_manual"], Decimal("12.50"))

    def test_z_separa_ventas_devoluciones_y_efectivo_sin_doble_restar(self):
        movimientos = [SimpleNamespace(tipo="egreso", monto=Decimal("10.00"))]
        resumen = router._calcular_resumen_financiero_z(
            total_ventas=Decimal("100.00"),
            total_devoluciones=Decimal("10.00"),
            pagos_por_metodo={"efectivo": Decimal("100.00")},
            movimientos=movimientos,
            monto_apertura=Decimal("20.00"),
        )
        self.assertEqual(resumen["total_neto"], Decimal("90.00"))
        self.assertEqual(resumen["flujo_movimientos"]["egresos"], Decimal("10.00"))
        self.assertEqual(resumen["efectivo_esperado"], Decimal("110.00"))

    def test_vendedor_normal_no_puede_cobrar_ni_abrir_caja(self):
        vendedor = usuario("vendedor", ["ventas", "ventas_enviar_caja"])
        router._require_module_action(vendedor, ["ventas"], "ventas_enviar_caja", "No autorizado")
        with self.assertRaises(HTTPException) as exc:
            router._require_module_action(vendedor, ["cajero", "caja"], "caja_cobrar", "No autorizado")
        self.assertEqual(exc.exception.status_code, 403)
        with self.assertRaises(HTTPException) as exc:
            router._require_module_action(vendedor, ["caja"], "caja_abrir", "No autorizado")
        self.assertEqual(exc.exception.status_code, 403)

    def test_vendedor_cajero_puede_cobrar(self):
        cajero = usuario("vendedor_cajero", ["cajero", "caja", "caja_cobrar", "caja_abrir"])
        router._require_cajero(cajero)
        router._require_module_action(cajero, ["caja"], "caja_abrir", "No autorizado")

    def test_orden_no_expone_costos_fifo(self):
        producto = SimpleNamespace(nombre="Pintura", codigo="P-1")
        item = SimpleNamespace(
            id=uuid4(), producto_id=uuid4(), producto=producto, cantidad=Decimal("2"),
            precio_unitario=Decimal("10"), subtotal=Decimal("20"), costo_unitario=Decimal("7"),
            presentacion_nombre_snapshot="Unidad", nota_adicional=None,
        )
        session = SimpleNamespace(
            id=uuid4(), codigo_cobro="ABC12345", estado="pendiente_cobro", version=2,
            sucursal_id=uuid4(), almacen_id=uuid4(), usuario_id=uuid4(),
            usuario=SimpleNamespace(nombre_completo="Vendedor", nombre_usuario="vendedor"),
            cliente_id=None, cliente=None, descuento=Decimal("0"), descuento_tipo="bs",
            enviado_caja_en=None, expira_en=None, tomado_por_id=None, tomado_hasta=None,
            motivo_rechazo=None, venta_id=None, items=[item],
        )
        data = cashier.serializar_orden(session)
        self.assertEqual(data["total"], Decimal("20.00"))
        self.assertEqual(data["items"][0]["producto_nombre"], "Pintura")
        self.assertNotIn("costo_unitario", data["items"][0])

    def test_componentes_falsos_se_rechazan(self):
        item = SimpleNamespace(
            producto_id=uuid4(), producto_principal_id=uuid4(),
            cantidad=Decimal("1"), es_componente_auto=True,
        )
        db = MagicMock()
        with self.assertRaises(HTTPException) as exc:
            cashier._validar_componentes(SimpleNamespace(items=[item]), db)
        self.assertEqual(exc.exception.status_code, 409)
        self.assertEqual(exc.exception.detail["code"], "COMPONENTES_DESACTUALIZADOS")

    def test_version_obsoleta_se_rechaza(self):
        with self.assertRaises(HTTPException) as exc:
            cashier._check_version(SimpleNamespace(version=3), 2)
        self.assertEqual(exc.exception.status_code, 409)
        self.assertEqual(exc.exception.detail["code"], "VERSION_DESACTUALIZADA")

    def test_codigo_de_caja_es_numerico_y_corto(self):
        db = MagicMock()
        db.execute.return_value.scalar_one_or_none.return_value = "100122"
        self.assertEqual(cashier._codigo_cobro(db), "100123")
        self.assertEqual(db.execute.call_count, 2)

    def test_codigo_de_caja_inicia_en_seis_digitos_y_puede_crecer(self):
        db = MagicMock()
        db.execute.return_value.scalar_one_or_none.return_value = None
        self.assertEqual(cashier._codigo_cobro(db), "100001")
        db.execute.return_value.scalar_one_or_none.side_effect = ["999999", None]
        self.assertEqual(cashier._codigo_cobro(db), "1000000")

    def test_nota_ya_cobrada_no_se_puede_tomar_otra_vez(self):
        cajero_id = uuid4()
        session = SimpleNamespace(
            estado="cobrada", version=4, tomado_por_id=cajero_id,
            expira_en=None,
        )
        db = MagicMock()
        with patch.object(cashier, "_orden_query") as query:
            query.return_value.filter.return_value.with_for_update.return_value.populate_existing.return_value.first.return_value = session
            with self.assertRaises(HTTPException) as exc:
                cashier.tomar_orden(db, uuid4(), cajero_id, session.version)
        self.assertEqual(exc.exception.status_code, 409)
        self.assertEqual(exc.exception.detail["code"], "ORDEN_NO_DISPONIBLE")
        self.assertEqual(session.estado, "cobrada")
        db.commit.assert_not_called()

    def test_cobro_exige_efectivo_y_referencia_en_backend(self):
        from app.modules.sales.schemas import PagoVentaCreate

        casos = [
            PagoVentaCreate(metodo_pago="efectivo", monto=Decimal("20"), monto_recibido=Decimal("10")),
            PagoVentaCreate(metodo_pago="qr", monto=Decimal("20")),
            PagoVentaCreate(metodo_pago="tarjeta", monto=Decimal("20"), referencia="  "),
            PagoVentaCreate(metodo_pago="otro", monto=Decimal("20")),
        ]
        for pago in casos:
            with self.subTest(metodo=pago.metodo_pago):
                with self.assertRaises(HTTPException) as exc:
                    cashier._validar_pagos_cajero([pago], Decimal("20"))
                self.assertEqual(exc.exception.status_code, 400)


if __name__ == "__main__":
    unittest.main()
