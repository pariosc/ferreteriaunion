export interface PurchaseEntryPresentationLike {
  id: string;
  nombre: string;
  abreviatura?: string | null;
  codigo_barras?: string | null;
  factor_unidad_base: number;
  permite_compra?: boolean;
  esta_activo?: boolean;
  es_base?: boolean;
}

export interface PurchaseEntryProductLike {
  id: string;
  codigo: string;
  codigo_barras?: string | null;
  nombre: string;
  precio_venta?: number | null;
  precio_venta_minimo?: number | null;
  proveedor_id?: string | null;
  controlar_stock?: boolean;
  esta_activo?: boolean;
  presentaciones?: PurchaseEntryPresentationLike[];
}

export interface ImportedPurchaseEntryRow {
  rowNumber: number;
  producto: PurchaseEntryProductLike;
  presentacion: PurchaseEntryPresentationLike | null;
  cantidad: number;
  precioCompra: number;
}

export interface PurchaseEntryImportIssue {
  rowNumber: number;
  code: string;
  message: string;
}

export interface PurchaseEntryParseResult {
  totalRows: number;
  validRows: ImportedPurchaseEntryRow[];
  issues: PurchaseEntryImportIssue[];
  missingHeaders: string[];
}

const HEADER_ALIASES = {
  codigo: ['codigo', 'codigo_producto', 'cod_producto', 'code', 'sku', 'codigo_de_barras', 'codigo_barras'],
  cantidad: ['cantidad', 'cantidad_compra', 'cant', 'qty', 'unidades'],
  precioCompra: ['precio_compra', 'precio_compra_bs', 'precio_de_compra', 'precio_de_compra_bs', 'p_compra', 'costo', 'costo_compra', 'costo_unitario', 'precio'],
  presentacion: ['presentacion', 'unidad_compra', 'formato', 'empaque'],
};

export function normalizePurchaseEntryHeader(value: unknown): string {
  return String(value ?? '')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '_')
    .replace(/^_+|_+$/g, '');
}

function normalizeCode(value: unknown): string {
  return String(value ?? '').trim().toLowerCase();
}

function readAliasedValue(row: Record<string, unknown>, aliases: string[]): unknown {
  for (const alias of aliases) {
    if (Object.prototype.hasOwnProperty.call(row, alias)) return row[alias];
  }
  return undefined;
}

function parseLocalizedNumber(value: unknown): number | null {
  if (typeof value === 'number') return Number.isFinite(value) ? value : null;
  let text = String(value ?? '').trim();
  if (!text) return null;

  text = text.replace(/\s+/g, '').replace(/^(bs\.?|bob)/i, '');
  const lastComma = text.lastIndexOf(',');
  const lastDot = text.lastIndexOf('.');
  if (lastComma >= 0 && lastDot >= 0) {
    text = lastComma > lastDot
      ? text.replace(/\./g, '').replace(',', '.')
      : text.replace(/,/g, '');
  } else if (lastComma >= 0) {
    text = text.replace(',', '.');
  }

  const parsed = Number(text);
  return Number.isFinite(parsed) ? parsed : null;
}

function purchasePresentations(product: PurchaseEntryProductLike): PurchaseEntryPresentationLike[] {
  return (product.presentaciones || []).filter(
    presentation => presentation.esta_activo !== false && presentation.permite_compra !== false,
  );
}

function resolveProductAndPresentation(
  rawCode: unknown,
  products: PurchaseEntryProductLike[],
): { producto: PurchaseEntryProductLike; presentacion: PurchaseEntryPresentationLike | null } | null {
  const code = normalizeCode(rawCode);
  if (!code) return null;

  const product = products.find(item =>
    normalizeCode(item.codigo) === code || normalizeCode(item.codigo_barras) === code,
  );
  if (product) return { producto: product, presentacion: null };

  for (const item of products) {
    const presentation = purchasePresentations(item).find(
      candidate => normalizeCode(candidate.codigo_barras) === code,
    );
    if (presentation) return { producto: item, presentacion: presentation };
  }
  return null;
}

