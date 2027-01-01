import { describe, expect, it } from 'vitest';

import type { AcabadosDeLamina, CaraDeAcabados } from '@/api/generado/modelo';
import { corridas, figura, laminaDeAcabados, sena, tablasDeAcabados } from '@/cuantificador/laminas/aca';
import { anchoDe, LETRA_MINIMA, partir } from '@/cuantificador/laminas/letra';

import { cajasDeLaPlanta, casa, encimados, seTocan, textos, todos, VISTAS } from './casa-de-laminas';

const cara = (x1: number, y1: number, x2: number, y2: number, nx: number, ny: number, muro: number, mas: Partial<CaraDeAcabados> = {}): CaraDeAcabados => ({
  x1, y1, x2, y2, nx, ny, muro, fachada: false, azulejo: false, propia: false, ...mas,
});

const aca: AcabadosDeLamina = {
  motivo: null,
  pisos: [{ numero: 1, capas: ['Loseta'], donde: ['Estancia'] }, { numero: 2, capas: ['Antiderrapante'], donde: ['Baño'] }],
  muros: [
    { numero: 1, capas: ['1 Repello', '2 Pintura'], donde: ['Estancia'] },
    { numero: 2, capas: ['1 Repello', '2 Azulejo hasta 2.10 m'], donde: ['Baño'] },
    { numero: 3, capas: ['1 Repello', '2 Pintura exterior'], donde: ['Fachada'] },
  ],
  techos: [{ numero: 1, capas: ['Yeso'], donde: ['Baño', 'Estancia'] }],
  cuartos: [
    { nombre: 'Estancia', x: 4, y: 3, contorno: [[[0.1, 0.1], [7.9, 0.1], [7.9, 5.9], [0.1, 5.9]]], piso: 1, muro: 1, techo: 1 },
    { nombre: 'Baño', x: 0.9, y: 8.5, contorno: [[[0.1, 6.1], [1.7, 6.1], [1.7, 10.9], [0.1, 10.9]]], piso: 2, muro: 2, techo: 1 },
    { nombre: 'Bodega', x: 5, y: 8.5, contorno: [[[1.9, 6.1], [7.9, 6.1], [7.9, 10.9], [1.9, 10.9]]], piso: null, muro: null, techo: null },
  ],
  subzonas: [{ nombre: 'Tapete', x: 6, y: 4.5, contorno: [[[5, 3.5], [7.5, 3.5], [7.5, 5.5], [5, 5.5]]], piso: 2 }],
  caras: [
    cara(0.1, 6.1, 1.7, 6.1, 0, 1, 2, { azulejo: true }),
    cara(0.1, 10.9, 1.7, 10.9, 0, -1, 2, { azulejo: true }),
    cara(0, -0.075, 4, -0.075, 0, -1, 3, { fachada: true, propia: true }),
    cara(4.05, -0.075, 8, -0.075, 0, -1, 3, { fachada: true, propia: true }),
    cara(8.075, 0, 8.075, 11, 1, 0, 3, { fachada: true, propia: true }),
  ],
  columnas: ['Repello', 'Pintura', 'Azulejo'],
  filas: [{ espacio: 'Estancia', piso: '45.24', techo: '45.24', capas: ['30.00', '28.00', null] }],
  total: { espacio: 'Total', piso: '45.24', techo: '45.24', capas: ['30.00', '28.00', null] },
  notas: ['Sin capturar: zoclo.'],
};

const entrada = (cambios: Parameters<typeof casa>[0] = {}) => casa({ datos: { acabados: aca }, ...cambios });

