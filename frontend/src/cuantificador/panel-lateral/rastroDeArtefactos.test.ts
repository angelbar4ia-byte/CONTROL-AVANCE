import { describe, expect, it } from 'vitest';

import type { FilaSinSumar } from '@/api/generado/modelo';

import { agruparPorMotivo } from './rastroDeArtefactos';

const fila = (motivo: FilaSinSumar['motivo'], nombre: string) => ({ motivo, nombre, titulo: `T ${motivo}`, que_hacer: `H ${motivo}` }) as FilaSinSumar;

describe('lo que no suma, por motivo', () => {
  it('junta los renglones de cada motivo y respeta el orden en que llegan', () => {
    const grupos = agruparPorMotivo([fila('falta_partida', 'Muro 1'), fila('falta_partida', 'Muro 2'), fila('muro_sin_nivel', 'Muro 1')]);
    expect(grupos.map((g) => [g.motivo, g.titulo, g.queHacer, g.filas.map((f) => f.nombre)])).toEqual([
      ['falta_partida', 'T falta_partida', 'H falta_partida', ['Muro 1', 'Muro 2']],
      ['muro_sin_nivel', 'T muro_sin_nivel', 'H muro_sin_nivel', ['Muro 1']],
    ]);
  });
  it('sin filas no hay grupos', () => {
    expect(agruparPorMotivo([])).toEqual([]);
  });
});
