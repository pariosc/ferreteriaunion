import { describe, expect, it } from 'vitest';
import {
  POS_UNCATEGORIZED,
  PosCategoryOption,
  countPosCategories,
  posCategoryIdsForSelection,
  posCategoryPath,
  posCategoryRoots,
  sortPosCategorySuggestions,
  sortPosProductsByAvailability,
  searchPosCategories,
} from './pos-category.utils';

const categories: PosCategoryOption[] = [
  { id: 'pinturas', nombre: 'Pinturas', cantidad: 0 },
  { id: 'latex', nombre: 'Látex', padre_id: 'pinturas', cantidad: 0 },
  { id: 'esmaltes', nombre: 'Esmaltes', padre_id: 'pinturas', cantidad: 0 },
  { id: 'plomeria', nombre: 'Plomería', cantidad: 0 },
  { id: 'vacia', nombre: 'Vacía', cantidad: 0 },
];

describe('utilidades del selector de categorías POS', () => {
  it('cuenta productos directos, descendientes y sin categoría', () => {
    const result = countPosCategories(categories, ['latex', 'latex', 'pinturas', 'plomeria', null]);
    expect(result.counts.get('latex')).toBe(2);
    expect(result.counts.get('pinturas')).toBe(3);
    expect(result.counts.get('plomeria')).toBe(1);
    expect(result.uncategorized).toBe(1);
  });

  it('oculta raíces vacías y usa orden alfabético estable si no hay ventas', () => {
    const counted = countPosCategories(categories, ['latex', 'plomeria']);
    const view = categories.map(category => ({ ...category, cantidad: counted.counts.get(category.id) || 0 }));
    expect(posCategoryRoots(view).map(category => category.id)).toEqual(['pinturas', 'plomeria']);
  });

  it('ordena sugerencias por ventas reales y agrega las ventas de subcategorías a su raíz', () => {
    const withSales = [
      { id: 'pinturas', nombre: 'Pinturas', cantidad: 1, ventas_90d: 0 },
      { id: 'latex', nombre: 'Látex', padre_id: 'pinturas', cantidad: 1, ventas_90d: 240 },
      { id: 'plomeria', nombre: 'Plomería', cantidad: 1, ventas_90d: 150 },
    ];
    expect(posCategoryRoots(withSales).map(category => category.id)).toEqual(['pinturas', 'plomeria']);
    expect(sortPosCategorySuggestions([
      { id: 'b', nombre: 'Beta', cantidad: 1, ventas_90d: 0 },
      { id: 'a', nombre: 'Alfa', cantidad: 1, ventas_90d: 0 },
    ]).map(category => category.id)).toEqual(['a', 'b']);
  });

  it('prioriza disponibilidad sin perder relevancia y trata productos sin control como disponibles', () => {
    const products = [
      { nombre: 'Coincidencia sin stock', controlar_stock: true, stock: 0, relevance: 0 },
      { nombre: 'Sin control', controlar_stock: false, stock: 0, relevance: 9 },
      { nombre: 'Disponible menos relevante', controlar_stock: true, stock: 2, relevance: 2 },
      { nombre: 'Disponible relevante', controlar_stock: true, stock: 1, relevance: 1 },
    ];
    expect(sortPosProductsByAvailability(products, product => product.relevance).map(product => product.nombre)).toEqual([
      'Disponible relevante', 'Disponible menos relevante', 'Sin control', 'Coincidencia sin stock',
    ]);
  });

  it('una raíz incluye productos directos y de sus hijas', () => {
    expect([...posCategoryIdsForSelection(categories, 'pinturas')!]).toEqual(['pinturas', 'latex', 'esmaltes']);
    expect([...posCategoryIdsForSelection(categories, 'latex')!]).toEqual(['latex']);
    expect(posCategoryIdsForSelection(categories, POS_UNCATEGORIZED)).toBeNull();
  });

  it('construye y busca por la ruta ignorando tildes', () => {
    const view = categories.map(category => ({ ...category, cantidad: category.id === 'latex' || category.id === 'pinturas' ? 1 : 0 }));
    expect(posCategoryPath(view, 'latex')).toBe('Pinturas › Látex');
    expect(searchPosCategories(view, 'latex').map(category => category.id)).toContain('latex');
  });

  it('distingue nombres repetidos mediante la ruta de su categoría principal', () => {
    const repeated: PosCategoryOption[] = [
      { id: 'auto', nombre: 'Automotriz', cantidad: 1 },
      { id: 'obra', nombre: 'Construcción', cantidad: 1 },
      { id: 'auto-aerosol', nombre: 'Aerosoles', padre_id: 'auto', cantidad: 1 },
      { id: 'obra-aerosol', nombre: 'Aerosoles', padre_id: 'obra', cantidad: 1 },
    ];
    expect(searchPosCategories(repeated, 'construccion aerosoles').map(category => category.id)).toEqual(['obra-aerosol']);
  });
});
