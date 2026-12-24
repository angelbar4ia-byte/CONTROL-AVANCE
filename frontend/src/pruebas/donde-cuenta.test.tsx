/**
 * «Dónde cuenta» (A1f): la partida de cada concepto, o por qué no cuenta con la elección ahí mismo; y los renglones de «Sin sumar» de lo que no es un muro.
 */

import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const m = vi.hoisted(() => ({
  rol: 'control_obra',
  renglones: [] as unknown[] | undefined,
  porElegir: [] as unknown[],
  elegir: vi.fn(),
  falla: false,
  refetch: vi.fn(),
}));

vi.mock('@/api/generado/acabados-del-muro-por-capas/acabados-del-muro-por-capas', () => ({
  useDondeCuentaApiV1ObrasObraIdDondeCuentaCosaIdGet: () => ({ data: m.renglones ? { renglones: m.renglones } : undefined, isError: m.falla, refetch: m.refetch }),
  usePartidasDeCapaApiV1ObrasObraIdPartidasDeCapaGet: () => ({ data: { por_elegir: m.porElegir, elegidas: [] } }),
  useElegirPartidaDeCapaApiV1ObrasObraIdPartidasDeCapaPut: () => ({ mutateAsync: m.elegir, isPending: false }),
  getPartidasDeCapaApiV1ObrasObraIdPartidasDeCapaGetQueryKey: () => ['partidas-de-capa'],
}));
vi.mock('@/app/queryClient', () => ({ queryClient: { invalidateQueries: vi.fn(), setQueryData: vi.fn() } }));
vi.mock('@/app/sesion', () => ({ useSesion: () => ({ sesion: { rol: m.rol } }) }));

import { DondeCuenta } from '@/cuantificador/DondeCuenta';
import { ElegirPartidaDeCapa } from '@/cuantificador/panel-lateral/ElegirPartidaDeCapa';

const OPCIONES = [
  { nodo_id: 'n1', nombre: 'VENTANA', ruta: ['CANCELERÍA', 'CANCELERÍA PB', 'VENTANA'] },
  { nodo_id: 'n2', nombre: 'VENTANA', ruta: ['CANCELERÍA', 'CANCELERÍA PB TERRAZA', 'VENTANA'] },
];
const EN_DUDA = { concepto_id: 'c1', clave: 'CAN-01', descripcion: 'Ventana', cuenta: false, partida: null, texto: 'CAN-01 en PLANTA BAJA puede ir en: A, B.', planta_id: 'pb', opciones: OPCIONES };
const CUENTA = { concepto_id: 'c2', clave: 'CAR-02020', descripcion: 'Puerta', cuenta: true, partida: 'CARPINTERÍA PUERTAS › PUERTA', texto: null, planta_id: 'pb', opciones: [] };
const POR_ELEGIR = { concepto_id: 'c1', clave: 'CAN-01', descripcion: 'Ventana', planta_id: 'pb', planta: 'PLANTA BAJA', fachada: false, muros: 0, m2: 0, que: '1 ventana', cantidad: 1, unidad: 'pza', opciones: OPCIONES };

beforeEach(() => {
  m.rol = 'control_obra';
  m.renglones = [CUENTA, EN_DUDA];
  m.porElegir = [POR_ELEGIR];
  m.falla = false;
  m.elegir.mockReset().mockResolvedValue({ por_elegir: [], elegidas: [] });
});

describe('Dónde cuenta', () => {
  it('dice la partida de lo que cuenta y, de lo que no, por qué y entre cuáles elegir', async () => {
    render(<DondeCuenta obraId="o1" cosaId="v1" />);
    expect(screen.getByTestId('donde-cuenta').textContent).toContain('CAR-02020 cuenta en CARPINTERÍA PUERTAS › PUERTA');
    expect(screen.getByText(EN_DUDA.texto)).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: /TERRAZA/ }));
    await waitFor(() => expect(m.elegir).toHaveBeenCalledWith({ obraId: 'o1', data: { concepto_id: 'c1', planta_id: 'pb', fachada: false, nodo_id: 'n2' } }));
  });

  it('quien no puede elegir lo ve, con los botones apagados y a quién le toca', () => {
    m.rol = 'residente';
    render(<DondeCuenta obraId="o1" cosaId="v1" />);
    expect(screen.getByText('La eligen Costos o Control de obra.')).toBeTruthy();
    expect((screen.getByRole('button', { name: /TERRAZA/ }) as HTMLButtonElement).disabled).toBe(true);
  });

  it('no se queda callado mientras busca ni si falla', () => {
    m.renglones = undefined;
    const { container, rerender } = render(<DondeCuenta obraId="o1" cosaId="v1" />);
    expect(container.textContent).toBe('Buscando dónde cuenta…');
    m.falla = true;
    rerender(<DondeCuenta obraId="o1" cosaId="v1" />);
    fireEvent.click(screen.getByRole('button', { name: 'Reintentar' }));
    expect(m.refetch).toHaveBeenCalled();
  });

  it('sin nada que contar, dice lo que se le pida o nada', () => {
    m.renglones = [];
    const { container, rerender } = render(<DondeCuenta obraId="o1" cosaId="v1" />);
    expect(container.textContent).toBe('');
    rerender(<DondeCuenta obraId="o1" cosaId="v1" vacio="Este espacio no tiene nada que contar en una partida." />);
    expect(container.textContent).toContain('no tiene nada que contar');
  });

  it('en «Sin sumar», lo que no es un muro se lee por cuántas cosas son y su planta, sin m²', () => {
    render(<ElegirPartidaDeCapa obraId="o1">{null}</ElegirPartidaDeCapa>);
    const renglon = screen.getByTestId('partida-por-elegir');
    expect(renglon.textContent).toContain('CAN-01 · 1 ventana');
    expect(renglon.textContent).toContain('PLANTA BAJA');
    expect(renglon.textContent).not.toContain('m²');
  });
});
