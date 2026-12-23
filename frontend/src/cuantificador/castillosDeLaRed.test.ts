import { describe, expect, it } from 'vitest';

import {
  castilloBajoElClic,
  castillosDelMuro,
  castillosEnPlanta,
  distanciaEnElMuro,
  enLaEsquinaContadosEnOtroMuro,
  loQuePideElMuro,
  nivelesDelMuro,
  renglonesDeRotulos,
  rotuloDeNiveles,
  lugarParaAgregar,
  tablaPorTipo,
  etiquetasDeCastillos,
  origenDelCastillo,
  resumenDeCastillos,
  tramoBajoElClic,
  type CastilloParaMostrar,
  type NodoDeClic,
  type TramoDeClic,
} from './castillosDeLaRed';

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

const k = (id: string, extra: Partial<CastilloParaMostrar> = {}): CastilloParaMostrar => ({
  id, elemento_ref: 'K-2', origen: 'regla', suprimido: false, movido: false, tipo_a_mano: false, fuente: 'artefacto', x: 1, y: 1, cargo_tramo_id: 't1', ...extra,
});

describe('castillos en la planta', () => {
  it('dice de dónde viene cada uno, sin códigos internos', () => {
    expect(origenDelCastillo(k('a'))).toBe('Del artefacto');
    expect(origenDelCastillo(k('a', { fuente: 'hoja' }))).toBe('De la hoja');
    expect(origenDelCastillo(k('a', { origen: 'manual', fuente: 'a_mano' }))).toBe('A mano');
    expect(origenDelCastillo(k('a', { movido: true }))).toBe('Movido');
    expect(origenDelCastillo(k('a', { tipo_a_mano: true }))).toBe('Tipo cambiado');
    expect(origenDelCastillo(k('a', { movido: true, tipo_a_mano: true }))).toBe('Movido · Tipo cambiado');
  });

  it('resume el muro: «4 castillos: 3 del artefacto, 1 cambiado»', () => {
    const lista = [k('1'), k('2'), k('3'), k('4', { tipo_a_mano: true, elemento_ref: 'K-1' })];
    expect(resumenDeCastillos(lista)).toBe('4 castillos: 3 del artefacto, 1 cambiado');
    expect(resumenDeCastillos([k('1')])).toBe('1 castillo: 1 del artefacto');
    expect(resumenDeCastillos([k('1', { fuente: 'hoja' }), k('2', { origen: 'manual', fuente: 'a_mano' }), k('3', { suprimido: true })])).toBe('2 castillos: 1 de la hoja, 1 a mano, 1 quitado');
    expect(resumenDeCastillos([])).toBe('0 castillos');
  });

  it('cada muro cuenta los que carga', () => {
    const lista = [k('1'), k('2', { cargo_tramo_id: 't2' }), k('3', { cargo_tramo_id: null, tramo_id: 't1' })];
    expect(castillosDelMuro(lista, 't1').map((c) => c.id)).toEqual(['1', '3']);
  });

  it('la planta rotula el tipo de cada castillo y marca el elegido', () => {
    const lista = [k('1'), k('2', { elemento_ref: 'K-1', x: 5, y: 0 }), k('3', { suprimido: true })];
    expect(etiquetasDeCastillos(lista, '2').map((e) => e.texto)).toEqual(['K-2', '[K-1]']);
  });

  it('elegir en la planta toma el castillo más cercano y no los quitados', () => {
    const lista = [k('1', { x: 0, y: 0 }), k('2', { x: 3, y: 0 }), k('3', { x: 3.1, y: 0, suprimido: true })];
    expect(castilloBajoElClic(lista, [2.9, 0.2], 0.5)?.id).toBe('2');
    expect(castilloBajoElClic(lista, [8, 8], 0.5)).toBeNull();
  });
});

