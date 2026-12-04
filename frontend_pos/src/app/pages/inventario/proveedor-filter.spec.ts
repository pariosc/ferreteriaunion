import { describe, expect, it } from 'vitest';
import { coincideFiltroProveedor, proveedorIdsDeProducto } from './proveedor-filter';

describe('filtro de proveedor en inventario', () => {
  it('filtra por cualquiera de los proveedores activos asignados', () => {
    const producto = {
      proveedor_id: 'principal',
      proveedores: [
        { proveedor_id: 'principal', esta_activo: true },
        { proveedor_id: 'secundario', esta_activo: true },
      ],
    };
    expect(coincideFiltroProveedor(producto, 'principal')).toBe(true);
    expect(coincideFiltroProveedor(producto, 'secundario')).toBe(true);
    expect(coincideFiltroProveedor(producto, 'otro')).toBe(false);
  });

  it('ignora asignaciones inactivas y reconoce el producto sin proveedor', () => {
    expect(proveedorIdsDeProducto({
      proveedores: [{ proveedor_id: 'inactivo', esta_activo: false }],
    })).toEqual([]);
    expect(coincideFiltroProveedor({ proveedores: [] }, 'sin')).toBe(true);
    expect(coincideFiltroProveedor({ proveedor_id: 'proveedor-1' }, 'sin')).toBe(false);
  });

  it('conserva el filtro general de todos los proveedores', () => {
    expect(coincideFiltroProveedor(undefined, 'todos')).toBe(true);
  });
});
