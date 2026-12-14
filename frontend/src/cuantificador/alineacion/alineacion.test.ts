import { describe, expect, it } from 'vitest';

import { aplicarAjuste, estadoDeLaAlineacion, murosAlineados, pegarAlVertice, textoDelError } from './alineacion';

// La misma semejanza que prueba el backend: escala 0.01, giro 90° y traslación (30, -5) (la hoja base está en cm y la de instalaciones en m).
const AJUSTE = { escala: 0.01, giro_grados: 90, tx: 30, ty: -5 };

describe('aplicarAjuste', () => {
  it('lleva un punto de la hoja base a la hoja de instalaciones con giro, escala y traslación', () => {
    const [x, y] = aplicarAjuste(AJUSTE, [1000, 0]);
    expect(x).toBeCloseTo(30, 9);
    expect(y).toBeCloseTo(5, 9);
    const [u, v] = aplicarAjuste(AJUSTE, [100, 50]);
    expect(u).toBeCloseTo(29.5, 9);
    expect(v).toBeCloseTo(-4, 9);
  });

  it('con la identidad deja el punto donde está', () => {
    expect(aplicarAjuste({ escala: 1, giro_grados: 0, tx: 0, ty: 0 }, [12, -7])).toEqual([12, -7]);
  });

  it('un giro de 180° con escala 2 invierte y duplica', () => {
    const [x, y] = aplicarAjuste({ escala: 2, giro_grados: 180, tx: 1, ty: 1 }, [3, 4]);
    expect(x).toBeCloseTo(-5, 9);
    expect(y).toBeCloseTo(-7, 9);
  });
});

describe('murosAlineados', () => {
  const red = {
    nodos: [
      { id: 'a', x: 0, y: 0 },
      { id: 'b', x: 1000, y: 0 },
    ],
    tramos: [
      { trazo_id: 't1', nodo_ini_id: 'a', nodo_fin_id: 'b' },
      { trazo_id: 't2', nodo_ini_id: 'a', nodo_fin_id: 'no-existe' },
    ],
  };

  it('lleva cada tramo a la hoja de instalaciones y omite el que apunta a un nodo que no está', () => {
    const muros = murosAlineados(red, AJUSTE);
    expect(muros).toHaveLength(1);
    expect(muros[0]?.id).toBe('alineado-t1');
    const coords = muros[0]?.geometry.coordinates as number[][];
    expect(coords[0]).toEqual([30, -5]);
    expect(coords[1]?.[0]).toBeCloseTo(30, 9);
    expect(coords[1]?.[1]).toBeCloseTo(5, 9);
  });
});

describe('pegarAlVertice', () => {
  it('se pega al vértice más cercano dentro del radio y, si no hay, deja el punto', () => {
    const vertices: [number, number][] = [
      [0, 0],
      [10, 0],
    ];
    expect(pegarAlVertice([9, 1], vertices, 3)).toEqual([10, 0]);
    expect(pegarAlVertice([5, 5], vertices, 3)).toEqual([5, 5]);
    expect(pegarAlVertice([1, 0], vertices, 3)).toEqual([0, 0]);
  });
});

describe('textos', () => {
  it('el error de ajuste dice las dos distancias, el residuo y la diferencia de escala', () => {
    const t = textoDelError({ distancia_hoja_m: 10, distancia_base_m: 10.1, residuo_m: 0.05, discrepancia_de_escala: 0.00995 });
    expect(t).toContain('10.00 m en esta hoja');
    expect(t).toContain('10.10 m en la hoja base');
    expect(t).toContain('5.0 cm');
    expect(t).toContain('1.0 %');
  });

  it('el estado distingue la alineación vigente de la invalidada y dice por qué', () => {
    expect(estadoDeLaAlineacion({ vigente: true }).clave).toBe('vigente');
    const inv = estadoDeLaAlineacion({ vigente: false, texto_de_invalidez: 'cambió la versión de la hoja base' });
    expect(inv.clave).toBe('invalidada');
    expect(inv.texto).toContain('cambió la versión de la hoja base');
  });
});