describe('castillos a escala en la planta', () => {
  const nodos = [{ id: 'a', x: 0, y: 0 }, { id: 'b', x: 9, y: 0 }];
  const tramos = [{ trazo_id: 't1', nodo_ini_id: 'a', nodo_fin_id: 'b', largo_m: 9, grosor_m: '0.15' }];
  const base = { origen: 'regla', suprimido: false, movido: false, tramo_id: 't1', cargo_tramo_id: 't1' };

  it('dibuja cada castillo con su ancho a lo largo y el grosor del muro a lo ancho, y dice cómo se ajustó', () => {
    const lista = castillosEnPlanta(
      [
        { ...base, id: 'k1', elemento_ref: 'K-2', x: 3, y: 0, ancho_m: '0.30' },
        { ...base, id: 'k2', elemento_ref: 'K-1', x: 6, y: 0, ancho_m: '0.15', movido: true },
        { ...base, id: 'k3', elemento_ref: 'K-1', x: 7.5, y: 0, ancho_m: '0.15', origen: 'manual' },
        { ...base, id: 'k4', elemento_ref: 'K-1', x: 1, y: 0, ancho_m: '0.15', suprimido: true },
      ] as never,
      nodos,
      tramos,
    );
    expect(lista.map((c) => [c.id, c.ajuste])).toEqual([['k1', null], ['k2', 'movido'], ['k3', 'a mano']]);
    expect(lista[0]).toMatchObject({ anchoPlano: 0.3, grosorPlano: 0.15, angulo: 0, distanciaPlano: 3, largoPlano: 9, metrosPorUnidad: 1 });
  });

  it('la tabla dice piezas y metros por tipo, sin los quitados', () => {
    expect(
      tablaPorTipo([
        { ...base, id: '1', elemento_ref: 'K-2', ancho_m: '0.30', alto_m: '3.00' },
        { ...base, id: '2', elemento_ref: 'K-2', ancho_m: '0.30', alto_m: '3.00' },
        { ...base, id: '3', elemento_ref: 'K-2', ancho_m: '0.30', alto_m: '3.00' },
        { ...base, id: '4', elemento_ref: 'K-2', ancho_m: '0.30', alto_m: '3.00' },
        { ...base, id: '5', elemento_ref: 'K-1', ancho_m: '0.15', alto_m: '3.00' },
        { ...base, id: '6', elemento_ref: 'K-1', ancho_m: '0.15', alto_m: '3.00', suprimido: true },
      ]),
    ).toEqual([{ tipo: 'K-1', piezas: 1, metros: 3 }, { tipo: 'K-2', piezas: 4, metros: 12 }]);
  });

  it('agrega a la mitad del hueco más largo', () => {
    expect(lugarParaAgregar([3, 6], 9)).toBe(1.5);
    expect(lugarParaAgregar([], 9)).toBe(4.5);
    expect(lugarParaAgregar([0, 9], 9)).toBe(4.5);
  });
});

describe('lo que pide el muro', () => {
  const base = { tramo_id: 't', con_artefacto: true, pide: true };
  it('dice el tipo y la separación del artefacto', () => {
    expect(loQuePideElMuro({ ...base, nodo_ref: 'K-2', inter_ref: 'K-2', inter_sep_m: '3.0' })).toBe('K-2 cada 3.00 m');
    expect(loQuePideElMuro({ ...base, nodo_ref: 'K-1', inter_ref: 'K-2', inter_sep_m: '2.5' })).toBe('K-1 en extremos y K-2 cada 2.50 m');
    expect(loQuePideElMuro({ ...base, nodo_ref: 'K-1' })).toBe('K-1 en extremos');
  });
  it('sin artefacto son los de la hoja y un artefacto sin castillos no los pide', () => {
    expect(loQuePideElMuro({ ...base, con_artefacto: false, nodo_ref: 'K-1' })).toBe('Castillos de la hoja');
    expect(loQuePideElMuro(undefined)).toBe('Castillos de la hoja');
    expect(loQuePideElMuro({ ...base, pide: false })).toMatch(/^Sin castillos/);
  });
});

