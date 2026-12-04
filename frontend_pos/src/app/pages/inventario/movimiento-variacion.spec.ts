import { describe, expect, it } from 'vitest';
import { obtenerCantidadFirmada } from './movimiento-variacion';

describe('obtenerCantidadFirmada', () => {
  it.each(['salida', 'venta', 'transferencia_out', 'ajuste_salida', 'conversion_out'])(
    'muestra %s como variación negativa aunque la API entregue una cantidad positiva',
    tipo => expect(obtenerCantidadFirmada(tipo, 7)).toBe(-7),
  );

  it.each(['entrada', 'transferencia_in', 'ajuste_entrada', 'devolucion', 'conversion_in'])(
    'mantiene %s como variación positiva',
    tipo => expect(obtenerCantidadFirmada(tipo, -7)).toBe(7),
  );

  it('conserva el signo de los tipos con variación propia', () => {
    expect(obtenerCantidadFirmada('conteo', -3)).toBe(-3);
    expect(obtenerCantidadFirmada('conteo', 3)).toBe(3);
  });
});
