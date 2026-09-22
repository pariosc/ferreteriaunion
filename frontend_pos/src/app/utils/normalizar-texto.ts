// eslint-disable-next-line no-control-regex
const DIACRITICOS = new RegExp('[̀-ͯ]', 'g');

/**
 * Normaliza texto para comparaciones de busqueda: minusculas y sin acentos/diacriticos.
 * Evita que "valvula" no aparezca al buscar "válvula" (o viceversa) -- confunde en el
 * apuro de una venta, donde el vendedor no siempre escribe con tilde.
 */
export function normalizarTexto(texto: string | null | undefined): string {
  return (texto || '')
    .normalize('NFD')
    .replace(DIACRITICOS, '')
    .toLowerCase();
}