function resolvePresentation(
  product: PurchaseEntryProductLike,
  rawPresentation: unknown,
  presentationFromCode: PurchaseEntryPresentationLike | null,
): PurchaseEntryPresentationLike | null | undefined {
  const presentations = purchasePresentations(product);
  const requested = normalizeCode(rawPresentation);
  if (requested) {
    return presentations.find(item =>
      normalizeCode(item.id) === requested
      || normalizePurchaseEntryHeader(item.nombre) === normalizePurchaseEntryHeader(rawPresentation)
      || normalizePurchaseEntryHeader(item.abreviatura) === normalizePurchaseEntryHeader(rawPresentation)
      || normalizeCode(item.codigo_barras) === requested,
    );
  }
  if (presentationFromCode) return presentationFromCode;
  return presentations.find(item => item.es_base) || presentations[0] || null;
}

export function parsePurchaseEntryRows(
  sourceRows: Record<string, unknown>[],
  products: PurchaseEntryProductLike[],
): PurchaseEntryParseResult {
  const validRows: ImportedPurchaseEntryRow[] = [];
  const issues: PurchaseEntryImportIssue[] = [];
  let totalRows = 0;
  const headers = new Set(sourceRows.flatMap(row => Object.keys(row).map(normalizePurchaseEntryHeader)));
  const missingHeaders = [
    [HEADER_ALIASES.codigo, 'codigo'],
    [HEADER_ALIASES.cantidad, 'cantidad'],
    [HEADER_ALIASES.precioCompra, 'precio_compra'],
  ].filter(([aliases]) => !(aliases as string[]).some(alias => headers.has(alias)))
    .map(([, label]) => label as string);

  if (missingHeaders.length > 0) {
    return { totalRows, validRows, issues, missingHeaders };
  }

  sourceRows.forEach((sourceRow, index) => {
    const row = Object.entries(sourceRow).reduce<Record<string, unknown>>((normalized, [header, value]) => {
      normalized[normalizePurchaseEntryHeader(header)] = value;
      return normalized;
    }, {});
    const rawCode = readAliasedValue(row, HEADER_ALIASES.codigo);
    const rawQuantity = readAliasedValue(row, HEADER_ALIASES.cantidad);
    const rawPurchasePrice = readAliasedValue(row, HEADER_ALIASES.precioCompra);
    const rawPresentation = readAliasedValue(row, HEADER_ALIASES.presentacion);

    if (![rawCode, rawQuantity, rawPurchasePrice, rawPresentation].some(value => String(value ?? '').trim())) return;

    totalRows += 1;
    const rowNumber = index + 2;
    const code = String(rawCode ?? '').trim();
    if (!code) {
      issues.push({ rowNumber, code: '', message: 'Falta el código del producto' });
      return;
    }

    const resolved = resolveProductAndPresentation(rawCode, products);
    if (!resolved) {
      issues.push({ rowNumber, code, message: `No existe un producto con el código "${code}"` });
      return;
    }
    if (resolved.producto.esta_activo === false) {
      issues.push({ rowNumber, code, message: `El producto "${resolved.producto.nombre}" está inactivo` });
      return;
    }
    if (resolved.producto.controlar_stock === false) {
      issues.push({ rowNumber, code, message: `El producto "${resolved.producto.nombre}" no controla stock` });
      return;
    }

    const quantity = parseLocalizedNumber(rawQuantity);
    if (quantity === null || quantity <= 0) {
      issues.push({ rowNumber, code, message: 'La cantidad debe ser mayor a cero' });
      return;
    }
    const purchasePrice = parseLocalizedNumber(rawPurchasePrice);
    if (purchasePrice === null || purchasePrice <= 0) {
      issues.push({ rowNumber, code, message: 'El precio de compra debe ser mayor a cero' });
      return;
    }

    const presentation = resolvePresentation(resolved.producto, rawPresentation, resolved.presentacion);
    if (presentation === undefined) {
      issues.push({
        rowNumber,
        code,
        message: `La presentación "${String(rawPresentation).trim()}" no está disponible para compra`,
      });
      return;
    }

    validRows.push({
      rowNumber,
      producto: resolved.producto,
      presentacion: presentation,
      cantidad: quantity,
      precioCompra: purchasePrice,
    });
  });

  return { totalRows, validRows, issues, missingHeaders };
}
