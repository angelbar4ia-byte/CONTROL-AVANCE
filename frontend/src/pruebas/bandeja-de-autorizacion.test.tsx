/** La bandeja de autorización (fase 1.4): Control de obra autoriza eligiendo el capítulo; Costos solo ve. */

import { fireEvent, render, screen, waitFor, cleanup } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const m = vi.hoisted(() => ({
  bandeja: { current: [] as unknown[] },
  autorizar: vi.fn(),
  rechazar: vi.fn(),
}));

vi.mock('@/api/generado/biblioteca-de-elementos/biblioteca-de-elementos', () => ({
  useBandejaDeAutorizacionApiV1PropuestasDeEstructuraBandejaGet: () => ({ data: m.bandeja.current, isLoading: false }),
  useCapitulosDelCatalogoApiV1PropuestasDeEstructuraCapitulosGet: () => ({
    data: [
      { prefijo: 'BAP', conceptos: 3, siguiente_clave: 'BAP-01011' },
      { prefijo: 'EST', conceptos: 9, siguiente_clave: 'EST-02311' },
    ],
  }),
  useAutorizarPropuestaApiV1PropuestasDeEstructuraPropuestaIdAutorizarPost: () => ({ mutateAsync: m.autorizar, isPending: false }),
  useRechazarPropuestaApiV1PropuestasDeEstructuraPropuestaIdRechazarPost: () => ({ mutateAsync: m.rechazar, isPending: false }),
}));
vi.mock('@/app/queryClient', () => ({ queryClient: { invalidateQueries: vi.fn() } }));

import { BandejaDeAutorizacion } from '@/cuantificador/elementos/BandejaDeAutorizacion';

const PROPUESTA = {
  id: 'p1', elemento_clave: 'LOSA-MACIZA', concepto_clave: 'EJ-800', clase: 'concepto_nuevo', estado: 'pendiente', version: null,
  resumen: 'Concepto nuevo', cambios: [], motivos: [], destajo_por_definir: null, propuso_nombre: 'Ana', propuso_rol: 'costos',
  propuesto_en: '2026-12-01T00:00:00Z', decidio_nombre: null, decidio_rol: null, decidido_en: null, motivo: null,
  descripcion: 'Losa maciza por m²', unidad: 'm2', prefijo: 'EST',
};

beforeEach(() => {
  m.bandeja.current = [PROPUESTA];
  m.autorizar.mockReset().mockResolvedValue({ version: 1, clave_definitiva: 'EST-02311' });
  m.rechazar.mockReset().mockResolvedValue(undefined);
});
afterEach(cleanup);

describe('BandejaDeAutorizacion', () => {
  it('Control de obra elige el capítulo, ve la clave que recibiría y autoriza', async () => {
    render(<BandejaDeAutorizacion rol="control_obra" />);
    expect(screen.getByText(/Losa maciza por m²/)).toBeInTheDocument();
    expect(screen.getByText('recibiría EST-02311')).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('Capítulo de EJ-800'), { target: { value: 'BAP' } });
    expect(screen.getByText('recibiría BAP-01011')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Autorizar' }));
    await waitFor(() => expect(m.autorizar).toHaveBeenCalledWith({ propuestaId: 'p1', data: { prefijo: 'BAP' } }));
  });

  it('Control de obra rechaza con su motivo', async () => {
    vi.spyOn(window, 'prompt').mockReturnValue('Ya existe');
    render(<BandejaDeAutorizacion rol="control_obra" />);
    fireEvent.click(screen.getByRole('button', { name: 'Rechazar' }));
    await waitFor(() => expect(m.rechazar).toHaveBeenCalledWith({ propuestaId: 'p1', data: { motivo: 'Ya existe' } }));
  });

  it('Costos ve la bandeja sin botones', () => {
    render(<BandejaDeAutorizacion rol="costos" />);
    expect(screen.getByText('Lo autoriza Control de obra.')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Autorizar' })).not.toBeInTheDocument();
  });

  it('otros roles no ven la bandeja', () => {
    const { container } = render(<BandejaDeAutorizacion rol="residente" />);
    expect(container).toBeEmptyDOMElement();
  });
});