describe('la distancia de cada castillo sobre su muro', () => {
  const eje = { ini: [0, 0] as const, fin: [9, 0] as const, largoM: 9 };
  const base: CastilloParaMostrar = { id: 'x', elemento_ref: 'K-1', origen: 'regla', suprimido: false, movido: false };
  it('los de las puntas dicen 0.00 y el largo, y los de un tramo su distancia', () => {
    expect(distanciaEnElMuro({ ...base, x: 0, y: 0 }, 't', eje)).toBe(0);
    expect(distanciaEnElMuro({ ...base, x: 9, y: 0 }, 't', eje)).toBe(9);
    expect(distanciaEnElMuro({ ...base, tramo_id: 't', distancia_m: '3.2' }, 't', eje)).toBe(3.2);
  });
  it('la esquina contada en el otro muro se dice aparte', () => {
    const otro = { ...base, id: 'o', x: 9, y: 0, cargo_tramo_id: 'otro' };
    const propio = { ...base, id: 'p', x: 0, y: 0, cargo_tramo_id: 't' };
    const lejos = { ...base, id: 'l', x: 4, y: 3, cargo_tramo_id: 'otro' };
    expect(enLaEsquinaContadosEnOtroMuro([otro, propio, lejos], 't', eje).map((c) => c.id)).toEqual(['o']);
  });
});

describe('los niveles de un muro', () => {
  const base: CastilloParaMostrar = { id: 'x', elemento_ref: 'K-1', origen: 'regla', suprimido: false, movido: false };
  it('un muro que cruza de un nivel a otro dice los dos, de abajo hacia arriba', () => {
    const cs = [
      { ...base, id: 'a', nivel_numero: 2, nivel_etiqueta: '2 PB +4.20' },
      { ...base, id: 'b', nivel_numero: 1, nivel_etiqueta: '1 PB +3.00' },
      { ...base, id: 'c', nivel_numero: 2, nivel_etiqueta: '2 PB +4.20' },
      { ...base, id: 'd', suprimido: true, nivel_numero: 3, nivel_etiqueta: '3 PA +3.00' },
    ];
    expect(nivelesDelMuro(cs)).toEqual([
      { numero: 1, etiqueta: '1 PB +3.00' },
      { numero: 2, etiqueta: '2 PB +4.20' },
    ]);
  });
  it('sin niveles dados de alta no dice ninguno', () => {
    expect(nivelesDelMuro([base])).toEqual([]);
  });
});

describe('los rótulos de castillos cercanos', () => {
  it('se escalonan cuando se encimarían y quedan en el mismo renglón cuando caben', () => {
    const r = renglonesDeRotulos(
      [
        { id: 'a', x: 0, y: 0, letras: 10 },
        { id: 'b', x: 0.4, y: 0, letras: 10 },
        { id: 'c', x: 0.8, y: 0, letras: 10 },
        { id: 'lejos', x: 20, y: 0, letras: 10 },
      ],
      0.06,
      0.2,
    );
    expect([r.get('a'), r.get('b'), r.get('c'), r.get('lejos')]).toEqual([0, 1, 0, 0]);
  });
});

describe('el rótulo de los niveles de un muro', () => {
  const n = (numero: number) => ({ numero, etiqueta: `${numero} PB +3.00` });
  it('con un nivel dice cuál; con dos, los dos; con tres o más, la lista con «y»', () => {
    expect(rotuloDeNiveles([])).toBeNull();
    expect(rotuloDeNiveles([n(1)])).toBe('Nivel 1 PB +3.00');
    expect(rotuloDeNiveles([n(1), n(2)])).toBe('Castillos en los niveles 1 y 2');
    expect(rotuloDeNiveles([n(1), n(2), n(3)])).toBe('Castillos en los niveles 1, 2 y 3');
  });
});
