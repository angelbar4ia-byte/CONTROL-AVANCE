import { describe, expect, it } from 'vitest';

import { motivoDeQueNoCuenta } from './ArtefactosDelPresupuesto';

describe('el alcance de un artefacto (manera 4)', () => {
  it('un concepto con su partida cuenta y no lleva motivo', () => {
    expect(motivoDeQueNoCuenta({ estado: 'cuenta' })).toBeNull();
  });
  it('lo que no cuenta dice por qué, no calla', () => {
    expect(motivoDeQueNoCuenta({ estado: 'falta_partida' })).toBe('Falta su partida en el presupuesto');
    expect(motivoDeQueNoCuenta({ estado: 'propuesto' })).toBe('Concepto en solicitud');
    expect(motivoDeQueNoCuenta({ estado: 'unidad_no_admitida' })).toBe('Unidad no admitida');
  });
});
