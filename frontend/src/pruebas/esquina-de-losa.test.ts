import { describe, expect, it } from 'vitest';

import { cruza, ESQUINAS, esquinaLibre } from '../cuantificador/dibujo/esquinas';
import type { Punto } from '../cuantificador/dibujo/nodo';

const LOSA: Punto[] = [[0, 0], [400, 0], [400, 300], [0, 300]];

describe('la esquina del rótulo de la losa', () => {
  const en = (cajas: Parameters<typeof esquinaLibre>[3] = [], tramos: Parameters<typeof esquinaLibre>[4] = []) => esquinaLibre(LOSA, 100, 30, cajas, tramos);

  it('sin nada encima es la de siempre: abajo a la derecha, por dentro', () => {
    expect(en()).toEqual({ esquina: [1, 1], margen: 18, caja: { x1: 282, y1: 252, x2: 382, y2: 282 } });
  });
  it('lo que corre pegado al muro se libra metiéndola un poco más, en la misma esquina', () => {
    expect(en([], [[[370, 0], [370, 300]]])).toMatchObject({ esquina: [1, 1], margen: 40 });
  });
  it('con una pieza o una línea encima, la primera libre', () => {
    const pieza = { x1: 290, y1: 240, x2: 390, y2: 290 };
    expect(en([pieza]).esquina).toEqual([-1, 1]);
    expect(en([pieza], [[[0, 270], [150, 270]], [[0, 245], [150, 245]]]).esquina).toEqual([1, -1]);
  });
  it('si ninguna está libre, la de siempre', () => {
    expect(en([{ x1: 0, y1: 0, x2: 400, y2: 300 }]).esquina).toEqual(ESQUINAS[0]);
  });
  it('un tramo cruza la caja aunque sus puntas queden fuera, y no si pasa de largo', () => {
    const caja = { x1: 10, y1: 10, x2: 20, y2: 20 };
    expect(cruza([0, 0], [30, 30], caja)).toBe(true);
    expect(cruza([0, 30], [30, 30], caja)).toBe(false);
  });
});
