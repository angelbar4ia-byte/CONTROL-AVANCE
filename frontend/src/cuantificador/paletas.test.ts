import { describe, expect, it } from 'vitest';

import { ATAJOS as TECLAS } from './atajos';
import {
  elementosDeConstruir,
  herramientasDeConstruir,
  herramientasDelNivel,
  HERRAMIENTAS,
  HERRAMIENTAS_COMUNES,
  HERRAMIENTAS_DE_CONSTRUIR,
  HERRAMIENTAS_DE_MEDIR,
} from './paletas';

const elementos = [
  { id: 'c', clave: 'EJ-100', nombre: 'Castillo', tipo: 'castillo' },
  { id: 'z', clave: 'EJ-200', nombre: 'Zapata aislada', tipo: 'zapata' },
  { id: 't', clave: 'EJ-300', nombre: 'Trabe', tipo: 'lineal' },
  { id: 'l', clave: 'EJ-400', nombre: 'Losa', tipo: 'losa' },
  { id: 'x', clave: 'EJ-500', nombre: 'Raro', tipo: 'otro' },
];
const claves = (l: readonly { clave: string }[]) => l.map((e) => e.clave);

describe('paletas Medir y Construir', () => {
  it('reparten todas las herramientas sin repetir ninguna', () => {
    const todas = [...HERRAMIENTAS_COMUNES, ...HERRAMIENTAS_DE_MEDIR, ...HERRAMIENTAS_DE_CONSTRUIR];
    expect(new Set(todas).size).toBe(todas.length);
    // Nada de lo que ya existía se pierde: lo que no está en una paleta es la escala (barra de funciones) y la nota (se agrega aparte).
    const sinPaleta = HERRAMIENTAS.filter((h) => !todas.includes(h));
    expect(sinPaleta).toEqual(['escala']);
    expect(todas.filter((h) => !HERRAMIENTAS.includes(h))).toEqual(['nota']);
  });

  it('cada atajo existente sigue apuntando a una herramienta que alguna paleta ofrece', () => {
    const ofrecidas = new Set<string>([...HERRAMIENTAS_COMUNES, ...HERRAMIENTAS_DE_MEDIR, ...HERRAMIENTAS_DE_CONSTRUIR, 'escala']);
    for (const herramienta of Object.values(TECLAS)) expect(ofrecidas.has(herramienta)).toBe(true);
    expect(TECLAS.q).toBe('muro');
  });

  it('Construir se filtra por el nivel de la hoja', () => {
    expect(herramientasDeConstruir('cimentacion')).toEqual(['muro']);
    expect(herramientasDeConstruir('planta')).toEqual(['muro', 'vano', 'cancel_bano', 'domo']);
    expect(herramientasDeConstruir('azotea')).toEqual(['muro', 'vano', 'cancel_bano', 'domo']);
  });

  it('una hoja sin nivel no filtra nada', () => {
    expect(herramientasDeConstruir(null)).toEqual(HERRAMIENTAS_DE_CONSTRUIR);
    expect(herramientasDelNivel(HERRAMIENTAS, null)).toEqual(HERRAMIENTAS);
  });

  it('el nivel quita solo lo de Construir que no le toca; Medir y lo común quedan', () => {
    const enCimentacion = herramientasDelNivel(HERRAMIENTAS, 'cimentacion');
    expect(enCimentacion).not.toContain('vano');
    expect(enCimentacion).not.toContain('domo');
    expect(enCimentacion).toContain('muro');
    for (const h of [...HERRAMIENTAS_COMUNES, ...HERRAMIENTAS_DE_MEDIR, 'escala' as const].filter((x) => HERRAMIENTAS.includes(x))) expect(enCimentacion).toContain(h);
  });
});

describe('elementos de la biblioteca en Construir', () => {
  it('cada nivel ofrece los que le tocan', () => {
    expect(claves(elementosDeConstruir(elementos, 'cimentacion', null))).toEqual(['EJ-200', 'EJ-300']);
    expect(claves(elementosDeConstruir(elementos, 'planta', null))).toEqual(['EJ-100', 'EJ-300', 'EJ-400']);
    expect(claves(elementosDeConstruir(elementos, 'azotea', null))).toEqual(['EJ-300', 'EJ-400']);
  });

  it('sin nivel se ofrecen todos los de un tipo conocido', () => {
    expect(claves(elementosDeConstruir(elementos, null, null))).toEqual(['EJ-100', 'EJ-200', 'EJ-300', 'EJ-400']);
  });

  it('el tipo activo deja solo los que se trazan con ese tipo', () => {
    expect(claves(elementosDeConstruir(elementos, 'planta', 'conteo'))).toEqual(['EJ-100']);
    expect(claves(elementosDeConstruir(elementos, 'planta', 'lineal'))).toEqual(['EJ-300']);
    expect(claves(elementosDeConstruir(elementos, 'planta', 'area'))).toEqual(['EJ-400']);
  });

  it('el elemento que se está colocando no desaparece aunque otro filtro lo esconda', () => {
    expect(claves(elementosDeConstruir(elementos, 'cimentacion', 'area', 'c'))).toEqual(['EJ-100']);
  });
});
