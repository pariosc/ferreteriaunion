interface ProductoProveedorFilterable {
  proveedor_id?: string | null;
  proveedores?: Array<{ proveedor_id: string; esta_activo?: boolean }>;
}

export function proveedorIdsDeProducto(producto?: ProductoProveedorFilterable | null): string[] {
  if (!producto) return [];
  const ids = (producto.proveedores || [])
    .filter(item => item.esta_activo !== false)
    .map(item => item.proveedor_id);
  if (!ids.length && producto.proveedor_id) ids.push(producto.proveedor_id);
  return [...new Set(ids)];
}

export function coincideFiltroProveedor(
  producto: ProductoProveedorFilterable | undefined,
  filtro: string,
): boolean {
  if (filtro === 'todos') return true;
  const ids = proveedorIdsDeProducto(producto);
  return filtro === 'sin' ? ids.length === 0 : ids.includes(filtro);
}
