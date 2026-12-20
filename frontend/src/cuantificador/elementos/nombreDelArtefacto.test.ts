import { describe, expect, it } from 'vitest';

import { descriptorDelArtefacto, estadoDelArtefacto, nombreCompletoDelArtefacto, rotuloDeTrazo } from './nombreDelArtefacto';

const confinado = { nombre: 'Muro confinado tipo I', version: 2, validacion: 'validada', tipo: 'confinado', material: 'tabique_rojo' };

describe('nombre del artefacto', () => {
  it('lleva la versión y el estado', () => {
    expect(nombreCompletoDelArtefacto(confinado)).toBe('Muro confinado tipo I · v2 · validada');
    expect(nombreCompletoDelArtefacto({ ...confinado, validacion: 'por_validar' })).toBe('Muro confinado tipo I · v2 · por validar');
    expect(estadoDelArtefacto({ validacion: 'otra' })).toBe('por validar');
  });
  it('el descriptor dice tipo y material', () => {
    expect(descriptorDelArtefacto(confinado)).toBe('Muro confinado · tabique rojo');
    expect(descriptorDelArtefacto(confinado, () => 'Tabique rojo')).toBe('Muro confinado · Tabique rojo');
    expect(descriptorDelArtefacto({})).toBe('');
  });
  it('el rótulo de trazo', () => {
    expect(rotuloDeTrazo(confinado, 'Nivel 1', 'Obra gris')).toBe('Trazando con: Muro confinado tipo I · v2 · validada · Nivel 1 · Obra gris');
    expect(rotuloDeTrazo(confinado, null, null)).toBe('Trazando con: Muro confinado tipo I · v2 · validada · sin nivel · sin etapa');
    expect(rotuloDeTrazo(null, 'Nivel 1', null)).toBe('Trazando con: Sin plantilla');
  });
  it('el rótulo lleva la clave del catálogo primero; sin clave (o en blanco) queda igual que siempre', () => {
    expect(rotuloDeTrazo({ ...confinado, clave: 'MURO-CONF-01' }, 'Planta baja', 'Obra gris')).toBe(
      'Trazando con: MURO-CONF-01 · Muro confinado tipo I · v2 · validada · Planta baja · Obra gris',
    );
    expect(rotuloDeTrazo({ ...confinado, clave: null }, 'Nivel 1', null)).toBe('Trazando con: Muro confinado tipo I · v2 · validada · Nivel 1 · sin etapa');
    expect(rotuloDeTrazo({ ...confinado, clave: '  ' }, 'Nivel 1', null)).toBe('Trazando con: Muro confinado tipo I · v2 · validada · Nivel 1 · sin etapa');
  });
});
