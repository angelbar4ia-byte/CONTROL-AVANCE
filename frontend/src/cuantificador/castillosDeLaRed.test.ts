import { describe, expect, it } from 'vitest';

import {
  castilloBajoElClic,
  castillosDelMuro,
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
