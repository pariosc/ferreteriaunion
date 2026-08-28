"""
Pruebas integrales basicas para la API de Saavedra Colors.

Uso:
    source venv/bin/activate
    python test_api.py --username admin --password admin

Tambien acepta variables de entorno:
    TEST_API_BASE_URL
    TEST_API_USERNAME
    TEST_API_PASSWORD

Notas:
- Usa un usuario con permisos altos, idealmente admin.
- Crea datos de prueba (cliente, proveedor, producto, venta, etc.).
- El test de rate limiting es opcional porque ensucia el estado en memoria.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


PASS = 0
FAIL = 0
SKIP = 0


def ok(name: str, detail: str = "") -> None:
    global PASS
    PASS += 1
    suffix = f" [{detail}]" if detail else ""
    print(f"  [PASS] {name}{suffix}")


def fail(name: str, detail: str) -> None:
    global FAIL
    FAIL += 1
    print(f"  [FAIL] {name}: {detail}")


def skip(name: str, detail: str = "") -> None:
    global SKIP
    SKIP += 1
    suffix = f" [{detail}]" if detail else ""
    print(f"  [SKIP] {name}{suffix}")


def section(title: str) -> None:
    print(f"\n{'=' * 68}")
    print(title)
    print(f"{'=' * 68}")


def api(
    method: str,
    url: str,
    *,
    token: str = "",
    data: Any = None,
    form: bool = False,
    raw: bool = False,
    timeout: int = 15,
) -> Any:
    headers: dict[str, str] = {}
    body = None
    if data is not None:
        if form:
            headers["Content-Type"] = "application/x-www-form-urlencoded"
            body = urlencode(data).encode()
        else:
            headers["Content-Type"] = "application/json"
            body = json.dumps(data).encode()
    if token:
        headers["Authorization"] = f"Bearer {token}"

    req = Request(url, data=body, headers=headers, method=method)
    try:
        with urlopen(req, timeout=timeout) as resp:
            payload = resp.read()
            if raw:
                return payload
            if not payload:
                return None
            content_type = resp.headers.get("Content-Type", "")
            if "application/json" in content_type:
                return json.loads(payload)
            return payload
    except HTTPError as exc:
        detail = exc.read().decode(errors="replace")[:300]
        raise RuntimeError(f"HTTP {exc.code}: {detail}") from exc
    except Exception as exc:
        raise RuntimeError(str(exc)) from exc


@dataclass
class Context:
    base_url: str
    username: str
    password: str
    run_backup: bool = False
    run_rate_limit: bool = False
    token: str = ""
    me: dict[str, Any] = field(default_factory=dict)
    role_id: str | None = None
    user_id: str | None = None
    temp_password: str | None = None
    sucursal_id: str | None = None
    almacen_id: str | None = None
    provider_id: str | None = None
    product_id: str | None = None
    product_code: str | None = None
    stock_id: str | None = None
    client_id: str | None = None
    sale_id: str | None = None
    sale_number: int | None = None
    session_id: str | None = None
    session_opened_by_test: bool = False


def unique_tag() -> str:
    return str(int(time.time()))


def login(ctx: Context) -> bool:
    section("1. Login")
    try:
        data = api(
            "POST",
            f"{ctx.base_url}/auth/login",
            data={
                "username": ctx.username,
                "password": ctx.password,
                "grant_type": "password",
            },
            form=True,
        )
        ctx.token = data.get("access_token", "")
        if not ctx.token:
            fail("Login", f"Respuesta sin token: {data}")
            return False
        ok("Login", f"user={data.get('user', {}).get('username', ctx.username)}")
        return True
    except Exception as exc:
        fail("Login", str(exc))
        return False


def test_public_endpoints(ctx: Context) -> None:
    section("2. Publico y auth basica")
    try:
        health = api("GET", f"{ctx.base_url}/")
        if isinstance(health, dict) and health.get("status") == "online":
            ok("Health endpoint")
        else:
            fail("Health endpoint", str(health))
    except Exception as exc:
        fail("Health endpoint", str(exc))

    try:
        api("GET", f"{ctx.base_url}/auth/me")
        fail("/auth/me sin token", "Respondio sin bloquear")
    except RuntimeError as exc:
        if "401" in str(exc) or "403" in str(exc):
            ok("/auth/me sin token bloqueado")
        else:
            fail("/auth/me sin token", str(exc))


def bootstrap(ctx: Context) -> bool:
    section("3. Bootstrap")
    try:
        ctx.me = api("GET", f"{ctx.base_url}/auth/me", token=ctx.token)
        ok("Perfil actual", f"usuario={ctx.me.get('nombre_usuario')}")
    except Exception as exc:
        fail("Perfil actual", str(exc))
        return False

    try:
        sucursales = api("GET", f"{ctx.base_url}/auth/sucursales", token=ctx.token)
        if not sucursales:
            fail("Sucursales", "No hay sucursales")
            return False
        ctx.sucursal_id = str(sucursales[0]["id"])
        ok("Sucursales", f"count={len(sucursales)}")
    except Exception as exc:
        fail("Sucursales", str(exc))
        return False

    try:
        almacenes = api("GET", f"{ctx.base_url}/inventory/almacenes", token=ctx.token)
        almacen = next((a for a in almacenes if str(a.get("sucursal_id")) == ctx.sucursal_id), None)
        if not almacen:
            almacen = almacenes[0] if almacenes else None
        if not almacen:
            fail("Almacenes", "No hay almacenes")
            return False
        ctx.almacen_id = str(almacen["id"])
        ok("Almacenes", f"count={len(almacenes)}")
    except Exception as exc:
        fail("Almacenes", str(exc))
        return False

    try:
        permisos = api("GET", f"{ctx.base_url}/auth/permisos", token=ctx.token)
        ok("Permisos", f"count={len(permisos)}")
    except Exception as exc:
        fail("Permisos", str(exc))
        return False

    return True


def test_roles_and_users(ctx: Context) -> None:
    section("4. Roles y usuarios")
    try:
        roles = api("GET", f"{ctx.base_url}/auth/roles", token=ctx.token)
        permisos = api("GET", f"{ctx.base_url}/auth/permisos", token=ctx.token)
        wanted_codes = {
            "personas",
            "clientes",
            "inventario",
            "ventas",
            "caja",
            "reportes",
            "dashboard",
            "editar",
            "eliminar",
            "stock_ajustar",
            "caja_abrir",
            "caja_cerrar",
            "ventas_anular",
        }
        permiso_ids = [p["id"] for p in permisos if p.get("codigo") in wanted_codes]
        role_name = f"qa_role_{unique_tag()}"
        role = api(
            "POST",
            f"{ctx.base_url}/auth/roles",
            token=ctx.token,
            data={
                "nombre": role_name,
                "descripcion": "Rol temporal de pruebas API",
                "permisos": permiso_ids,
            },
        )
        ctx.role_id = str(role["id"])
        ok("Crear rol", role_name)

        role_updated = api(
            "PUT",
            f"{ctx.base_url}/auth/roles/{ctx.role_id}",
            token=ctx.token,
            data={
                "descripcion": "Rol temporal de pruebas API actualizado",
                "permisos": permiso_ids,
            },
        )
        if role_updated.get("descripcion"):
            ok("Actualizar rol")
        else:
            fail("Actualizar rol", str(role_updated))

        username = f"qa_user_{unique_tag()}"
        user = api(
            "POST",
            f"{ctx.base_url}/auth/usuarios",
            token=ctx.token,
            data={
                "nombre_usuario": username,
                "nombre_completo": "QA Usuario API",
                "correo": f"{username}@example.com",
                "telefono": "70000000",
                "direccion": "Pruebas API",
                "rol_id": ctx.role_id,
                "sucursal_id": ctx.sucursal_id,
            },
        )
        ctx.user_id = str(user["id"])
        ctx.temp_password = user.get("temp_password")
        ok("Crear usuario", username)

        reset = api(
            "POST",
            f"{ctx.base_url}/auth/usuarios/{ctx.user_id}/reset-password",
            token=ctx.token,
        )
        ctx.temp_password = reset.get("temp_password")
        if ctx.temp_password:
            ok("Reset password usuario")
        else:
            fail("Reset password usuario", str(reset))

        toggled = api(
            "PATCH",
            f"{ctx.base_url}/auth/usuarios/{ctx.user_id}/toggle-activo",
            token=ctx.token,
        )
        if toggled.get("esta_activo") is False:
            ok("Desactivar usuario")
        else:
            fail("Desactivar usuario", str(toggled))

        toggled_back = api(
            "PATCH",
            f"{ctx.base_url}/auth/usuarios/{ctx.user_id}/toggle-activo",
            token=ctx.token,
        )
        if toggled_back.get("esta_activo") is True:
            ok("Reactivar usuario")
        else:
            fail("Reactivar usuario", str(toggled_back))

        if ctx.temp_password:
            login_data = api(
                "POST",
                f"{ctx.base_url}/auth/login",
                data={
                    "username": username,
                    "password": ctx.temp_password,
                    "grant_type": "password",
                },
                form=True,
            )
            temp_token = login_data.get("access_token", "")
            if temp_token:
                ok("Login usuario temporal")
                api(
                    "POST",
                    f"{ctx.base_url}/auth/usuarios/{ctx.user_id}/cambiar-password",
                    token=temp_token,
                    data={"new_password": "Temp1234!Cambio"},
                )
                ok("Cambio de password propio")
            else:
                fail("Login usuario temporal", str(login_data))

        ok("Listar roles", f"count={len(roles)}")
    except Exception as exc:
        fail("Roles y usuarios", str(exc))


def test_inventory_flow(ctx: Context) -> None:
    section("5. Inventario")
    tag = unique_tag()
    try:
        categorias = api("GET", f"{ctx.base_url}/inventory/categorias", token=ctx.token)
        ok("Listar categorias", f"count={len(categorias)}")

        proveedor = api(
            "POST",
            f"{ctx.base_url}/inventory/proveedores",
            token=ctx.token,
            data={
                "nombre": f"Proveedor QA {tag}",
                "nit": f"QA-{tag}",
                "telefono": "71111111",
            },
        )
        ctx.provider_id = str(proveedor["id"])
        ok("Crear proveedor")

        proveedor = api(
            "PUT",
            f"{ctx.base_url}/inventory/proveedores/{ctx.provider_id}",
            token=ctx.token,
            data={"telefono": "72222222"},
        )
        if proveedor.get("telefono") == "72222222":
            ok("Actualizar proveedor")
        else:
            fail("Actualizar proveedor", str(proveedor))

        productos_antes = api("GET", f"{ctx.base_url}/inventory/productos", token=ctx.token)
        ok("Listar productos", f"count={len(productos_antes)}")

        ctx.product_code = f"QA-{tag}"
        producto = api(
            "POST",
            f"{ctx.base_url}/inventory/productos",
            token=ctx.token,
            data={
                "codigo": ctx.product_code,
                "nombre": f"Producto QA {tag}",
                "proveedor_id": ctx.provider_id,
                "precio_compra": "10.00",
                "precio_venta": "15.00",
                "unidad": "unidad",
                "stock_minimo": "1.00",
                "controlar_stock": True,
                "equivalencia_litros": 1.0,
            },
        )
        ctx.product_id = str(producto["id"])
        ok("Crear producto", ctx.product_code)

        producto = api(
            "PUT",
            f"{ctx.base_url}/inventory/productos/{ctx.product_id}",
            token=ctx.token,
            data={"precio_venta": "16.00"},
        )
        if str(producto.get("precio_venta")) in {"16.00", "16", "16.0"}:
            ok("Actualizar producto")
        else:
            fail("Actualizar producto", str(producto))

        stock = api(
            "POST",
            f"{ctx.base_url}/inventory/stock",
            token=ctx.token,
            data={
                "producto_id": ctx.product_id,
                "almacen_id": ctx.almacen_id,
                "cantidad": "8.00",
            },
        )
        ctx.stock_id = str(stock["id"])
        ok("Crear/Ajustar stock", f"cantidad={stock.get('cantidad')}")

        stock_detallado = api(
            "GET",
            f"{ctx.base_url}/inventory/stock/detallado?almacen_id={ctx.almacen_id}",
            token=ctx.token,
        )
        encontrado = next((s for s in stock_detallado if str(s.get("producto_id")) == ctx.product_id), None)
        if encontrado:
            ok("Ver stock detallado")
        else:
            fail("Ver stock detallado", "Producto de prueba no encontrado en stock")
    except Exception as exc:
        fail("Flujo inventario", str(exc))


def test_sales_flow(ctx: Context) -> None:
    section("6. Clientes, caja y ventas")
    tag = unique_tag()
    try:
        clientes = api("GET", f"{ctx.base_url}/sales/clientes", token=ctx.token)
        ok("Listar clientes", f"count={len(clientes)}")

        cliente = api(
            "POST",
            f"{ctx.base_url}/sales/clientes",
            token=ctx.token,
            data={
                "nombre_completo": f"Cliente QA {tag}",
                "nit": f"NIT-{tag}",
                "telefono": "73333333",
            },
        )
        ctx.client_id = str(cliente["id"])
        ok("Crear cliente")

        activa = api(
            "GET",
            f"{ctx.base_url}/sales/sesiones-caja/activa?sucursal_id={ctx.sucursal_id}",
            token=ctx.token,
        )
        if activa:
            ctx.session_id = str(activa["id"])
            ok("Sesion de caja reutilizada", ctx.session_id)
        else:
            sesion = api(
                "POST",
                f"{ctx.base_url}/sales/sesiones-caja",
                token=ctx.token,
                data={"sucursal_id": ctx.sucursal_id, "monto_apertura": "100.00"},
            )
            ctx.session_id = str(sesion["id"])
            ctx.session_opened_by_test = True
            ok("Abrir caja", ctx.session_id)

        movimiento = api(
            "POST",
            f"{ctx.base_url}/sales/movimientos-caja",
            token=ctx.token,
            data={
                "sesion_caja_id": ctx.session_id,
                "tipo": "ingreso",
                "monto": "5.00",
                "concepto": "Ingreso QA",
                "comprobante": "QA-COMP",
            },
        )
        if movimiento.get("id"):
            ok("Crear movimiento de caja")
        else:
            fail("Crear movimiento de caja", str(movimiento))

        venta = api(
            "POST",
            f"{ctx.base_url}/sales/ventas",
            token=ctx.token,
            data={
                "sucursal_id": ctx.sucursal_id,
                "almacen_id": ctx.almacen_id,
                "cliente_id": ctx.client_id,
                "total": "32.00",
                "descuento": "0.00",
                "descuento_tipo": "bs",
                "metodo_pago": "efectivo",
                "detalles": [
                    {
                        "producto_id": ctx.product_id,
                        "cantidad": "2.00",
                        "costo_unitario": "10.00",
                        "precio_unitario": "16.00",
                        "subtotal": "32.00",
                        "nota_adicional": "Venta QA",
                    }
                ],
            },
        )
        ctx.sale_id = str(venta["id"])
        ctx.sale_number = int(venta["numero_nota"])
        ok("Crear venta", f"nota={ctx.sale_number}")

        ventas = api("GET", f"{ctx.base_url}/sales/ventas", token=ctx.token)
        if isinstance(ventas, dict) and ventas.get("total") is not None:
            ok("Listar ventas", f"count={ventas.get('total')}")
        else:
            fail("Listar ventas", str(ventas))

        detalles = api("GET", f"{ctx.base_url}/sales/ventas/{ctx.sale_id}/detalles", token=ctx.token)
        if detalles and len(detalles) == 1:
            ok("Detalle de venta")
        else:
            fail("Detalle de venta", str(detalles))

        stock = api("GET", f"{ctx.base_url}/inventory/stock?almacen_id={ctx.almacen_id}", token=ctx.token)
        propio = next((s for s in stock if str(s.get("producto_id")) == ctx.product_id), None)
        if propio and Decimal(str(propio.get("cantidad"))) == Decimal("6.00"):
            ok("Descuento de stock por venta")
        else:
            fail("Descuento de stock por venta", str(propio))
    except Exception as exc:
        fail("Flujo ventas", str(exc))


def test_reports(ctx: Context) -> None:
    section("7. Dashboard y reportes")
    try:
        dashboard = api("GET", f"{ctx.base_url}/dashboard?period=month", token=ctx.token)
        if isinstance(dashboard, dict):
            ok("Dashboard")
        else:
            fail("Dashboard", str(dashboard))
    except Exception as exc:
        fail("Dashboard", str(exc))

    try:
        reporte_ventas = api("GET", f"{ctx.base_url}/reports/ventas", token=ctx.token)
        if isinstance(reporte_ventas, dict) and "total_ventas" in reporte_ventas:
            ok("Reporte ventas")
        else:
            fail("Reporte ventas", str(reporte_ventas))
    except Exception as exc:
        fail("Reporte ventas", str(exc))

    try:
        stock_bajo = api("GET", f"{ctx.base_url}/reports/stock/bajo?minimo=20", token=ctx.token)
        if isinstance(stock_bajo, list):
            ok("Reporte stock bajo", f"count={len(stock_bajo)}")
        else:
            fail("Reporte stock bajo", str(stock_bajo))
    except Exception as exc:
        fail("Reporte stock bajo", str(exc))

    if ctx.session_id:
        try:
            reporte_caja = api("GET", f"{ctx.base_url}/reports/caja/{ctx.session_id}", token=ctx.token)
            if isinstance(reporte_caja, dict) and "sesion_id" in reporte_caja:
                ok("Reporte corte caja")
            else:
                fail("Reporte corte caja", str(reporte_caja))
        except Exception as exc:
            fail("Reporte corte caja", str(exc))


def test_backup(ctx: Context) -> None:
    section("8. Backup")
    if not ctx.run_backup:
        skip("Backup", "usar --run-backup para ejecutarlo")
        return
    try:
        content = api("GET", f"{ctx.base_url}/config/backup", token=ctx.token, raw=True, timeout=60)
        if content:
            ok("Descargar backup", f"bytes={len(content)}")
        else:
            fail("Descargar backup", "Respuesta vacia")
    except Exception as exc:
        fail("Descargar backup", str(exc))


def test_rate_limit(ctx: Context) -> None:
    section("9. Rate limiting")
    if not ctx.run_rate_limit:
        skip("Rate limiting", "usar --run-rate-limit para ejecutarlo")
        return
    blocked = False
    for attempt in range(1, 7):
        try:
            api(
                "POST",
                f"{ctx.base_url}/auth/login",
                data={"username": "qa_no_existe", "password": "wrong", "grant_type": "password"},
                form=True,
            )
        except RuntimeError as exc:
            detail = str(exc)
            if "429" in detail:
                ok("Bloqueo por rate limit", f"intento={attempt}")
                blocked = True
                break
            if "401" in detail:
                continue
            fail("Rate limiting", detail)
            return
    if not blocked:
        fail("Rate limiting", "No se activo el bloqueo esperado")


def test_websocket(ctx: Context) -> None:
    section("10. WebSocket")
    try:
        from websockets.asyncio.client import connect as ws_connect
    except ImportError:
        skip("WebSocket", "instalar websockets para probarlo")
        return

    async def run() -> None:
        ws_url = ctx.base_url.replace("http://", "ws://").replace("https://", "wss://") + "/ws"
        async with ws_connect(ws_url, close_timeout=5):
            return

    try:
        asyncio.run(run())
        ok("Conexion WebSocket")
    except Exception as exc:
        fail("Conexion WebSocket", str(exc))


def cleanup(ctx: Context) -> None:
    section("11. Limpieza")

    if ctx.session_id and ctx.session_opened_by_test:
        try:
            cierre = api(
                "POST",
                f"{ctx.base_url}/sales/sesiones-caja/{ctx.session_id}/cerrar",
                token=ctx.token,
                data={"monto_real": "137.00", "nota": "Cierre QA"},
            )
            if cierre.get("estado") == "cerrada":
                ok("Cerrar caja de prueba")
            else:
                fail("Cerrar caja de prueba", str(cierre))
        except Exception as exc:
            fail("Cerrar caja de prueba", str(exc))
    elif ctx.session_id:
        skip("Cerrar caja", "se reutilizo una sesion existente")

    if ctx.stock_id:
        try:
            stock = api(
                "PUT",
                f"{ctx.base_url}/inventory/stock/{ctx.stock_id}",
                token=ctx.token,
                data={"cantidad": "0.00"},
            )
            if Decimal(str(stock.get("cantidad"))) == Decimal("0.00"):
                ok("Vaciar stock de prueba")
            else:
                fail("Vaciar stock de prueba", str(stock))
        except Exception as exc:
            fail("Vaciar stock de prueba", str(exc))

    if ctx.product_id:
        try:
            api("DELETE", f"{ctx.base_url}/inventory/productos/{ctx.product_id}", token=ctx.token)
            ok("Desactivar producto de prueba")
        except Exception as exc:
            fail("Desactivar producto de prueba", str(exc))

    if ctx.provider_id:
        try:
            api("DELETE", f"{ctx.base_url}/inventory/proveedores/{ctx.provider_id}", token=ctx.token)
            ok("Desactivar proveedor de prueba")
        except Exception as exc:
            fail("Desactivar proveedor de prueba", str(exc))

    if ctx.user_id:
        try:
            api("DELETE", f"{ctx.base_url}/auth/usuarios/{ctx.user_id}", token=ctx.token)
            ok("Eliminar usuario de prueba")
        except Exception as exc:
            fail("Eliminar usuario de prueba", str(exc))

    if ctx.role_id:
        try:
            api("DELETE", f"{ctx.base_url}/auth/roles/{ctx.role_id}", token=ctx.token)
            ok("Eliminar rol de prueba")
        except Exception as exc:
            fail("Eliminar rol de prueba", str(exc))


def parse_args() -> Context:
    parser = argparse.ArgumentParser(description="Pruebas integrales API Saavedra Colors")
    parser.add_argument("--base-url", default=os.getenv("TEST_API_BASE_URL", "http://localhost:9000"))
    parser.add_argument("--username", default=os.getenv("TEST_API_USERNAME", "admin"))
    parser.add_argument("--password", default=os.getenv("TEST_API_PASSWORD", "admin"))
    parser.add_argument("--run-backup", action="store_true", help="Ejecuta descarga de backup")
    parser.add_argument("--run-rate-limit", action="store_true", help="Ejecuta prueba de bloqueo de login")
    args = parser.parse_args()
    return Context(
        base_url=args.base_url.rstrip("/"),
        username=args.username,
        password=args.password,
        run_backup=args.run_backup,
        run_rate_limit=args.run_rate_limit,
    )


def main() -> int:
    ctx = parse_args()
    print("\nPruebas integrales API - Saavedra Colors")
    print(f"Base URL: {ctx.base_url}")
    print(f"Usuario: {ctx.username}")

    test_public_endpoints(ctx)
    if not login(ctx):
        print("\nNo se pudo autenticar. Abortando pruebas privadas.")
        return 1
    if not bootstrap(ctx):
        print("\nNo se pudo obtener el contexto minimo para seguir.")
        return 1

    test_roles_and_users(ctx)
    test_inventory_flow(ctx)
    test_sales_flow(ctx)
    test_reports(ctx)
    test_backup(ctx)
    test_rate_limit(ctx)
    test_websocket(ctx)
    cleanup(ctx)

    print(f"\n{'=' * 68}")
    print(f"RESULTADO: PASS={PASS} FAIL={FAIL} SKIP={SKIP}")
    print(f"{'=' * 68}")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
