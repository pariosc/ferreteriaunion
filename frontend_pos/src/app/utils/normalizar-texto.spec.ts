import { coincideTodosLosTerminos, normalizarTexto, puntajeRelevanciaBusqueda } from './normalizar-texto';

describe('búsqueda por términos', () => {
  it('ignora tildes y exige que coincidan todas las palabras aunque cambien de orden', () => {
    expect(coincideTodosLosTerminos('cinta teflón', ['Teflón blanco, cinta 1/2'])).toBe(true);
    expect(coincideTodosLosTerminos('cinta teflón', ['Cinta aislante negra'])).toBe(false);
    expect(coincideTodosLosTerminos('cinta, teflón', ['Teflón blanco, cinta 1/2'])).toBe(true);
    expect(normalizarTexto('Válvula ÁNGULO')).toBe('valvula angulo');
  });

  it('acepta que los términos coincidan entre campos distintos', () => {
    expect(coincideTodosLosTerminos('azul 1/2', ['manguera azul', '1/2 pulgada'])).toBe(true);
  });

  it('ordena exactos y coincidencias en el nombre antes de coincidencias repartidas', () => {
    expect(puntajeRelevanciaBusqueda('cinta', [['cinta'], ['cinta teflon']]))
      .toBeLessThan(puntajeRelevanciaBusqueda('cinta teflon', [['CT-4'], ['cinta teflon'] ]));
    expect(puntajeRelevanciaBusqueda('azul 1/2', [['codigo'], ['azul'], ['1/2']]))
      .toBe(100);
  });
});
