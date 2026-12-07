import { describe, expect, it } from 'vitest';

import { tramoBajoElClic, type NodoDeClic, type TramoDeClic } from './castillosDeLaRed';

const nodos: NodoDeClic[] = [
  { id: 'a', x: 0, y: 0 },
  { id: 'b', x: 10, y: 0 },
  { id: 'c', x: 10, y: 8 },
];
const tramos: TramoDeClic[] = [
  { trazo_id: 't1', nodo_ini_id: 'a', nodo_fin_id: 'b', largo_m: 10 },
  { trazo_id: 't2', nodo_ini_id: 'b', nodo_fin_id: 'c', largo_m: 8 },
];

describe('tramoBajoElClic', () => {
  it('da la distancia desde el nodo inicial del tramo que está bajo el clic', () => {
    const r = tramoBajoElClic(nodos, tramos, [4, 0.1], 0.5);
    expect(r?.trazoId).toBe('t1');
    expect(r?.distanciaM).toBe(4);
    expect(r?.punto).toEqual([4, 0]);
  });

  it('mide en metros con el largo del tramo, no con las unidades del plano', () => {
    const r = tramoBajoElClic(nodos, [{ ...tramos[1]!, largo_m: 4 }], [10.2, 2], 0.5);
    expect(r?.distanciaM).toBe(1);
  });

  it('elige el tramo más cercano cuando el clic cae junto a dos', () => {
    expect(tramoBajoElClic(nodos, tramos, [10.1, 3], 0.5)?.trazoId).toBe('t2');
  });

  it('devuelve null si ningún tramo está dentro de la tolerancia', () => {
    expect(tramoBajoElClic(nodos, tramos, [5, 3], 0.5)).toBeNull();
  });

  it('un clic pasado el extremo se queda en el extremo', () => {
    expect(tramoBajoElClic(nodos, tramos, [10.3, -0.2], 1)?.trazoId).toBeDefined();
    expect(tramoBajoElClic(nodos, [tramos[0]!], [-0.2, 0.1], 1)?.distanciaM).toBe(0);
  });
});
