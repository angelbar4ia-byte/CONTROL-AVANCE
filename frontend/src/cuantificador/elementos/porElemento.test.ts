import { describe, expect, it } from 'vitest';

import {
  avisoDeTrazoPorElemento,
  estadoDelTrazoPorElemento,
  idsDeConceptosDelElemento,
  rotuloDeElemento,
  type ConceptoDelElemento,
} from './porElemento';

const K1 = { clave: 'K-1', nombre: 'Castillo K-1' };
const conceptos: readonly ConceptoDelElemento[] = [
  { concepto_id: 'c-hab', clave: 'EST-10010', descripcion: 'Habilitado de acero' },
  { concepto_id: 'c-col', clave: 'EST-02110', descripcion: 'Colado' },
];

describe('manera 3: el estado del trazo por elemento', () => {
  it('sin nada elegido en Presupuesto falta el concepto', () => {
    expect(estadoDelTrazoPorElemento(conceptos, null).tipo).toBe('sin_concepto');
  });

  it('un concepto que toma del elemento deja trazar con él', () => {
    const e = estadoDelTrazoPorElemento(conceptos, { actividadId: 'a1', conceptoId: 'c-col', matrizId: null });
    expect(e).toMatchObject({ tipo: 'listo', clave: 'EST-02110', actividadId: 'a1', enMatriz: false });
  });

  it('la matriz que toma del elemento manda sobre el concepto de la partida', () => {
    const e = estadoDelTrazoPorElemento(conceptos, { actividadId: 'a1', conceptoId: 'c-col', matrizId: 'c-hab' });
    expect(e).toMatchObject({ tipo: 'listo', conceptoId: 'c-hab', enMatriz: true });
  });

  it('una matriz ajena no estorba si el concepto de la partida sí es del elemento', () => {
    const e = estadoDelTrazoPorElemento(conceptos, { actividadId: 'a1', conceptoId: 'c-col', matrizId: 'otra' });
    expect(e).toMatchObject({ tipo: 'listo', conceptoId: 'c-col', enMatriz: false });
  });

  it('un concepto ajeno no se puede trazar y dice cuál es', () => {
    const e = estadoDelTrazoPorElemento(conceptos, { actividadId: 'a1', conceptoId: 'x', matrizId: null }, 'ALB-00001');
    expect(e).toEqual({ tipo: 'ajeno', clave: 'ALB-00001' });
    expect(avisoDeTrazoPorElemento(K1, e)).toContain('no toma nada de K-1');
  });

  it('un elemento sin conceptos no deja trazar con ninguno', () => {
    expect(estadoDelTrazoPorElemento([], { actividadId: 'a1', conceptoId: 'c-col', matrizId: null }).tipo).toBe('ajeno');
  });

  it('una partida con clave provisional (sin concepto del catálogo) es ajena', () => {
    expect(estadoDelTrazoPorElemento(conceptos, { actividadId: 'a1', conceptoId: null, matrizId: null }).tipo).toBe('ajeno');
  });

  it('solo avisa cuando no se puede trazar', () => {
    expect(avisoDeTrazoPorElemento(K1, estadoDelTrazoPorElemento(conceptos, { actividadId: 'a1', conceptoId: 'c-col', matrizId: null }))).toBeNull();
    expect(avisoDeTrazoPorElemento(K1, { tipo: 'sin_concepto' })).toContain('elige en Presupuesto el concepto');
  });
});

describe('el rótulo de la paleta Construir', () => {
  it('con concepto dice el elemento, el concepto y su versión', () => {
    const r = rotuloDeElemento(K1, { tipo: 'listo', conceptoId: 'c-col', clave: 'EST-02110', descripcion: 'Colado', actividadId: 'a1', enMatriz: false }, 3);
    expect(r).toEqual({ texto: 'Trazando: Elemento K-1 · Castillo K-1 · Concepto EST-02110 · v3', tono: 'listo' });
  });

  it('sin versión no inventa una', () => {
    const r = rotuloDeElemento({ clave: 'K-1' }, { tipo: 'listo', conceptoId: 'c', clave: 'EST-1', descripcion: '', actividadId: 'a', enMatriz: false }, null);
    expect(r.texto).toBe('Trazando: Elemento K-1 · Concepto EST-1');
  });

  it('sin concepto avisa que falta y con uno ajeno que no es del elemento', () => {
    expect(rotuloDeElemento(K1, { tipo: 'sin_concepto' }, null)).toMatchObject({ tono: 'falta' });
    expect(rotuloDeElemento(K1, { tipo: 'ajeno', clave: 'ALB-1' }, null)).toMatchObject({ tono: 'ajeno' });
  });
});

describe('las filas que se marcan en la tabla', () => {
  it('son los ids de los conceptos que toman del elemento', () => {
    expect([...idsDeConceptosDelElemento(conceptos)]).toEqual(['c-hab', 'c-col']);
  });
});
