import { parsePurchaseEntryRows } from './purchase-entry-import';
import * as XLSX from 'xlsx';

describe('parsePurchaseEntryRows', () => {
  const products = [{
    id: 'product-1',
    codigo: 'P-001',
    codigo_barras: '10001',
    nombre: 'Martillo',
    precio_venta: 35,
    proveedor_id: 'supplier-1',
    controlar_stock: true,
    esta_activo: true,
    presentaciones: [
      { id: 'unit-1', nombre: 'Unidad', abreviatura: 'UN', factor_unidad_base: 1, permite_compra: true, esta_activo: true, es_base: true },
      { id: 'box-1', nombre: 'Caja x12', abreviatura: 'CJ', codigo_barras: '20001', factor_unidad_base: 12, permite_compra: true, esta_activo: true },
    ],
  }];

  it('reconoce encabezados flexibles y números con coma decimal', () => {
    const result = parsePurchaseEntryRows([
      { 'Código': 'P-001', Cantidad: '2,5', 'Precio de compra': 'Bs 10,50' },
    ], products);

    expect(result.issues).toEqual([]);
    expect(result.validRows[0]).toEqual(expect.objectContaining({
      cantidad: 2.5,
      precioCompra: 10.5,
      presentacion: expect.objectContaining({ id: 'unit-1' }),
    }));
  });

  it('resuelve producto y presentación por el código de barras de la presentación', () => {
    const result = parsePurchaseEntryRows([
      { codigo: '20001', cantidad: 3, precio_compra: 120 },
    ], products);

    expect(result.issues).toEqual([]);
    expect(result.validRows[0].producto.id).toBe('product-1');
    expect(result.validRows[0].presentacion?.id).toBe('box-1');
  });

  it('permite seleccionar una presentación por nombre', () => {
    const result = parsePurchaseEntryRows([
      { codigo: 'P-001', cantidad: 3, precio_compra: 120, presentacion: 'cája x12' },
    ], products);

    expect(result.issues).toEqual([]);
    expect(result.validRows[0].presentacion?.id).toBe('box-1');
  });

  it('informa las columnas obligatorias ausentes', () => {
    const result = parsePurchaseEntryRows([
      { producto: 'P-001', unidades_recibidas: 2 },
    ], products);

    expect(result.validRows).toEqual([]);
    expect(result.missingHeaders).toEqual(['codigo', 'cantidad', 'precio_compra']);
  });

  it('procesa correctamente una hoja Excel después de escribirla y volverla a leer', () => {
    const sheet = XLSX.utils.aoa_to_sheet([
      ['codigo', 'cantidad', 'precio_compra', 'presentacion'],
      ['P-001', 4, 22.5, 'UN'],
    ]);
    const workbook = XLSX.utils.book_new();
    XLSX.utils.book_append_sheet(workbook, sheet, 'Entradas');
    const binary = XLSX.write(workbook, { type: 'array', bookType: 'xlsx' });
    const parsedWorkbook = XLSX.read(binary, { type: 'array' });
    const rows = XLSX.utils.sheet_to_json<Record<string, unknown>>(parsedWorkbook.Sheets['Entradas'], { defval: '' });

    const result = parsePurchaseEntryRows(rows, products);

    expect(result.issues).toEqual([]);
    expect(result.validRows[0]).toEqual(expect.objectContaining({ cantidad: 4, precioCompra: 22.5 }));
    expect(result.validRows[0].presentacion?.id).toBe('unit-1');
  });

  it('rechaza filas incompletas, productos inexistentes y valores no positivos', () => {
    const result = parsePurchaseEntryRows([
      { codigo: '', cantidad: 1, precio_compra: 10 },
      { codigo: 'NO-EXISTE', cantidad: 1, precio_compra: 10 },
      { codigo: 'P-001', cantidad: 0, precio_compra: 10 },
      { codigo: 'P-001', cantidad: 1, precio_compra: '' },
    ], products);

    expect(result.validRows).toEqual([]);
    expect(result.issues.map(issue => issue.message)).toEqual([
      'Falta el código del producto',
      'No existe un producto con el código "NO-EXISTE"',
      'La cantidad debe ser mayor a cero',
      'El precio de compra debe ser mayor a cero',
    ]);
  });
});
