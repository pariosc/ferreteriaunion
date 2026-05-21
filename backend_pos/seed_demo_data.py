"""
Genera datos masivos de demostracion para Saavedra Colors.

Ejemplo grande:
    source venv/bin/activate
    python seed_demo_data.py \
      --clients 200 \
      --products 500 \
      --entries 500 \
      --sales 10000 \
      --sessions 30

Todos los datos creados quedan marcados con un tag para identificarlos.
"""

from __future__ import annotations

import argparse
import random
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from uuid import uuid4

from sqlalchemy import text

from app.core.database import SessionLocal
from app.modules.auth.models import Usuario
from app.modules.inventory.models import (
    Almacen,
    Categoria,
    Compra,
    DetalleCompra,
    HistorialPrecio,
    MovimientoStock,
    Producto,
    Proveedor,
    Stock,
    Sucursal,
)
from app.modules.sales.models import Cliente, DetalleVenta, SesionCaja, Venta


TWOPLACES = Decimal("0.01")
THREEPLACES = Decimal("0.001")


def money(value: float | Decimal) -> Decimal:
    return Decimal(str(value)).quantize(TWOPLACES, rounding=ROUND_HALF_UP)


def qty(value: float | Decimal) -> Decimal:
    return Decimal(str(value)).quantize(THREEPLACES, rounding=ROUND_HALF_UP)


def rand_money(low: float, high: float) -> Decimal:
    return money(random.uniform(low, high))


def rand_qty(low: float, high: float) -> Decimal:
    return qty(random.uniform(low, high))


@dataclass
class SessionWindow:
    row: SesionCaja
    start: datetime
    end: datetime


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Carga masiva de datos demo")
    parser.add_argument("--clients", type=int, default=200)
    parser.add_argument("--products", type=int, default=500)
    parser.add_argument("--entries", type=int, default=500)
    parser.add_argument("--sales", type=int, default=10000)
    parser.add_argument("--sessions", type=int, default=30)
    parser.add_argument("--providers", type=int, default=40)
    parser.add_argument("--days", type=int, default=120)
    parser.add_argument("--batch-size", type=int, default=250)
    parser.add_argument("--username", default="admin")
    parser.add_argument("--tag", default=datetime.now().strftime("DEMO%Y%m%d%H%M%S"))
    parser.add_argument("--seed", type=int, default=42)
    return parser.parse_args()


def ensure_context(db, username: str) -> tuple[Usuario, Sucursal, Almacen, list[Categoria]]:
    user = db.query(Usuario).filter(Usuario.nombre_usuario == username, Usuario.esta_activo == True).first()
    if not user:
        user = db.query(Usuario).filter(Usuario.esta_activo == True).first()
    if not user:
        raise RuntimeError("No existe un usuario activo para registrar los datos demo")

    sucursal = db.query(Sucursal).filter(Sucursal.esta_activo == True).first()
    if not sucursal:
        raise RuntimeError("No existe una sucursal activa")

    almacen = db.query(Almacen).filter(Almacen.sucursal_id == sucursal.id, Almacen.esta_activo == True).first()
    if not almacen:
        raise RuntimeError("No existe un almacen activo para la sucursal elegida")

    categorias = db.query(Categoria).all()
    if not categorias:
        categorias = [
            Categoria(id=uuid4(), nombre="Latex", controlar_stock_default=True, color_pastel="#DBEAFE"),
            Categoria(id=uuid4(), nombre="Poliuretanos", controlar_stock_default=True, color_pastel="#FCE7F3"),
            Categoria(id=uuid4(), nombre="Accesorios", controlar_stock_default=True, color_pastel="#DCFCE7"),
            Categoria(id=uuid4(), nombre="Preparados", controlar_stock_default=False, color_pastel="#FEF3C7"),
        ]
        db.add_all(categorias)
        db.commit()

    return user, sucursal, almacen, categorias


