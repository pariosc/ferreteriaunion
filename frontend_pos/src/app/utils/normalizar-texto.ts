const DIACRITICOS = /[\u0300-\u036f]/g;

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

/** Divide una consulta en términos normalizados para encontrar palabras sueltas. */
export function terminosBusqueda(texto: string | null | undefined): string[] {
  return normalizarTexto(texto).trim().split(/\s+/).map(term => term.replace(/^[,;:!?\.]+|[,;:!?\.]+$/g, '')).filter(Boolean);
}

/** Cada término debe aparecer en alguno de los campos proporcionados. */
export function coincideTodosLosTerminos(
  consulta: string | null | undefined,
  campos: (string | null | undefined)[],
): boolean {
  const terminos = terminosBusqueda(consulta);
  if (!terminos.length) return true;
  const texto = campos.map(normalizarTexto).join(' ');
  return terminos.every(termino => texto.includes(termino));
}

/** Puntúa grupos de campos de mayor a menor prioridad para ordenar resultados. */
export function puntajeRelevanciaBusqueda(
  consulta: string | null | undefined,
  grupos: (string | null | undefined)[][],
): number {
  const terminos = terminosBusqueda(consulta);
  if (!terminos.length) return 0;
  const query = terminos.join(' ');
  const normalizados = grupos.map(grupo => grupo.map(normalizarTexto).filter(Boolean));
  if (terminos.length === 1 && normalizados[0]?.includes(query)) return 0;
  if (terminos.length === 1) {
    const exacto = normalizados.findIndex(grupo => grupo.includes(query));
    if (exacto > 0) return 10 + exacto;
  }
  if (normalizados[0]?.some(campo => campo.startsWith(query))) return 1;
  for (let indice = 0; indice < normalizados.length; indice++) {
    if (normalizados[indice].some(campo => campo.startsWith(query))) return 10 + indice;
  }
  for (let indice = 0; indice < normalizados.length; indice++) {
    if (terminos.every(termino => normalizados[indice].some(campo => campo.includes(termino)))) return 20 + indice;
  }
  return 100;
}
