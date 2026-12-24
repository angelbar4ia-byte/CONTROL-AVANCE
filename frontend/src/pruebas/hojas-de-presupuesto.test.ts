import { describe, expect, it } from 'vitest';

import type { ExplosionDeHojaRespuesta, HojaRespuesta, RenglonDeHojaRespuesta } from '@/api/generado/modelo';
import {
  destinosDe,
  estadoDeCotizacion,
  explosionACsv,
  fmtCantidad,
  fmtPct,
  hojaACsv,
  impideCotizar,
  leerCantidad,
  leerCotizacion,
  leerSobrecosto,
  porCategoria,
  puedeArmar,
  sobreElCosto,
  type FormaDeSobrecosto,
} from '@/hojas-de-presupuesto/reglas';

const renglon = (id: string, extra: Partial<RenglonDeHojaRespuesta> = {}): RenglonDeHojaRespuesta =>
  ({ id, parent_id: null, tipo: 'partida', numero: id, nivel: 0, descripcion: id, importe: null, sin_precio: 0, ...extra }) as RenglonDeHojaRespuesta;

const A = renglon('A');
const B = renglon('B', { parent_id: 'A' });
const C = renglon('C', { parent_id: 'B', tipo: 'concepto', clave: 'C-1', unidad: 'm2', cantidad: '2.500000', precio_unitario: null });
const D = renglon('D', { importe: '50.00' });

describe('la hoja de presupuesto', () => {
  it('una partida no se ofrece dentro de sí misma ni de lo que lleva', () => {
    const ids = (r: RenglonDeHojaRespuesta | null) => destinosDe([A, B, C, D], r).map((x) => x.id);
    expect(ids(A)).toEqual(['D']);
    expect(ids(C)).toEqual(['A', 'B', 'D']);
    expect(ids(null)).toEqual(['A', 'B', 'D']);
  });

  it('lee la cantidad con coma de miles y hasta seis decimales; lo demás no es cantidad', () => {
    expect(leerCantidad(' 1,234.5 ')).toBe('1234.5');
    expect(leerCantidad('.0035')).toBe('.0035');
    for (const mala of ['', '-1', '1e3', 'dos', '1.2345678']) expect(leerCantidad(mala)).toBeNull();
    expect(fmtCantidad('0.003500')).toBe('0.0035');
  });

  it('el CSV dice lo que no tiene precio en lugar de ponerlo en cero', () => {
    const csv = hojaACsv({ renglones: [A, C, D], sin_precio: 1, total: '50.00' } as unknown as HojaRespuesta);
    expect(csv).toContain('C,C-1,C,m2,2.5,Sin precio,');
    expect(csv).toContain('faltan 1 sin precio');
  });

  it('el CSV a precio de venta lleva los precios de venta', () => {
    const c = renglon('C', { tipo: 'concepto', cantidad: '1', precio_unitario: '70', importe: '70', precio_venta: '100', importe_venta: '100' });
    const csv = hojaACsv({ renglones: [c], sin_precio: 0, total: '70', total_venta: '100' } as unknown as HojaRespuesta, true);
    expect(csv).toContain('Total a precio de venta,,,,100');
    expect(csv).not.toContain('70');
  });

  it('un factor de 0.7 se lee como 42.86 % sobre el costo', () => {
    expect(fmtPct(sobreElCosto('0.7')!)).toBe('42.86 %');
    for (const malo of ['', '0', '1.2', 'x']) expect(sobreElCosto(malo)).toBeNull();
  });

  it('manda los porcentajes capturados, no el que se deriva ni los vacíos', () => {
    const f: FormaDeSobrecosto = { modo: 'factor', factor: '0.7', ajusta: 'utilidad', pct: { indirectos: '20', financiamiento: '', utilidad: '9', cargos: '' } };
    expect(leerSobrecosto(f)).toEqual({ modo: 'factor', factor: '0.7', ajusta: 'utilidad', indirectos: '20' });
    expect(leerSobrecosto({ ...f, modo: 'porcentajes' })).toEqual({ modo: 'porcentajes', ajusta: 'utilidad', indirectos: '20', utilidad: '9' });
    expect(leerSobrecosto({ ...f, factor: '2' })).toMatch(/entre 0 y 1/);
    expect(leerSobrecosto({ ...f, pct: { ...f.pct, indirectos: '-3' } })).toMatch(/Indirectos/);
    expect(leerSobrecosto({ ...f, modo: 'porcentajes', pct: { indirectos: '', financiamiento: '', utilidad: '', cargos: '' } })).toMatch(/al menos uno|al menos un/);
  });

  it('la explosión se suma por tipo y dice lo que no tiene costo', () => {
    const insumos = [
      { clave: 'A', categoria: 'material', cantidad: '1', costo: '10', importe: '10' },
      { clave: 'B', categoria: 'destajo', cantidad: '1', costo: '50', importe: '50' },
      { clave: 'C', categoria: 'material', cantidad: '2', costo: null, importe: '0' },
    ];
    const e = { insumos, sin_desglose: [{ clave: 'S', descripcion: 'Sub', cantidad: '1', importe: '5', motivo: 'Precio sin matriz' }], total: '65' };
    expect(porCategoria(e.insumos as never)).toEqual([{ categoria: 'destajo', importe: 50 }, { categoria: 'material', importe: 10 }]);
    const csv = explosionACsv(e as unknown as ExplosionDeHojaRespuesta);
    expect(csv).toContain('Sin costo');
    expect(csv).toContain('Sin desglosar: Precio sin matriz');
  });

  it('dice qué impide cotizar; lo que va en cero no estorba', () => {
    const c = (cantidad: string, precio: string | null) => renglon('C', { tipo: 'concepto', cantidad, precio_unitario: precio });
    const h = (...renglones: RenglonDeHojaRespuesta[]) => ({ renglones, archivada_en: null }) as unknown as HojaRespuesta;
    expect(impideCotizar(h(c('1', '5'), c('0', null)), false)).toBeNull();
    expect(impideCotizar(h(c('1', '5'), c('2', null)), false)).toMatch(/Falta el precio de un concepto/);
    expect(impideCotizar(h(c('0', '5')), false)).toMatch(/Ningún concepto/);
    expect(impideCotizar(h(c('1', '5')), true)).toMatch(/Duplica/);
  });

  it('un IVA vacío es «más IVA» y una vigencia vacía es sin vigencia', () => {
    const f = { cliente: ' Ana ', vigencia: '', iva: '', condiciones: ' ' };
    expect(leerCotizacion(f)).toEqual({ cliente: 'Ana', vigencia_dias: null, iva_pct: null, condiciones: null });
    expect(leerCotizacion({ ...f, vigencia: '15', iva: '0' })).toMatchObject({ vigencia_dias: 15, iva_pct: '0' });
    for (const mala of [{ cliente: '' }, { vigencia: '0' }, { vigencia: '400' }, { iva: '101' }, { iva: '-1' }]) expect(typeof leerCotizacion({ ...f, ...mala })).toBe('string');
    expect(estadoDeCotizacion({ estado: 'enviada', vencida: true }).texto).toBe('Vencida');
  });

  it('Super intendente consulta y no arma', () => {
    expect((['proyectos', 'costos', 'control_obra', 'super_intendente'] as const).map(puedeArmar)).toEqual([true, true, true, false]);
  });
});
