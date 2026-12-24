import { describe, expect, it } from 'vitest';

import type { HojaRespuesta, RenglonDeHojaRespuesta } from '@/api/generado/modelo';
import { destinosDe, fmtCantidad, hojaACsv, leerCantidad, puedeArmar } from '@/hojas-de-presupuesto/reglas';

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

  it('Super intendente consulta y no arma', () => {
    expect((['proyectos', 'costos', 'control_obra', 'super_intendente'] as const).map(puedeArmar)).toEqual([true, true, true, false]);
  });
});
