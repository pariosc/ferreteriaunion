export interface SaleCorrectionDraft {
  venta_id: string;
  motivo: string;
  solicitud_id: string | null;
  sucursal_id: string;
  almacen_id: string | null;
  cliente: { id: string; nombre_completo: string; nit: string } | null;
  descuento: number | null;
  descuentoTipo: 'bs' | '%';
  metodoPago: string;
  detalles: Array<{
    producto_id: string;
    presentacion_id: string | null;
    cantidad: number;
    cantidad_presentacion: number;
    cantidad_base: number;
    precioUnitario: number;
    subtotal: number;
    nota_adicional: string;
    codigo_manual: string;
    producto_nombre: string;
    presentacion_nombre_snapshot: string;
    factor_unidad_base_snapshot: number;
    es_componente_auto: boolean;
    producto_principal_id: string | null;
    componente_desemparejado: boolean;
    ubicacion_id: string | null;
  }>;
}

/**
 * Conserva los datos comerciales de la venta original para que el POS pueda
 * abrirlos como borrador. La reversión se ejecuta recién al confirmar el cobro.
 */
export function buildSaleCorrectionDraft(
  venta: any,
  ventaId: string,
  motivo: string,
  solicitudId?: string | null,
): SaleCorrectionDraft {
  return {
    venta_id: ventaId,
    motivo,
    solicitud_id: solicitudId || null,
    sucursal_id: venta.sucursal_id || '',
    almacen_id: venta.almacen_id || null,
    cliente: venta.cliente_id
      ? {
          id: venta.cliente_id,
          nombre_completo: venta.cliente_nombre || 'Cliente',
          nit: venta.cliente_nit || '',
        }
      : null,
    descuento: venta.descuento === null || venta.descuento === undefined
      ? null
      : Number(venta.descuento),
    descuentoTipo: venta.descuento_tipo === '%' ? '%' : 'bs',
    metodoPago: venta.metodo_pago || 'efectivo',
    detalles: (venta.detalles || []).map((detalle: any) => ({
      producto_id: detalle.producto_id,
      presentacion_id: detalle.presentacion_id || null,
      cantidad: Number(detalle.cantidad_presentacion ?? detalle.cantidad ?? 0),
      cantidad_presentacion: Number(detalle.cantidad_presentacion ?? detalle.cantidad ?? 0),
      cantidad_base: Number(detalle.cantidad_base ?? detalle.cantidad ?? 0),
      precioUnitario: Number(detalle.precio_unitario ?? 0),
      subtotal: Number(detalle.subtotal ?? 0),
      nota_adicional: detalle.nota_adicional || '',
      codigo_manual: detalle.producto_codigo_snapshot || detalle.producto_codigo || detalle.codigo_manual || '',
      producto_nombre: detalle.producto_nombre_snapshot || detalle.producto_nombre || '',
      presentacion_nombre_snapshot: detalle.presentacion_nombre_snapshot || '',
      factor_unidad_base_snapshot: Number(detalle.factor_unidad_base_snapshot ?? 1),
      es_componente_auto: detalle.es_componente_auto === true,
      producto_principal_id: detalle.producto_principal_id || null,
      componente_desemparejado: detalle.componente_desemparejado === true,
      ubicacion_id: detalle.ubicacion_id || null,
    })),
  };
}