def create_clients(db, tag: str, count: int) -> list[Cliente]:
    clients: list[Cliente] = []
    for idx in range(1, count + 1):
        clients.append(
            Cliente(
                id=uuid4(),
                nombre_completo=f"Cliente {tag} {idx:04d}",
                nit=f"{tag[-6:]}-{idx:04d}",
                telefono=f"7{idx % 10000000:07d}",
            )
        )
    db.add_all(clients)
    db.commit()
    return clients


def create_providers(db, tag: str, count: int) -> list[Proveedor]:
    providers: list[Proveedor] = []
    for idx in range(1, count + 1):
        providers.append(
            Proveedor(
                id=uuid4(),
                nombre=f"Proveedor {tag} {idx:03d}",
                nit=f"PR-{tag[-6:]}-{idx:03d}",
                telefono=f"6{idx % 10000000:07d}",
                esta_activo=True,
            )
        )
    db.add_all(providers)
    db.commit()
    return providers


def create_products(db, tag: str, count: int, user: Usuario, categories: list[Categoria], providers: list[Proveedor], almacen: Almacen) -> tuple[list[Producto], dict]:
    units = ["unidad", "L", "galon", "caja"]
    products: list[Producto] = []
    histories: list[HistorialPrecio] = []
    stocks: list[Stock] = []
    stock_map: dict = {}

    for idx in range(1, count + 1):
        categoria = random.choice(categories)
        proveedor = random.choice(providers)
        precio_compra = rand_money(15, 180)
        margen = Decimal(str(random.uniform(1.18, 1.55)))
        precio_venta = money(precio_compra * margen)
        controlar_stock = bool(getattr(categoria, "controlar_stock_default", True))
        producto = Producto(
            id=uuid4(),
            codigo=f"{tag}-P{idx:04d}",
            nombre=f"Producto Demo {tag} {idx:04d}",
            color=random.choice(["#E8000E", "#2563EB", "#16A34A", "#D97706", "#7C3AED"]),
            categoria_id=categoria.id,
            proveedor_id=proveedor.id,
            precio_compra=precio_compra,
            precio_venta=precio_venta,
            unidad=random.choice(units),
            stock_minimo=qty(random.randint(1, 10)),
            controlar_stock=controlar_stock,
            equivalencia_litros=qty(random.choice([0.25, 0.5, 1, 4])),
            esta_activo=True,
        )
        stock = Stock(id=uuid4(), producto_id=producto.id, almacen_id=almacen.id, cantidad=qty(0))
        stock_map[producto.id] = stock
        products.append(producto)
        stocks.append(stock)
        histories.append(
            HistorialPrecio(
                id=uuid4(),
                producto_id=producto.id,
                precio_compra=precio_compra,
                precio_venta=precio_venta,
                usuario_id=user.id,
            )
        )

    db.add_all(products)
    db.add_all(stocks)
    db.add_all(histories)
    db.commit()
    return products, stock_map


def create_entries(db, tag: str, count: int, user: Usuario, almacen: Almacen, products: list[Producto], providers: list[Proveedor], stock_map: dict, days: int) -> None:
    entries: list[Compra] = []
    details: list[DetalleCompra] = []
    moves: list[MovimientoStock] = []
    base_products = products.copy()

    for idx in range(1, count + 1):
        producto = base_products[idx - 1] if idx <= len(base_products) else random.choice(products)
        proveedor_id = producto.proveedor_id or random.choice(providers).id
        created_at = datetime.now() - timedelta(days=random.randint(1, max(days, 2)), hours=random.randint(0, 23))
        cantidad = rand_qty(80, 240)
        precio_unitario = money(Decimal(str(producto.precio_compra)) * Decimal(str(random.uniform(0.95, 1.10))))
        subtotal = money(cantidad * precio_unitario)
        stock = stock_map[producto.id]
        stock_before = qty(stock.cantidad)
        stock_after = qty(stock_before + cantidad)
        stock.cantidad = stock_after

        compra_id = uuid4()
        entries.append(
            Compra(
                id=compra_id,
                usuario_id=user.id,
                proveedor_id=proveedor_id,
                almacen_id=almacen.id,
                numero_factura=f"FAC-{tag}-{idx:05d}",
                total=subtotal,
                creado_en=created_at,
            )
        )
        details.append(
            DetalleCompra(
                id=uuid4(),
                compra_id=compra_id,
                producto_id=producto.id,
                cantidad=cantidad,
                precio_unitario=precio_unitario,
                subtotal=subtotal,
            )
        )
        moves.append(
            MovimientoStock(
                id=uuid4(),
                operacion_id=compra_id,
                tipo="entrada",
                ref_id=compra_id,
                producto_id=producto.id,
                almacen_id=almacen.id,
                cantidad=cantidad,
                precio_compra=precio_unitario,
                stock_antes=stock_before,
                stock_despues=stock_after,
                usuario_id=user.id,
                nota=f"Entrada demo {tag}",
                numero_operacion=f"ENT-{idx:05d}",
                proveedor_id=proveedor_id,
                numero_factura=f"FAC-{tag}-{idx:05d}",
                creado_en=created_at,
            )
        )

    db.add_all(entries)
    db.add_all(details)
    db.add_all(moves)
    db.commit()


