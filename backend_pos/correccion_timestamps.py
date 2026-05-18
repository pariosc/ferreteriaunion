"""
Script de corrección de timestamps en ventas.
Convierte ventas cuyo creado_en quedó desplazado +1 día (por timezone UTC vs Bolivia UTC-4)
al rango de fecha correcto.

用法: python correccion_timestamps.py [--dry-run] [--force]
  --dry-run  : Solo muestra qué cambiaría (no modifica la BD)
  --force    : Ejecuta los cambios en la BD
  Sin args   : Muestra preview y pide confirmación
"""

import sys
from datetime import timedelta

TZ_NAME = "America/La_Paz"
INTERVAL_MIN = timedelta(hours=16)
INTERVAL_MAX = timedelta(hours=28)

from zoneinfo import ZoneInfo

try:
    from zoneinfo import ZoneInfo
    TZ = ZoneInfo(TZ_NAME)
except Exception:
    from datetime import datetime, timezone, timedelta as td
    class FixedTZ:
        def utcoffset(self, dt): return td(hours=-4)
        def tzname(self, dt): return "-04:00"
        def dst(self, dt): return td(0)
        def localize(self, dt): return dt.replace(tzinfo=FixedTZ())
    TZ = FixedTZ()

sys.path.insert(0, "/home/oscar/Escritorio/saavedracolors/backend_pos")
from app.core.database import SessionLocal
from app.modules.sales.models import Venta


def main():
    dry_run = '--dry-run' in sys.argv
    force = '--force' in sys.argv

    db = SessionLocal()

    try:
        ventas = db.query(Venta).order_by(Venta.creado_en).all()
        total = len(ventas)
        corrigio = 0

        print(f"\n{'='*70}")
        print(f"  CORRECCIÓN DE TIMESTAMPS DE VENTAS")
        print(f"{'='*70}")
        print(f"  Zona horaria  : {TZ_NAME} (UTC-4)")
        print(f"  Registros     : {total}")
        print(f"  Modo          : {'DRY-RUN (sin cambios)' if dry_run else 'EJECUCIÓN REAL'}")
        print(f"{'='*70}\n")

        for v in ventas:
            if not v.creado_en:
                continue

            ce = v.creado_en

            if hasattr(ce, 'tzinfo') and ce.tzinfo is not None:
                naive_utc = ce.replace(tzinfo=None)
            else:
                naive_utc = ce

            local_dt = naive_utc - timedelta(hours=4)
            diff = abs(local_dt.date() - ce.date()) if hasattr(ce, 'date') else None

            if diff and diff >= timedelta(days=1):
                hora_utc = ce.strftime('%H:%M')
                fecha_utc = ce.strftime('%Y-%m-%d')
                fecha_local = local_dt.strftime('%Y-%m-%d %H:%M')
                delta = ce - naive_utc

                if INTERVAL_MIN <= delta <= INTERVAL_MAX:
                    nuevo_utc = ce - timedelta(days=1)

                    print(f"  Venta #{v.numero_nota:4d} | UTC: {fecha_utc} {hora_utc} | Local: {fecha_local}")
                    print(f"         → Será corregido a: {nuevo_utc.strftime('%Y-%m-%d %H:%M:%S')} UTC")
                    print()

                    if not dry_run:
                        v.creado_en = nuevo_utc
                        db.add(v)
                    corrigio += 1

        print(f"{'='*70}")
        print(f"  Resumen: {corrigio} de {total} ventas requieren corrección")
        print(f"{'='*70}\n")

        if corrigio > 0:
            if dry_run:
                print(">>> Ejecuta con --force para aplicar los cambios.")
            else:
                if force:
                    db.commit()
                    print(f"✔ {corrigio} ventas corregidas y guardadas.")
                else:
                    resp = input("¿Aplicar cambios? [s/N]: ").strip().lower()
                    if resp == 's':
                        db.commit()
                        print(f"✔ {corrigio} ventas corregidas y guardadas.")
                    else:
                        db.rollback()
                        print("✘ Operación cancelada.")
        else:
            print("✔ No se encontró ningún registro con desfase de fecha.")

    finally:
        db.close()


if __name__ == '__main__':
    main()