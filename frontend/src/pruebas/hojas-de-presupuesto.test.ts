import { describe, expect, it } from 'vitest';

import type {
  ComparacionDeCotizacionesRespuesta,
  CotizacionComparableRespuesta,
  ExplosionDeHojaRespuesta,
  HojaRespuesta,
  RenglonDeHojaRespuesta,
  RenglonDelClienteRespuesta,
  VentaRespuesta,
} from '@/api/generado/modelo';
import {
  acumulado,
  buscarInsumos,
  comparacionACsv,
  conCualComparar,
  conQueEntra,
  cuandoSeHace,
  destinosDe,
  enSuCampo,
  estadoDeCotizacion,
  estadoDeLoPedido,
  explosionACsv,
  factorDe,
  fmtCantidad,
  fmtDelPeriodo,
  fmtPct,
  formaDeVenta,
  hojaACsv,
  impideCotizar,
  leerCambio,
  leerCantidad,
  leerCotizacion,
  leerMinimo,
  leerPesos,
  leerSobrecosto,
  loQuePide,
  lugarDe,
  nombreDe,
  numeroEntre,
  porCategoria,
  puedeArmar,
  quedaBajoElMinimo,
  sobrecostoDe,
  sobreElCosto,
  sumaPorPeriodo,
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

  it('el CSV lleva lo que escribió el cliente solo si la hoja nació de su catálogo', () => {
    const ligado = { ...C, clave_cliente: 'A.1', descripcion_cliente: 'Muro, 2 caras', unidad_cliente: 'M²' };
    const csv = (renglones: RenglonDeHojaRespuesta[]) => hojaACsv({ renglones, sin_precio: 0, total: '0' } as unknown as HojaRespuesta);
    expect(csv([C])).not.toContain('del cliente');
    expect(csv([D, ligado])).toContain('Importe,Clave del cliente,Descripción del cliente,Unidad del cliente');
    expect(csv([D, ligado])).toContain('Sin precio,,A.1,"Muro, 2 caras",M²');
    expect(csv([D, ligado])).toContain('D,,D,,,,50,,,');
  });

  it('un renglón sin clave se nombra con el principio de su descripción', () => {
    expect(nombreDe(C)).toBe('C-1');
    expect(nombreDe({ clave: null, descripcion: 'Banca' })).toBe('Banca');
    expect(nombreDe({ clave: null, descripcion: 'x'.repeat(3000) })).toHaveLength(81);
  });

  it('lo que se elige para un texto vale para todas las filas que dicen lo mismo', () => {
    const pide = (fila: number, extra: Partial<RenglonDelClienteRespuesta> = {}) =>
      ({ fila, descripcion: 'Muro', unidad: 'm2', concepto_id: null, sugerencias: ['uno'], ...extra }) as RenglonDelClienteRespuesta;
    const [a, b, otraUnidad, solo, nuevo] = [pide(1), pide(9), pide(2, { unidad: 'pza' }), pide(3, { descripcion: 'Firme', concepto_id: 'firme', sugerencias: [] }), pide(4, { descripcion: 'Banca', sugerencias: [] })];
    const nada = new Map<string, string | null>();
    expect([a, b, otraUnidad, solo, nuevo].map((x) => estadoDeLoPedido(x, nada))).toEqual(['por_revisar', 'por_revisar', 'por_revisar', 'ligado', 'fuera']);
    const una = new Map([[loQuePide(a), 'uno']]);
    expect([a, b, otraUnidad].map((x) => conQueEntra(x, una))).toEqual(['uno', 'uno', null]);
    // También se puede decir que no es ninguno, aunque se haya ligado solo.
    const ninguno = new Map([[loQuePide(a), null], [loQuePide(solo), null]]);
    expect([a, solo].map((x) => [conQueEntra(x, ninguno), estadoDeLoPedido(x, ninguno)])).toEqual([[null, 'fuera'], [null, 'fuera']]);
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
    expect(impideCotizar(h(c('1', '5'), c('0', null)), false, 'proyectos')).toBeNull();
    expect(impideCotizar(h(c('1', '5'), c('2', null)), false, 'proyectos')).toMatch(/Falta el precio de un concepto/);
    expect(impideCotizar(h(c('0', '5')), false, 'proyectos')).toMatch(/Ningún concepto/);
    expect(impideCotizar(h(c('1', '5')), true, 'proyectos')).toMatch(/Duplica/);
    const barata = { ...h(c('1', '5')), bajo_el_minimo: true };
    expect(impideCotizar(barata, false, 'costos')).toMatch(/debajo del mínimo/);
    expect(impideCotizar(barata, false, 'control_obra')).toBeNull();
  });

  it('dice en cuánto queda el sobrecosto antes de guardarlo', () => {
    const f: FormaDeSobrecosto = { modo: 'factor', factor: '0.7', ajusta: 'utilidad', pct: { indirectos: '20', financiamiento: '', utilidad: '10', cargos: '' } };
    expect(sobrecostoDe(f)).toBeCloseTo(42.857, 3);
    // En cascada: 1.20 × 1.10.
    expect(sobrecostoDe({ ...f, modo: 'porcentajes' })).toBeCloseTo(32, 10);
    expect(sobrecostoDe({ ...f, factor: 'x' })).toBeNull();
    expect(factorDe(42.86)).toBe('0.7');
  });

  it('el factor 0.7 cumple un mínimo de 42.86 %, como en el servidor', () => {
    expect(quedaBajoElMinimo(42.8571, '42.86')).toBe(false);
    expect(quedaBajoElMinimo(42.854, '42.86')).toBe(true);
    expect(quedaBajoElMinimo(5, null)).toBe(false);
    expect(quedaBajoElMinimo(null, '10')).toBe(false);
    expect([leerMinimo(' '), leerMinimo('42.86'), leerMinimo('0')]).toEqual([null, '42.86', '0']);
    for (const malo of ['-1', '1001', '1.234', 'x']) expect(leerMinimo(malo)).toBeUndefined();
  });

  it('volver a mandar el sobrecosto guardado manda lo mismo, sin el que se deriva', () => {
    const venta = {
      modo: 'factor',
      factor: '0.700000',
      ajusta: 'utilidad',
      cargos: [
        { concepto: 'indirectos', pct: '20.0000', derivado: false },
        { concepto: 'financiamiento', pct: null, derivado: false },
        { concepto: 'utilidad', pct: '19.0476', derivado: true },
      ],
    } as unknown as VentaRespuesta;
    expect(leerSobrecosto(formaDeVenta(venta))).toEqual({ modo: 'factor', ajusta: 'utilidad', factor: '0.7', indirectos: '20' });
  });

  it('compara con la anterior de la misma hoja; si no hay, con la más cercana', () => {
    const otra = (id: string, creada_en: string, misma_hoja: boolean) => ({ id, creada_en, misma_hoja }) as CotizacionComparableRespuesta;
    const lista = [otra('nueva', '2026-12-20T00:00:00Z', true), otra('ajena', '2026-12-10T00:00:00Z', false), otra('vieja', '2026-12-01T00:00:00Z', true)];
    expect(conCualComparar('2026-12-15T00:00:00Z', lista)?.id).toBe('vieja');
    expect(conCualComparar('2026-11-01T00:00:00Z', lista)?.id).toBe('vieja');
    expect(conCualComparar('2026-12-15T00:00:00Z', [lista[1]!])?.id).toBe('ajena');
    expect(conCualComparar('2026-12-15T00:00:00Z', [])).toBeUndefined();
  });

  it('el CSV de la comparación deja vacío el lado donde el concepto no estaba', () => {
    const c = {
      antes: { folio: 'COT-0001', subtotal: '100' },
      ahora: { folio: 'COT-0002', subtotal: '150' },
      diferencia: '50',
      cambios: [{ tipo: 'agregado', partida: 'Obra negra', clave: 'C-1', descripcion: 'Firme', unidad: 'm2', antes: null, ahora: { cantidad: '5', precio: '10', importe: '50' }, diferencia: '50' }],
    } as unknown as ComparacionDeCotizacionesRespuesta;
    const csv = comparacionACsv(c);
    expect(csv).toContain('Cantidad COT-0001,Cantidad COT-0002');
    expect(csv).toContain('Se agregó,Obra negra,C-1,Firme,m2,,5,,10,,50,50');
    expect(csv).toContain('Subtotal antes de IVA,,,,,,100,150,50');
  });

  it('lee el cambio de costo: sin signo sube y con menos baja', () => {
    expect(['10', '+10', '10 %', '-5.5', '−5.5', '0'].map(leerCambio)).toEqual(['10', '10', '10', '-5.5', '-5.5', '0']);
    for (const malo of ['', '-100', '1001', '1.234', 'mucho']) expect(leerCambio(malo)).toBeNull();
  });

  it('un IVA vacío es «más IVA» y una vigencia vacía es sin vigencia', () => {
    const f = { cliente: ' Ana ', vigencia: '', iva: '', condiciones: ' ' };
    expect(leerCotizacion(f)).toEqual({ cliente: 'Ana', vigencia_dias: null, iva_pct: null, condiciones: null });
    expect(leerCotizacion({ ...f, vigencia: '15', iva: '0' })).toMatchObject({ vigencia_dias: 15, iva_pct: '0' });
    for (const mala of [{ cliente: '' }, { vigencia: '0' }, { vigencia: '400' }, { iva: '101' }, { iva: '-1' }]) expect(typeof leerCotizacion({ ...f, ...mala })).toBe('string');
    expect(estadoDeCotizacion({ estado: 'enviada', vencida: true }).texto).toBe('Vencida');
  });

  it('un campo de números acepta como se escribe el dinero, y avisa de lo que se sale', () => {
    expect(leerPesos(' $24,000.50 ')).toBe('24000.50');
    expect(leerPesos('')).toBeNull();
    expect(['0', '-5', '1.234', '1 000', 'mil', '.'].map(leerPesos)).toEqual(Array(6).fill(undefined));
    expect(numeroEntre(0, 100, 2)('16.5 %')).toBe('16.5');
    expect(numeroEntre(1, 8)('9')).toBeUndefined();
    expect([enSuCampo('24000.5000'), enSuCampo(0), enSuCampo(null)]).toEqual(['24,000.5', '0', '']);
  });

  it('la barra ocupa sus semanas aunque el último mes pase del final de la obra', () => {
    // Ocho semanas son 56 días de los 60 que miden dos meses.
    const barra = lugarDe({ semana: 1, semanas: 8 }, 2, 'mes');
    expect(barra.left).toBe('0%');
    expect(parseFloat(barra.width)).toBeCloseTo(93.33, 2);
    expect(lugarDe({ semana: 3, semanas: 2 }, 4, 'catorcena')).toEqual({ left: '25%', width: '25%' });
    expect(cuandoSeHace({ semana: 3, semanas: 1 }, null)).toBe('Semana 3');
    expect(cuandoSeHace({ semana: 3, semanas: 4 }, '2027-01-04')).toBe('Semana 3 a la 6, del 18 ene 27 al 14 feb 27');
  });

  it('suma por periodo sin arrastrar los errores de los decimales', () => {
    expect(acumulado(['0.10', '0.20', '0.30'])).toEqual([0.1, 0.3, 0.6]);
    expect(sumaPorPeriodo([['0.10', '1.00'], ['0.20', '2.00']])).toEqual([0.3, 3]);
    expect(sumaPorPeriodo([])).toEqual([]);
  });

  it('una cantidad chica del periodo no se ve como cero', () => {
    expect([fmtDelPeriodo('1234.5678'), fmtDelPeriodo('0.0333'), fmtDelPeriodo('0.000012'), fmtDelPeriodo('0')]).toEqual(['1,234.57', '0.0333', '0.000012', '0']);
  });

  it('busca un insumo por clave o descripción, y por tipo', () => {
    const insumos = [
      { clave: 'MAT-CEM', descripcion: 'Cemento gris', categoria: 'material' as const },
      { clave: 'MO-OFI', descripcion: null, categoria: 'mano_obra' as const },
    ];
    expect(buscarInsumos(insumos, ' GRIS ').map((i) => i.clave)).toEqual(['MAT-CEM']);
    expect(buscarInsumos(insumos, 'mo-').map((i) => i.clave)).toEqual(['MO-OFI']);
    expect(buscarInsumos(insumos, 'm', 'mano_obra').map((i) => i.clave)).toEqual(['MO-OFI']);
  });

  it('Super intendente consulta y no arma', () => {
    expect((['proyectos', 'costos', 'control_obra', 'super_intendente'] as const).map(puedeArmar)).toEqual([true, true, true, false]);
  });
});
