import { describe, expect, it } from 'vitest';

import { PESTANAS, pestanaEfectiva, pestanasVisibles } from './pestanas';

const claves = (p: { puedeVerTrabajos: boolean; puedePonerPeso: boolean }) => pestanasVisibles(p).map((d) => d.clave);

describe('pestañas del panel lateral', () => {
  it('trae las nueve pestañas en su orden', () => {
    expect(PESTANAS.map((p) => p.clave)).toEqual([
      'presupuesto',
      'planos',
      'mediciones',
      'trazos',
      'elementos',
      'trabajos',
      'arbol',
      'artefacto',
      'parametrico',
    ]);
  });

  it('Trabajos solo la ve quien ve costos, y Árbol solo quien pone peso', () => {
    expect(claves({ puedeVerTrabajos: false, puedePonerPeso: false })).toEqual([
      'presupuesto',
      'planos',
      'mediciones',
      'trazos',
      'elementos',
      'artefacto',
      'parametrico',
    ]);
    expect(claves({ puedeVerTrabajos: true, puedePonerPeso: false })).toContain('trabajos');
    expect(claves({ puedeVerTrabajos: true, puedePonerPeso: false })).not.toContain('arbol');
    expect(claves({ puedeVerTrabajos: false, puedePonerPeso: true })).toContain('arbol');
    expect(claves({ puedeVerTrabajos: true, puedePonerPeso: true })).toHaveLength(9);
  });

  it('una pestaña recordada que el rol no ve cae en Presupuesto', () => {
    const sinPermisos = { puedeVerTrabajos: false, puedePonerPeso: false };
    expect(pestanaEfectiva('trabajos', sinPermisos)).toBe('presupuesto');
    expect(pestanaEfectiva('arbol', sinPermisos)).toBe('presupuesto');
    expect(pestanaEfectiva('trazos', sinPermisos)).toBe('trazos');
    expect(pestanaEfectiva('trabajos', { puedeVerTrabajos: true, puedePonerPeso: false })).toBe('trabajos');
  });

  it('solo Planos, Mediciones, Trazos y Trabajos llevan contador', () => {
    expect(PESTANAS.filter((p) => p.contador).map((p) => p.clave)).toEqual(['planos', 'mediciones', 'trazos', 'trabajos']);
  });
});
