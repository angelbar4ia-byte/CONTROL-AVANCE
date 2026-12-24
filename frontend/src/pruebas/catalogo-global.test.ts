import { describe, expect, it } from 'vitest';

import type { ConceptoGlobalRespuesta, RenglonRespuesta, VersionDelCatalogoRespuesta } from '@/api/generado/modelo';
import {
  aEditables,
  aPeticion,
  avisosDe,
  catalogoACsv,
  diasDelPrecio,
  diferenciaPct,
  estadoDeVersion,
  faltaEn,
  filtrar,
  ordenar,
  puedeAutorizar,
  puedePreparar,
  totalPrevio,
  type FormularioDePrecio,
} from '@/catalogo-global/reglas';

const HOY = new Date(2026, 11, 24);

function fila(clave: string, extra: Partial<ConceptoGlobalRespuesta> = {}): ConceptoGlobalRespuesta {
  return {
    concepto_id: clave, clave, tipo: 'concepto', descripcion: `Concepto ${clave}`, unidad: 'm2', familia: 'Obra', elemento_clave: null,
    version: 1, precio_unitario: '100', precio_destajo: '40', precio_desde: '2026-12-01',
    activas: 1, por_autorizar: 0, borradores: 0, por_actualizar: 0, ...extra,
  } as ConceptoGlobalRespuesta;
}

const renglon = (clave: string, extra: Partial<RenglonRespuesta> = {}): RenglonRespuesta =>
  ({
    tipo_hijo: 'insumo', clave, descripcion: clave, unidad: 'pza', categoria: 'material', cantidad: '2.000000', costo_unitario: '10.0000',
    costo_de_catalogo: '12', importe: '20', ...extra,
  }) as RenglonRespuesta;

const formulario = (extra: Partial<FormularioDePrecio> = {}): FormularioDePrecio => ({
  modo: 'matriz', renglones: aEditables([renglon('BLO')]), precio: '', destajo: '', motivo: 'subió el block', ...extra,
});

describe('la lista del catálogo global', () => {
  const sin = fila('C-2', { precio_unitario: null, precio_desde: null, version: null, activas: 0 });
  const muro = fila('C-10', { descripcion: 'Muro de sillar', precio_unitario: '500', precio_desde: '2026-01-05', activas: 2, por_autorizar: 1 });
  const filas = [muro, sin, fila('C-1')];

  it('lo que no tiene precio se dice y no se exporta como cero', () => {
    expect(avisosDe(sin).map((a) => a.etiqueta)).toEqual(['Sin precio']);
    expect(avisosDe(fila('x'))).toEqual([]);
    expect(diasDelPrecio(sin, HOY)).toBeNull();
    expect(catalogoACsv([sin])).toContain('Sin precio');
  });

  it('busca por palabras sueltas y sin acentos, y filtra por lo pendiente', () => {
    const claves = (texto: string, filtro: Parameters<typeof filtrar>[1]['filtro'] = '') =>
      filtrar(filas, { texto, filtro, familia: '' }, HOY).map((f) => f.clave);
    expect(claves('síllar muro')).toEqual(['C-10']);
    expect(claves('', 'por_autorizar')).toEqual(['C-10']);
    expect(claves('', 'varias')).toEqual(['C-10']);
    expect(claves('', 'viejo')).toEqual(['C-10']);
    expect(claves('', 'sin_precio')).toEqual(['C-2']);
  });

  it('ordena la clave como número y deja al final lo que no tiene precio', () => {
    expect(ordenar(filas, 'clave').map((f) => f.clave)).toEqual(['C-1', 'C-2', 'C-10']);
    expect(ordenar(filas, 'precio').map((f) => f.clave)).toEqual(['C-10', 'C-1', 'C-2']);
    expect(ordenar(filas, 'antiguedad').map((f) => f.clave)).toEqual(['C-10', 'C-1', 'C-2']);
  });
});

describe('una versión', () => {
  it('la principal se distingue de las otras activas', () => {
    const v = { estado: 'activa', es_principal: true } as VersionDelCatalogoRespuesta;
    expect(estadoDeVersion(v).etiqueta).toBe('Principal');
    expect(estadoDeVersion({ ...v, es_principal: false }).etiqueta).toBe('Activa');
  });

  it('sin principal, o con la principal en cero, no hay porcentaje', () => {
    expect(diferenciaPct('110', '100')).toBeCloseTo(10);
    expect(diferenciaPct('110', '0')).toBeNull();
    expect(diferenciaPct('110', undefined)).toBeNull();
  });

  it('Costos prepara, Control de obra además autoriza', () => {
    expect([puedePreparar('costos'), puedeAutorizar('costos')]).toEqual([true, false]);
    expect([puedePreparar('control_obra'), puedeAutorizar('control_obra')]).toEqual([true, true]);
    expect([puedePreparar('proyectos'), puedePreparar('super_intendente')]).toEqual([false, false]);
  });
});

describe('preparar un precio', () => {
  it('sin costo capturado cuenta el de catálogo; lo que no tiene ninguno se nombra', () => {
    const renglones = aEditables([renglon('BLO'), renglon('CEM', { costo_unitario: null }), renglon('ARE', { costo_unitario: null, costo_de_catalogo: null })]);
    expect(totalPrevio(renglones)).toEqual({ total: 44, faltan: ['ARE'] });
  });

  it('dice qué falta', () => {
    expect(faltaEn(formulario())).toBeNull();
    expect(faltaEn(formulario({ motivo: ' ' }))).toMatch(/por qué/);
    expect(faltaEn(formulario({ renglones: [] }))).toMatch(/no tiene renglones/);
    expect(faltaEn(formulario({ renglones: [{ ...formulario().renglones[0]!, cantidad: 'x' }] }))).toMatch(/cantidad de BLO/);
    expect(faltaEn(formulario({ modo: 'captura', precio: '100', destajo: '' }))).toMatch(/destajo/);
    expect(faltaEn(formulario({ modo: 'captura', precio: '100', destajo: '101' }))).toMatch(/mayor/);
  });

  it('manda la matriz o el precio, nunca los dos; el costo de una matriz lo pone el servidor', () => {
    const renglones = aEditables([renglon('BLO'), renglon('MTZ', { tipo_hijo: 'concepto', categoria: 'matriz' })]);
    const conMatriz = aPeticion(formulario({ renglones }), 'v1', true);
    expect(conMatriz.precio_unitario).toBeUndefined();
    expect(conMatriz.renglones?.map((r) => r.costo_unitario)).toEqual(['10', null]);
    const capturado = aPeticion(formulario({ modo: 'captura', precio: '100', destajo: '0' }), null, false);
    expect(capturado.renglones).toBeUndefined();
    expect(capturado).toMatchObject({ precio_unitario: '100', precio_destajo: '0', version_id: null, enviar: false });
  });
});
