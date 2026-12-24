import { fireEvent, render, screen, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import type { CostoDeInsumoRespuesta, HistorialDeCostoRespuesta } from '@/api/generado/modelo';

const respuesta = vi.hoisted(() => ({ data: undefined as unknown }));
vi.mock('@/api/generado/catalogos/catalogos', () => ({
  useHistorialDeCostoDeInsumoApiV1InsumosInsumoIdHistorialDeCostoGet: () => ({ data: respuesta.data, error: null }),
}));

import { marcasDe, tramosDe, trazoDe } from '@/catalogos/graficaDeCosto';
import { HistorialDeCosto } from '@/catalogos/HistorialDeCosto';

const dia = (d: number) => `2026-12-0${d}T12:00:00Z`;
const cambio = (d: number, costo: string | null, extra: Partial<CostoDeInsumoRespuesta> = {}): CostoDeInsumoRespuesta => ({ desde: dia(d), costo, ...extra });
const CAMBIOS = [cambio(1, '8.0000', { origen: 'base', usuario: 'Ana' }), cambio(3, null), cambio(5, '10.0000', { origen: 'almacen', variacion_pct: '25.00' })];

describe('historial de costo de un insumo', () => {
  it('cada costo rige hasta el siguiente y sin costo queda un hueco', () => {
    const hoy = Date.parse(dia(9));
    const tramos = tramosDe(CAMBIOS, hoy);
    expect(tramos.map((t) => [t.costo, t.desde, t.hasta])).toEqual([
      [8, Date.parse(dia(1)), Date.parse(dia(3))],
      [10, Date.parse(dia(5)), hoy],
    ]);
    const enDias = (fecha: number) => (fecha - Date.parse(dia(1))) / 86_400_000;
    expect(trazoDe(tramos, enDias, (c) => c)).toBe('M0 8H2M4 10H8');
    expect(trazoDe(tramosDe([CAMBIOS[0]!, CAMBIOS[2]!], hoy), enDias, (c) => c)).toBe('M0 8H4V10H8');
  });

  it('las marcas son redondas, cubren los costos y nunca bajan de cero', () => {
    expect(marcasDe([8, 10])).toEqual([7, 8, 9, 10, 11]);
    for (const costos of [[0.0035, 0.0041], [12.5], [100, 98_000], [3, 3]]) {
      const marcas = marcasDe(costos);
      expect(marcas.length).toBeGreaterThan(2);
      expect(marcas.length).toBeLessThan(8);
      expect(marcas[0]!).toBeGreaterThanOrEqual(0);
      expect(marcas[0]!).toBeLessThanOrEqual(Math.min(...costos));
      expect(marcas.at(-1)!).toBeGreaterThanOrEqual(Math.max(...costos));
    }
  });

  it('la tabla va de lo más reciente a lo más antiguo y dice cuándo no tuvo costo', () => {
    respuesta.data = { clave: 'BLOCK', descripcion: 'Block hueco', unidad: 'pza', costo: '10.0000', cambios: CAMBIOS } satisfies HistorialDeCostoRespuesta;
    render(<HistorialDeCosto insumoId="i" />);
    const filas = within(screen.getByRole('table', { name: 'Costos que ha tenido' })).getAllByRole('row').slice(1);
    expect(filas.map((f) => f.textContent)).toEqual([
      expect.stringMatching(/\$10\.00\+25\.00 %Almacén/),
      expect.stringContaining('Sin costo'),
      expect.stringMatching(/\$8\.00—CatálogoAna/),
    ]);
  });

  it('la gráfica se recorre con el teclado', () => {
    respuesta.data = { clave: 'BLOCK', descripcion: 'Block hueco', costo: '10.0000', cambios: CAMBIOS };
    render(<HistorialDeCosto insumoId="i" />);
    const grafica = screen.getByRole('img', { name: /Costo de \$8\.00 a \$10\.00/ });
    fireEvent.focus(grafica);
    expect(screen.getByRole('status').textContent).toMatch(/\$10\.00desde.*\+25\.00 %/);
    fireEvent.keyDown(grafica, { key: 'ArrowLeft' });
    expect(screen.getByRole('status').textContent).toContain('$8.00');
  });

  it('sin cambios de costo no dibuja una gráfica', () => {
    respuesta.data = { clave: 'BLOCK', descripcion: 'Block hueco', costo: '8.0000', cambios: [CAMBIOS[0]!] };
    render(<HistorialDeCosto insumoId="i" />);
    expect(screen.queryByRole('img')).toBeNull();
  });
});
