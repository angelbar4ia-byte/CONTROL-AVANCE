import { describe, expect, it } from 'vitest';

import { PESTANAS, pestanaEfectiva, pestanasVisibles } from './pestanas';

const claves = (p: { puedeVerTrabajos: boolean; puedePonerPeso: boolean; puedeSolicitar?: boolean }) => pestanasVisibles(p).map((d) => d.clave);

describe('pestañas del panel lateral', () => {
  it('trae las once pestañas en el orden del modelo', () => {
    expect(PESTANAS.map((p) => p.clave)).toEqual([
      'planos',
      'arbol',
      'presupuesto',
      'trazos',
      'mediciones',
      'espacios',
      'elementos',
      'artefacto',
      'parametrico',
      'trabajos',
      'solicitud',
    ]);
  });

  it('Trabajos solo la ve quien ve costos, y Árbol solo quien pone peso', () => {
    expect(claves({ puedeVerTrabajos: false, puedePonerPeso: false })).toEqual([
      'planos',
      'presupuesto',
      'trazos',
      'mediciones',
      'espacios',
      'elementos',
      'artefacto',
      'parametrico',
    ]);
    expect(claves({ puedeVerTrabajos: true, puedePonerPeso: false })).toContain('trabajos');
    expect(claves({ puedeVerTrabajos: true, puedePonerPeso: false })).not.toContain('arbol');
    expect(claves({ puedeVerTrabajos: false, puedePonerPeso: true })).toContain('arbol');
    expect(claves({ puedeVerTrabajos: true, puedePonerPeso: true })).toHaveLength(10);
  });

  it('Solicitud solo la ve quien solicita (el residente)', () => {
    expect(claves({ puedeVerTrabajos: false, puedePonerPeso: false })).not.toContain('solicitud');
    expect(claves({ puedeVerTrabajos: false, puedePonerPeso: false, puedeSolicitar: true })).toContain('solicitud');
    expect(pestanaEfectiva('solicitud', { puedeVerTrabajos: false, puedePonerPeso: false })).toBe('presupuesto');
    expect(pestanaEfectiva('solicitud', { puedeVerTrabajos: false, puedePonerPeso: false, puedeSolicitar: true })).toBe('solicitud');
  });

  it('una pestaña recordada que el rol no ve cae en Presupuesto', () => {
    const sinPermisos = { puedeVerTrabajos: false, puedePonerPeso: false };
    expect(pestanaEfectiva('trabajos', sinPermisos)).toBe('presupuesto');
    expect(pestanaEfectiva('arbol', sinPermisos)).toBe('presupuesto');
    expect(pestanaEfectiva('trazos', sinPermisos)).toBe('trazos');
    expect(pestanaEfectiva('trabajos', { puedeVerTrabajos: true, puedePonerPeso: false })).toBe('trabajos');
  });

  it('solo Planos, Mediciones, Trazos y Trabajos llevan contador', () => {
    expect(PESTANAS.filter((p) => p.contador).map((p) => p.clave)).toEqual(['planos', 'trazos', 'mediciones', 'trabajos']);
  });
});
