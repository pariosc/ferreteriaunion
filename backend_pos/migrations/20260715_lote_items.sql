-- Migration: Restructurar lotes → lote_items (header + items)
-- Ejecutar con: psql -h localhost -U postgres -d saavedracolors -f 20260715_lote_items.sql

BEGIN;

-- 1. Crear tabla lote_items
CREATE TABLE IF NOT EXISTS lote_items (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    lote_id UUID NOT NULL REFERENCES lotes(id) ON DELETE CASCADE,
    producto_id UUID NOT NULL REFERENCES productos(id),
    costo_unitario NUMERIC(12,2) NOT NULL,
    precio_venta NUMERIC(12,2),
    cantidad_original NUMERIC(12,3) NOT NULL,
    cantidad_restante NUMERIC(12,3) NOT NULL,
    compra_id UUID REFERENCES compras(id),
    fecha_vencimiento TIMESTAMP
);

CREATE INDEX IF NOT EXISTS ix_lote_items_lote_id ON lote_items(lote_id);
CREATE INDEX IF NOT EXISTS ix_lote_items_producto_id ON lote_items(producto_id);

-- 2. Migrar datos existentes: cada lote actual → 1 item
INSERT INTO lote_items (lote_id, producto_id, costo_unitario, precio_venta, cantidad_original, cantidad_restante, compra_id, fecha_vencimiento)
SELECT id, producto_id, costo_unitario, precio_venta, cantidad_original, cantidad_restante, compra_id, fecha_vencimiento
FROM lotes;

-- 3. Limpiar tabla detalle_venta_lotes (vacía según el usuario)
TRUNCATE TABLE detalle_venta_lotes;

-- 4. Recrear detalle_venta_lotes con FK a lote_items
ALTER TABLE detalle_venta_lotes DROP CONSTRAINT IF EXISTS detalle_venta_lotes_lote_id_fkey;
DROP INDEX IF EXISTS ix_detalle_venta_lotes_lote_id;
ALTER TABLE detalle_venta_lotes RENAME COLUMN lote_id TO lote_item_id;
ALTER TABLE detalle_venta_lotes ADD CONSTRAINT detalle_venta_lotes_lote_item_id_fkey
    FOREIGN KEY (lote_item_id) REFERENCES lote_items(id);
CREATE INDEX IF NOT EXISTS ix_detalle_venta_lotes_lote_item_id ON detalle_venta_lotes(lote_item_id);

-- 5. Actualizar detalle_compras
ALTER TABLE detalle_compras ADD COLUMN IF NOT EXISTS lote_item_id UUID REFERENCES lote_items(id);

-- 6. Actualizar movimientos_stock
ALTER TABLE movimientos_stock ADD COLUMN IF NOT EXISTS lote_item_id UUID REFERENCES lote_items(id);

-- 7. Remover columnas obsoletas de lotes (header)
ALTER TABLE lotes DROP COLUMN producto_id,
                  DROP COLUMN costo_unitario,
                  DROP COLUMN precio_venta,
                  DROP COLUMN cantidad_original,
                  DROP COLUMN cantidad_restante,
                  DROP COLUMN compra_id,
                  DROP COLUMN fecha_vencimiento;

ALTER TABLE lotes ADD COLUMN IF NOT EXISTS nota TEXT;

-- 8. Recrear índices
DROP INDEX IF EXISTS ix_lotes_producto_almacen_creado;
CREATE INDEX IF NOT EXISTS ix_lotes_almacen_id ON lotes(almacen_id);
CREATE INDEX IF NOT EXISTS ix_lotes_creado_en ON lotes(creado_en);

COMMIT;