def create_sessions(db, tag: str, count: int, user: Usuario, sucursal: Sucursal, days: int) -> list[SessionWindow]:
    sessions: list[SessionWindow] = []
    now = datetime.now()
    for idx in range(1, count + 1):
        day_offset = random.randint(0, max(days - 1, 0))
        start = (now - timedelta(days=day_offset)).replace(
            hour=random.randint(7, 10), minute=random.randint(0, 59), second=random.randint(0, 59), microsecond=0
        )
        end = start + timedelta(hours=random.randint(8, 12), minutes=random.randint(0, 59))
        session = SesionCaja(
            id=uuid4(),
            usuario_id=user.id,
            sucursal_id=sucursal.id,
            apertura_en=start,
            cierre_en=end,
            monto_apertura=rand_money(200, 1200),
            monto_real=money(0),
            estado="cerrada",
            nota_cierre=f"Sesion demo {tag} {idx:03d}",
        )
        sessions.append(SessionWindow(row=session, start=start, end=end))

    db.add_all([item.row for item in sessions])
    db.commit()
    return sessions


def weighted_products(products: list[Producto], stock_map: dict) -> list[Producto]:
    available = [p for p in products if qty(stock_map[p.id].cantidad) > qty(0)]
    return available if available else products


def next_sale_numbers(db, count: int) -> list[int]:
    rows = db.execute(text("SELECT nextval('venta_numero_seq') FROM generate_series(1, :n)"), {"n": count}).fetchall()
    return [int(row[0]) for row in rows]


