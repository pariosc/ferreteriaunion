import { buildSaleCorrectionDraft } from './sale-correction';

describe('buildSaleCorrectionDraft', () => {
  it('conserva presentación, cantidades, precio, ubicación y metadatos de componentes', () => {
    const draft = buildSaleCorrectionDraft({
      sucursal_id: 'sucursal-1',
      almacen_id: 'almacen-1',
      cliente_id: 'cliente-1',
      cliente_nombre: 'Cliente Prueba',
      cliente_nit: '123',
      descuento: '5.50',
      descuento_tipo: '%',
      metodo_pago: 'qr',
      detalles: [{
        producto_id: 'producto-1',
        presentacion_id: 'presentacion-1',
        cantidad: '2',
        cantidad_presentacion: '2',
        cantidad_base: '24',
        precio_unitario: '18.75',
        subtotal: '37.50',
        nota_adicional: 'Sin rayas',
        producto_codigo_snapshot: 'P-001',
        producto_nombre_snapshot: 'Producto histórico',
        presentacion_nombre_snapshot: 'Caja x12',
        factor_unidad_base_snapshot: '12',
        es_componente_auto: true,
        producto_principal_id: 'principal-1',
        componente_desemparejado: true,
        ubicacion_id: 'ubicacion-1',
      }],
    }, 'venta-1', 'Precio incorrecto', 'solicitud-1');

    expect(draft).toEqual(expect.objectContaining({
      venta_id: 'venta-1',
      motivo: 'Precio incorrecto',
      solicitud_id: 'solicitud-1',
      sucursal_id: 'sucursal-1',
      almacen_id: 'almacen-1',
      cliente: { id: 'cliente-1', nombre_completo: 'Cliente Prueba', nit: '123' },
      descuento: 5.5,
      descuentoTipo: '%',
      metodoPago: 'qr',
    }));
    expect(draft.detalles[0]).toEqual(expect.objectContaining({
      producto_id: 'producto-1',
      presentacion_id: 'presentacion-1',
      cantidad: 2,
      cantidad_presentacion: 2,
      cantidad_base: 24,
      precioUnitario: 18.75,
      subtotal: 37.5,
      codigo_manual: 'P-001',
      producto_nombre: 'Producto histórico',
      factor_unidad_base_snapshot: 12,
      es_componente_auto: true,
      producto_principal_id: 'principal-1',
      componente_desemparejado: true,
      ubicacion_id: 'ubicacion-1',
    }));
  });

  it('usa valores seguros cuando la venta no tiene cliente ni snapshots', () => {
    const draft = buildSaleCorrectionDraft({
      sucursal_id: 'sucursal-1',
      detalles: [{
        producto_id: 'producto-1',
        cantidad: 3,
        precio_unitario: 10,
        subtotal: 30,
        producto_codigo: 'P-001',
        producto_nombre: 'Producto actual',
      }],
    }, 'venta-1', 'Cantidad incorrecta');

    expect(draft.cliente).toBeNull();
    expect(draft.descuento).toBeNull();
    expect(draft.descuentoTipo).toBe('bs');
    expect(draft.metodoPago).toBe('efectivo');
    expect(draft.detalles[0]).toEqual(expect.objectContaining({
      cantidad: 3,
      cantidad_presentacion: 3,
      cantidad_base: 3,
      codigo_manual: 'P-001',
      producto_nombre: 'Producto actual',
      factor_unidad_base_snapshot: 1,
    }));
  });
});
