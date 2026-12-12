import { describe, expect, it } from 'vitest';

import {
  BORRADOR_DE_TIPO_VACIO,
  borradorDeTipo,
  nombreDelTipo,
  opcionesDeTipo,
  peticionDeAcabado,
  peticionDeTipo,
  resumenDeAcabado,
} from './tiposDeEspacio';

describe('opcionesDeTipo', () => {
  it('sin catálogo ofrece los 13 base', () => {
    expect(opcionesDeTipo(undefined)).toHaveLength(13);
    expect(opcionesDeTipo([])).toHaveLength(13);
  });
  it('con catálogo usa el de la organización y conserva un tipo guardado que ya no está', () => {
    const cat = [{ clave: 'lavado', nombre: 'Lavado' }];
    expect(opcionesDeTipo(cat).map((t) => t.clave)).toEqual(['lavado']);
    expect(opcionesDeTipo(cat, 'viejo').map((t) => t.clave)).toEqual(['lavado', 'viejo']);
  });
  it('el nombre sale del catálogo, luego de los base, y si no la clave', () => {
    expect(nombreDelTipo('lavado', [{ clave: 'lavado', nombre: 'Cuarto de lavado' }])).toBe('Cuarto de lavado');
    expect(nombreDelTipo('bano', undefined)).toBe('Baño');
    expect(nombreDelTipo('zzz', undefined)).toBe('zzz');
  });
});

describe('peticionDeTipo', () => {
  it('exige nombre y limpia espacios', () => {
    expect(peticionDeTipo(BORRADOR_DE_TIPO_VACIO).ok).toBe(false);
    const r = peticionDeTipo({ ...BORRADOR_DE_TIPO_VACIO, nombre: '  Cuarto   de lavado ', azulejo_altura_m: '1,5', piso: ' Loseta ' });
    expect(r.ok).toBe(true);
    if (r.ok) {
      expect(r.peticion.nombre).toBe('Cuarto de lavado');
      expect(r.peticion.azulejo_altura_m).toBe(1.5);
      expect(r.peticion.piso).toBe('Loseta');
      expect(r.peticion.plafon).toBeNull();
    }
  });
  it('rechaza alturas fuera de 0 a 9 m y nombres largos', () => {
    expect(peticionDeAcabado({ ...BORRADOR_DE_TIPO_VACIO, altura_libre_m: '12' }).ok).toBe(false);
    expect(peticionDeAcabado({ ...BORRADOR_DE_TIPO_VACIO, azulejo_altura_m: '0' }).ok).toBe(false);
    expect(peticionDeAcabado({ ...BORRADOR_DE_TIPO_VACIO, azulejo_altura_m: 'x' }).ok).toBe(false);
    expect(peticionDeTipo({ ...BORRADOR_DE_TIPO_VACIO, nombre: 'x'.repeat(41) }).ok).toBe(false);
  });
  it('todo vacío es un ajuste vacío', () => {
    const r = peticionDeAcabado(BORRADOR_DE_TIPO_VACIO);
    expect(r.ok && Object.values(r.peticion).every((v) => v === null)).toBe(true);
  });
});

describe('borrador y resumen', () => {
  it('ida y vuelta de una fila con decimales como texto', () => {
    const b = borradorDeTipo({ nombre: 'Baño', azulejo_altura_m: '2.10', altura_libre_m: 2.4, piso: null });
    expect(b.azulejo_altura_m).toBe('2.1');
    expect(b.altura_libre_m).toBe('2.4');
    expect(b.piso).toBe('');
  });
  it('resume lo capturado', () => {
    expect(resumenDeAcabado({})).toBe('sin acabado capturado');
    expect(resumenDeAcabado({ azulejo_altura_m: '2.10', piso: 'Loseta' })).toBe('azulejo 2.1 m · piso Loseta');
  });
});
