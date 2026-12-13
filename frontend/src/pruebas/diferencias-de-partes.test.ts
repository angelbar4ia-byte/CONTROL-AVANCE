/**
 * El resumen de diferencias de una parte, en palabras (fase 4.1; D-659 §4). Qué cambia lo calcula el servidor: aquí solo se dice.
 */

import { describe, expect, it } from 'vitest';

import { hayCambios, textoDelDelta, textoDelResumen } from '@/partes/diferencias';

const base = { n_suben: 0, n_bajan: 0, n_iguales: 0, n_sin_medir: 0, delta_importe: '0' };

describe('textoDelResumen', () => {
  it('dice cuántos suben, cuántos bajan y cuánto cambia el importe', () => {
    expect(textoDelResumen({ ...base, n_suben: 2, n_bajan: 1, delta_importe: '1250' })).toBe('2 suben · 1 baja · +$1,250.00');
    expect(textoDelResumen({ ...base, n_suben: 1, delta_importe: '10' })).toBe('1 sube · +$10.00');
    expect(textoDelResumen({ ...base, n_bajan: 3, delta_importe: '-100.5' })).toBe('3 bajan · −$100.50');
  });

  it('sin cambios distingue lo medido que coincide de lo que nadie ha medido', () => {
    expect(textoDelResumen({ ...base, n_iguales: 4 })).toBe('Lo medido coincide con el presupuesto');
    expect(textoDelResumen({ ...base, n_sin_medir: 4 })).toBe('Sin cambios');
  });
});

describe('textoDelDelta', () => {
  it('lleva el signo y no inventa uno para el cero', () => {
    expect(textoDelDelta('0')).toBe('$0.00');
    expect(textoDelDelta('-0.001')).toBe('−$0.00');
    expect(textoDelDelta(5)).toBe('+$5.00');
    expect(textoDelDelta('abc')).toBe('$0.00');
  });
});

describe('hayCambios', () => {
  it('hay cambios si algo sube o baja', () => {
    expect(hayCambios({ n_suben: 0, n_bajan: 0 })).toBe(false);
    expect(hayCambios({ n_suben: 0, n_bajan: 1 })).toBe(true);
  });
});