describe('lámina de acabados (ACA)', () => {
  it.each(VISTAS)('con la hoja %s ninguna etiqueta ni triángulo se encima y cada cuarto lleva sus tres figuras', (_, vista) => {
    const e = entrada({ vista });
    const r = laminaDeAcabados(e);
    expect(r.motivo).toBeUndefined();
    const nodos = r.laminas[0]!.nodos;
    const { textos: cajas, figuras } = cajasDeLaPlanta(nodos);
    expect(encimados(cajas)).toEqual([]);
    expect(figuras.flatMap((a, i) => figuras.slice(i + 1).filter((b) => seTocan(a, b)))).toEqual([]);
    const escritos = cajas.map((c) => c.texto);
    for (const nombre of ['ESTANCIA', 'BAÑO', 'BODEGA']) expect(escritos).toContain(nombre);
    // Sin acabado va «–» en su figura, no un cero.
    expect(escritos.filter((x) => x === '–')).toHaveLength(3);
    expect(Math.min(...textos(nodos).map((x) => x.tam))).toBeGreaterThanOrEqual(LETRA_MINIMA);
  });

  it('las caras de frente con lo mismo llevan un solo triángulo, del lado al que miran, también en espejo', () => {
    for (const sx of [1, -1]) {
      const unidas = corridas(aca, { H: ([x, y]) => [x * sx * 200, y * 200], D: ([x, y]) => [x * sx, y] });
      const norte = unidas.filter((c) => c.muro === 3 && c.n[1] === -1);
      expect(norte).toHaveLength(1);
      expect(Math.abs(norte[0]!.b[0] - norte[0]!.a[0])).toBeCloseTo(1600);
      expect(unidas.find((c) => c.muro === 3 && c.n[0] !== 0)!.n[0]).toBeCloseTo(sx);
    }
  });

  it('la seña de la tabla es la del cuarto y dos números seguidos no comparten dibujo', () => {
    const cuadro: [number, number][] = [[0, 0], [200, 0], [200, 200], [0, 200]];
    const dibujos = Array.from({ length: 8 }, (_, i) => JSON.stringify(sena([cuadro], i + 1)));
    expect(new Set(dibujos).size).toBe(8);
    const [pisos] = tablasDeAcabados(aca, true);
    const muestra = pisos!.filas[1]![0] as { dibujo: (x: number, y: number) => unknown[] };
    // El baño tiene el piso 2: su muestra en la tabla lleva esa seña.
    expect(JSON.stringify(muestra.dibujo(62, 8))).toContain('"sena"');
    expect(figura('piso', 2, 0, 0).at(-1)!.texto).toBe('2');
  });

  it('sin cantidades no hay m² y las tablas de figuras se quedan', () => {
    expect(tablasDeAcabados(aca, false).map((t) => t.titulo)).toEqual(['Pisos', 'Muros', 'Techos']);
    const con = tablasDeAcabados(aca, true);
    expect(con.map((t) => t.titulo)).toEqual(['Pisos', 'Muros', 'Techos', 'Cantidades por espacio, m²']);
    expect(con[3]!.filas.at(-1)).toEqual(['Total', '45.24', '45.24', '30.00', '28.00', '–']);
  });

  it('con más de seis capas, las demás siguen en otra tabla', () => {
    const columnas = ['A', 'B', 'C', 'D', 'E', 'F', 'G', 'H'];
    const fila = { espacio: 'Estancia', piso: null, techo: null, capas: columnas.map(() => '1.00') };
    const tablas = tablasDeAcabados({ ...aca, columnas, filas: [fila], total: fila }, true);
    expect(tablas.slice(3).map((t) => t.columnas.map((c) => c.titulo))).toEqual([['Espacio', 'Piso', 'Techo', 'A', 'B', 'C', 'D', 'E', 'F'], ['Espacio', 'G', 'H']]);
    for (const c of tablas[3]!.columnas) expect(anchoDe(c.titulo, 20)).toBeLessThan(200);
  });

  it('el número de una capa no se separa de su nombre al partir el renglón', () => {
    const [, muros] = tablasDeAcabados(aca, false);
    const capas = muros!.filas[1]![1] as string;
    for (const ancho of [120, 180, 260, 340]) for (const renglon of partir(capas, 22, ancho)) expect(renglon).not.toMatch(/(^|· )\d+$/);
    expect(partir(capas, 22, 2000)).toEqual(['1 Repello · 2 Azulejo hasta 2.10 m']);
  });

  it('el rótulo de la planta va debajo de ella, en un renglón, y no le quita escala', () => {
    const r = laminaDeAcabados(entrada());
    const nodos = r.laminas[0]!.nodos;
    const rotulo = nodos.flatMap(todos).filter((x) => x.texto !== undefined && /^PLANTA|^Escala 1:/.test(x.texto));
    expect(rotulo.map((x) => x.a.y)).toEqual([rotulo[0]!.a.y, rotulo[0]!.a.y]);
    expect(r.escala).toBe(50);
  });

  it('sin acabados dice por qué no sale', () => {
    const motivo = 'No hay cuartos ni muros con acabados en esta hoja';
    expect(laminaDeAcabados(entrada({ datos: { acabados: { ...aca, motivo } } })).motivo).toBe(motivo);
  });
});
