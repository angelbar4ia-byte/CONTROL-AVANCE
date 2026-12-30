/** El Excel del cliente con nuestros precios: qué se revisa antes de bajarlo y con qué se pide. Las cuentas y las columnas las decide el servidor. */

import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import type { CotizacionDeHojaRespuesta, ExcelDelClienteRespuesta } from '@/api/generado/modelo';

const m = vi.hoisted(() => ({ revisar: vi.fn(), llenar: vi.fn(), guardar: vi.fn() }));
vi.mock('@/api/generado/cotizaciones-de-hoja/cotizaciones-de-hoja', () => ({
  revisarExcelDelClienteApiV1CotizacionesDeHojaCotizacionIdExcelDelClientePost: m.revisar,
  descargarExcelDelClienteApiV1CotizacionesDeHojaCotizacionIdExcelDelClienteArchivoPost: m.llenar,
}));
vi.mock('@/api/cliente', () => ({ guardarArchivo: m.guardar }));

import { EnSuExcel } from '@/hojas-de-presupuesto/EnSuExcel';

const REVISION: ExcelDelClienteRespuesta = {
  archivo: 'Clínica.xlsx',
  hojas: ['Portada', 'Catálogo'],
  hoja: 'Catálogo',
  columnas: [
    { letra: 'E', encabezado: 'P.U.' },
    { letra: 'F', encabezado: 'Importe' },
    { letra: 'G', encabezado: null },
  ],
  precio: 'E',
  importe: 'F',
  letra: 'ninguna',
  conceptos: 4,
  con_precio: 3,
  ya_traian: 0,
  sin_cantidad: 1,
  total: '900.00',
  subtotal_cotizado: '1000.00',
  distintas: [{ fila: 5, clave: 'A.1', descripcion: 'Muro de block', unidad: 'm2', suya: '9.000000', cotizada: '10.000000' }],
  sin_precio: [{ fila: 8, clave: null, descripcion: 'Banca', motivo: 'No está en la cotización' }],
  no_estan: [],
  por_completar: [{ fila: 12, texto: 'Total de la obra', importe: null }],
};
const TODO_IGUAL = { ...REVISION, con_precio: 4, sin_cantidad: 0, total: '1000.00', distintas: [], sin_precio: [], por_completar: [] };

const abrir = (extra: Partial<CotizacionDeHojaRespuesta> = {}) =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <EnSuExcel cotizacion={{ id: 'c1', folio: 'COT-0001', cliente: 'Municipio', con_excel_del_cliente: true, ...extra } as CotizacionDeHojaRespuesta} onCerrar={vi.fn()} />
    </QueryClientProvider>,
  );
const seLlena = () => screen.findByRole('status', { name: 'Cómo queda su Excel' });
const bajar = () => screen.getByRole<HTMLButtonElement>('button', { name: 'Descargar su Excel' });
const elegir = (etiqueta: string | RegExp, value: string) => fireEvent.change(screen.getByLabelText(etiqueta), { target: { value } });
const loPedido = () => m.revisar.mock.lastCall?.[1] as Record<string, unknown>;

beforeEach(() => {
  m.revisar.mockReset().mockResolvedValue(REVISION);
  m.llenar.mockReset().mockResolvedValue({ nombre: 'Clínica - COT-0001.xlsx' });
  m.guardar.mockReset();
});

