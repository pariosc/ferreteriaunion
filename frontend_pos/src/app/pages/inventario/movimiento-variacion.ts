const TIPOS_ENTRADA = new Set(['entrada', 'transferencia_in', 'ajuste_entrada', 'devolucion', 'conversion_in']);
const TIPOS_SALIDA = new Set(['salida', 'venta', 'transferencia_out', 'ajuste_salida', 'conversion_out']);

/** Devuelve la variación de stock con signo según la dirección del movimiento. */
export function obtenerCantidadFirmada(tipo: string, cantidad: number): number {
  const valor = Number(cantidad) || 0;
  if (TIPOS_SALIDA.has(tipo)) return -Math.abs(valor);
  if (TIPOS_ENTRADA.has(tipo)) return Math.abs(valor);
  return valor;
}