def create_sales(
    db,
    tag: str,
    count: int,
    user: Usuario,
    sucursal: Sucursal,
    almacen: Almacen,
    clients: list[Cliente],
    products: list[Producto],
    stock_map: dict,
    sessions: list[SessionWindow],
    batch_size: int,
) -> None:
    pay_methods = ["efectivo", "qr", "transferencia", "tarjeta"]
    numbers = next_sale_numbers(db, count)
    sale_rows: list[Venta] = []
    detail_rows: list[DetalleVenta] = []
    move_rows: list[MovimientoStock] = []
    session_totals: dict = {item.row.id: Decimal("0.00") for item in sessions}
    created_sales = 0

    for idx in range(count):
        session_window = random.choice(sessions)
        sale_id = uuid4()
        created_at = session_window.start + timedelta(
            seconds=random.randint(0, max(int((session_window.end - session_window.start).total_seconds()), 1))
        )
        client = random.choice(clients)
        line_count = random.randint(1, 4)
        available_products = weighted_products(products, stock_map)
        if not available_products:
            break
        chosen = random.sample(available_products, k=min(line_count, len(available_products)))
        total = Decimal("0.00")

        line_items: list[DetalleVenta] = []
        line_moves: list[MovimientoStock] = []
        for producto in chosen:
            stock = stock_map[producto.id]
            available = qty(stock.cantidad)
            if available <= qty(0):
                continue
            line_qty = min(available, qty(random.randint(1, 3)))
            if line_qty <= qty(0):
                continue
            price = money(Decimal(str(producto.precio_venta)))
            cost = money(Decimal(str(producto.precio_compra)))
            subtotal = money(line_qty * price)
            before = qty(stock.cantidad)
            after = qty(before - line_qty)
            stock.cantidad = after
            total += subtotal
            line_items.append(
                DetalleVenta(
                    id=uuid4(),
                    venta_id=sale_id,
                    producto_id=producto.id,
                    cantidad=line_qty,
                    costo_unitario=cost,
                    precio_unitario=price,
                    subtotal=subtotal,
                    nota_adicional=f"Venta demo {tag}",
                )
            )
            line_moves.append(
                MovimientoStock(
                    id=uuid4(),
                    operacion_id=sale_id,
                    tipo="salida",
                    ref_id=sale_id,
                    producto_id=producto.id,
                    almacen_id=almacen.id,
                    cantidad=line_qty,
                    precio_compra=cost,
                    precio_venta=price,
                    stock_antes=before,
                    stock_despues=after,
                    usuario_id=user.id,
                    nota=f"Venta demo {tag} #{numbers[idx]}",
                    numero_operacion=f"VTA-{numbers[idx]}",
                    creado_en=created_at,
                )
            )

        if not line_items:
            continue

        sale_rows.append(
            Venta(
                id=sale_id,
                numero_nota=numbers[idx],
                sucursal_id=sucursal.id,
                usuario_id=user.id,
                almacen_id=almacen.id,
                cliente_id=client.id,
                sesion_caja_id=session_window.row.id,
                total=money(total),
                descuento=money(0),
                descuento_tipo="bs",
                metodo_pago=random.choice(pay_methods),
                anulada=False,
                creado_en=created_at,
            )
        )
        created_sales += 1
        detail_rows.extend(line_items)
        move_rows.extend(line_moves)
        session_totals[session_window.row.id] += money(total)

        if len(sale_rows) >= batch_size:
            db.add_all(sale_rows)
            db.add_all(detail_rows)
            db.add_all(move_rows)
            db.commit()
            sale_rows.clear()
            detail_rows.clear()
            move_rows.clear()

    if sale_rows:
        db.add_all(sale_rows)
        db.add_all(detail_rows)
        db.add_all(move_rows)
        db.commit()

    for item in sessions:
        item.row.monto_real = money(Decimal(str(item.row.monto_apertura)) + session_totals[item.row.id] + rand_money(-50, 50))
    db.commit()
    print(f"Ventas creadas realmente: {created_sales}")


def main() -> int:
    args = parse_args()
    random.seed(args.seed)
    db = SessionLocal()
    try:
        print(f"Tag: {args.tag}")
        user, sucursal, almacen, categories = ensure_context(db, args.username)
        print(f"Usuario: {user.nombre_usuario} | Sucursal: {sucursal.nombre} | Almacen: {almacen.nombre}")

        clients = create_clients(db, args.tag, args.clients)
        print(f"Clientes creados: {len(clients)}")

        providers = create_providers(db, args.tag, args.providers)
        print(f"Proveedores creados: {len(providers)}")

        products, stock_map = create_products(db, args.tag, args.products, user, categories, providers, almacen)
        print(f"Productos creados: {len(products)}")

        create_entries(db, args.tag, args.entries, user, almacen, products, providers, stock_map, args.days)
        print(f"Entradas/Compras creadas: {args.entries}")

        sessions = create_sessions(db, args.tag, args.sessions, user, sucursal, args.days)
        print(f"Sesiones de caja creadas: {len(sessions)}")

        create_sales(
            db,
            args.tag,
            args.sales,
            user,
            sucursal,
            almacen,
            clients,
            products,
            stock_map,
            sessions,
            args.batch_size,
        )
        print(f"Ventas solicitadas: {args.sales}")
        print("Carga demo completada")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