describe('el Excel del cliente con los precios de una cotización', () => {
  it('dice cuántos quedan con precio, cuánto suma y qué no coincide', async () => {
    abrir();
    const queda = await seLlena();
    expect(queda.textContent).toContain('3 de 4');
    expect(queda.textContent).toContain('En 1 dejó la cantidad en blanco: va la cotizada');
    expect(queda.textContent).toContain('$100.00 menos que la cotización, que suma $1,000.00');
    expect(screen.getAllByRole('tab').map((t) => t.textContent)).toEqual(['Con otra cantidad (1)', 'Sin precio (1)', 'Sumas por completar (1)']);
    expect(within(screen.getByRole('table')).getAllByRole('cell').map((x) => x.textContent)).toEqual(['5', 'A.1Muro de block', '9 m2', '10 m2']);
    fireEvent.click(screen.getByRole('tab', { name: /^Sumas/ }));
    expect(screen.getByRole('table', { name: 'Sumas por completar' }).textContent).toContain('Total de la obraNo se sabe qué suma');
  });

  it('si todo coincide no enseña listas, y baja lo mismo que se revisó', async () => {
    m.revisar.mockResolvedValue(TODO_IGUAL);
    abrir();
    expect((await seLlena()).textContent).toContain('Igual que la cotización');
    expect(screen.queryByRole('tablist')).toBeNull();
    fireEvent.click(bajar());
    await waitFor(() => expect(m.guardar).toHaveBeenCalledWith({ nombre: 'Clínica - COT-0001.xlsx' }));
    expect(m.llenar.mock.lastCall).toEqual(['c1', loPedido()]);
  });

  it('manda solo las columnas que se cambiaron, y las cantidades cotizadas si se piden', async () => {
    abrir();
    await seLlena();
    expect(loPedido()).toEqual({ archivo: null, hoja: undefined, nuestras_cantidades: false });
    elegir('Importe', 'nueva');
    await waitFor(() => expect(loPedido()).toEqual({ archivo: null, hoja: undefined, importe: 'nueva', nuestras_cantidades: false }));
    fireEvent.click(await screen.findByLabelText('Cambiar sus cantidades por las cotizadas'));
    await waitFor(() => expect(loPedido()).toMatchObject({ importe: 'nueva', nuestras_cantidades: true }));
    expect(screen.getByText('Se cambia la cantidad de su Excel por la cotizada.')).toBeTruthy();
    // El precio siempre va en alguna.
    expect(within(screen.getByLabelText('Precio unitario')).queryByRole('option', { name: 'No ponerlo' })).toBeNull();
  });

  it('de una hoja sin catálogo se puede volver a la buena', async () => {
    abrir();
    await seLlena();
    elegir('Importe', 'nueva');
    m.revisar.mockRejectedValue(new Error('No se encontró el renglón de encabezados.'));
    elegir('Hoja del Excel', 'Portada');
    expect(await screen.findByText('No se encontró el renglón de encabezados.')).toBeTruthy();
    expect(bajar().disabled).toBe(true);
    expect(screen.queryByRole('status', { name: 'Cómo queda su Excel' })).toBeNull();
    expect(screen.queryByLabelText('Importe')).toBeNull();
    m.revisar.mockResolvedValue(REVISION);
    elegir('Hoja del Excel', 'Catálogo');
    await waitFor(() => expect(bajar().disabled).toBe(false));
    // Las columnas que se habían cambiado eran de otra hoja.
    expect(loPedido()).toEqual({ archivo: null, hoja: 'Catálogo', nuestras_cantidades: false });
  });

  it('sin su Excel no pide nada hasta que se sube uno', async () => {
    abrir({ con_excel_del_cliente: false });
    expect(screen.getByText(/no empezó con un Excel del cliente/)).toBeTruthy();
    expect(bajar().disabled).toBe(true);
    expect(m.revisar).not.toHaveBeenCalled();
    const suyo = new File(['x'], 'suyo.xlsx');
    suyo.arrayBuffer = () => Promise.resolve(new ArrayBuffer(1));
    fireEvent.change(screen.getByLabelText('Excel del cliente'), { target: { files: [suyo] } });
    await seLlena();
    expect((loPedido().archivo as File).name).toBe('suyo.xlsx');
    expect(screen.queryByRole('button', { name: 'Volver al que se importó' })).toBeNull();
  });

  it('con otro Excel avisa si no es el de la cotización, y se puede volver al suyo', async () => {
    abrir();
    await seLlena();
    m.revisar.mockResolvedValue({ ...TODO_IGUAL, archivo: 'otro.xlsx', con_precio: 0 });
    const otro = new File(['x'], 'otro.xlsx');
    otro.arrayBuffer = () => Promise.resolve(new ArrayBuffer(1));
    fireEvent.change(screen.getByLabelText('Usar otro Excel (opcional)'), { target: { files: [otro] } });
    expect((await screen.findByRole('alert')).textContent).toContain('Ningún concepto de este Excel está en la cotización');
    expect(bajar().disabled).toBe(true);
    fireEvent.click(screen.getByRole('button', { name: 'Volver al que se importó' }));
    expect((await seLlena()).textContent).toContain('3 de 4');
    expect(bajar().disabled).toBe(false);
  });
});
