import { normalizarTexto } from '../../utils/normalizar-texto';

export const POS_ALL_CATEGORIES = 'todos';
export const POS_UNCATEGORIZED = '__sin_categoria__';

export interface PosCategoryOption {
  id: string;
  nombre: string;
  padre_id?: string | null;
  color?: string | null;
  cantidad: number;
  ventas_90d?: number;
}

export function posCategorySalesTotals(categories: PosCategoryOption[]): Map<string, number> {
  const totals = new Map(categories.map(category => [category.id, Math.max(0, Number(category.ventas_90d) || 0)]));
  for (const category of categories) {
    if (category.padre_id && totals.has(category.padre_id)) {
      totals.set(category.padre_id, (totals.get(category.padre_id) || 0) + (Number(category.ventas_90d) || 0));
    }
  }
  return totals;
}

export function sortPosCategorySuggestions(
  categories: PosCategoryOption[],
  salesTotals: Map<string, number> = posCategorySalesTotals(categories),
): PosCategoryOption[] {
  return [...categories].sort((a, b) => {
    const salesDiff = (salesTotals.get(b.id) || 0) - (salesTotals.get(a.id) || 0);
    if (salesDiff) return salesDiff;
    return a.nombre.localeCompare(b.nombre, 'es', { sensitivity: 'base' });
  });
}

export function posCategoryRoots(categories: PosCategoryOption[]): PosCategoryOption[] {
  const salesTotals = posCategorySalesTotals(categories);
  return sortPosCategorySuggestions(categories.filter(category => !category.padre_id && category.cantidad > 0), salesTotals);
}

export function posCategoryChildren(categories: PosCategoryOption[], rootId: string): PosCategoryOption[] {
  const salesTotals = posCategorySalesTotals(categories);
  return sortPosCategorySuggestions(categories.filter(category => category.padre_id === rootId && category.cantidad > 0), salesTotals);
}

export interface PosStockSortableProduct {
  nombre: string;
  controlar_stock?: boolean;
  stock?: number;
}

/** Productos con stock disponible (o sin control de stock) van primero;
 * dentro de cada grupo se conserva la relevancia de búsqueda y luego un orden estable. */
export function sortPosProductsByAvailability<T extends PosStockSortableProduct>(
  products: T[],
  relevance?: (product: T) => number,
): T[] {
  return [...products].sort((a, b) => {
    const availableA = a.controlar_stock === false || Number(a.stock || 0) > 0;
    const availableB = b.controlar_stock === false || Number(b.stock || 0) > 0;
    if (availableA !== availableB) return availableA ? -1 : 1;
    if (relevance) {
      const relevanceDiff = relevance(a) - relevance(b);
      if (relevanceDiff) return relevanceDiff;
    }
    return a.nombre.localeCompare(b.nombre, 'es', { sensitivity: 'base' });
  });
}

export function posCategoryRoot(categories: PosCategoryOption[], categoryId: string): PosCategoryOption | null {
  const selected = categories.find(category => category.id === categoryId);
  if (!selected) return null;
  return selected.padre_id
    ? categories.find(category => category.id === selected.padre_id) || null
    : selected;
}

export function posCategoryPath(categories: PosCategoryOption[], categoryId?: string | null): string {
  if (!categoryId || categoryId === POS_ALL_CATEGORIES) return 'Todos los productos';
  if (categoryId === POS_UNCATEGORIZED) return 'Sin categoría';
  const selected = categories.find(category => category.id === categoryId);
  if (!selected) return 'Todos los productos';
  const parent = selected.padre_id
    ? categories.find(category => category.id === selected.padre_id)
    : null;
  return parent ? `${parent.nombre} › ${selected.nombre}` : selected.nombre;
}

export function posCategoryIdsForSelection(
  categories: PosCategoryOption[],
  categoryId: string,
): Set<string> | null {
  if (!categoryId || categoryId === POS_ALL_CATEGORIES || categoryId === POS_UNCATEGORIZED) return null;
  const selected = categories.find(category => category.id === categoryId);
  if (!selected) return new Set();
  if (selected.padre_id) return new Set([selected.id]);
  return new Set([
    selected.id,
    ...categories.filter(category => category.padre_id === selected.id).map(category => category.id),
  ]);
}

export function countPosCategories(
  categories: PosCategoryOption[],
  productCategoryIds: Array<string | null | undefined>,
): { counts: Map<string, number>; uncategorized: number } {
  const counts = new Map(categories.map(category => [category.id, 0]));
  let uncategorized = 0;
  for (const categoryId of productCategoryIds) {
    if (!categoryId || !counts.has(categoryId)) {
      uncategorized++;
      continue;
    }
    counts.set(categoryId, (counts.get(categoryId) || 0) + 1);
    const category = categories.find(item => item.id === categoryId);
    if (category?.padre_id && counts.has(category.padre_id)) {
      counts.set(category.padre_id, (counts.get(category.padre_id) || 0) + 1);
    }
  }
  return { counts, uncategorized };
}

export function searchPosCategories(
  categories: PosCategoryOption[],
  query: string,
): PosCategoryOption[] {
  const normalized = normalizarTexto(query.trim());
  if (!normalized) return [];
  const terms = normalized.split(/\s+/).filter(Boolean);
  return sortPosCategorySuggestions(categories
    .filter(category => category.cantidad > 0)
    .filter(category => {
      const path = normalizarTexto(posCategoryPath(categories, category.id));
      return terms.every(term => path.includes(term));
    }));
}
