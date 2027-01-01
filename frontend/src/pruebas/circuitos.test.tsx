/** Los circuitos de la hoja: el panel pinta lo que responde el servidor, manda lo que se cambia y sin permiso no trae botones. */

import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { avisoDelAutotrazo } from '@/cuantificador/salidas/autotrazo';
import { useCircuitoAbierto } from '@/cuantificador/salidas/circuitoAbierto';
import { CircuitoDeLaSalida, PanelDeCircuitos, renglonDelCircuito } from '@/cuantificador/salidas/Circuitos';
import { RecorridoAutotrazado } from '@/cuantificador/salidas/RecorridoAutotrazado';

const m = vi.hoisted(() => ({
  mutacion: (fn: unknown) => () => ({ mutateAsync: fn, isPending: false }),
  cuadro: { current: undefined as unknown },
  armar: vi.fn(),
  nuevo: vi.fn(),
  pasar: vi.fn(),
  cambiar: vi.fn(),
  quitar: vi.fn(),
  retrazar: vi.fn(),
}));

vi.mock('@/api/generado/instalaciones-electricas/instalaciones-electricas', () => ({
  useCuadroDeCircuitosApiV1PlanosPlanoIdCircuitosGet: () => ({ data: m.cuadro.current }),
  useArmarCircuitosApiV1PlanosPlanoIdCircuitosArmarPost: m.mutacion(m.armar),
  useNuevoCircuitoApiV1PlanosPlanoIdCircuitosPost: m.mutacion(m.nuevo),
  usePasarSalidasAlCircuitoApiV1CircuitosElectricosCircuitoIdSalidasPut: m.mutacion(m.pasar),
  useCambiarCircuitoApiV1CircuitosElectricosCircuitoIdPut: m.mutacion(m.cambiar),
  useQuitarCircuitoApiV1CircuitosElectricosCircuitoIdDelete: m.mutacion(m.quitar),
}));
vi.mock('@/api/generado/instalaciones-autotrazadas/instalaciones-autotrazadas', () => ({
  useAjustarAManoApiV1RecorridosDeInstalacionRecorridoIdVerticesPut: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useVolverATrazarApiV1RecorridosDeInstalacionRecorridoIdVolverATrazarPost: m.mutacion(m.retrazar),
}));

const circuito = (numero: number, nombre: string, salidas: string[], mas: Record<string, unknown> = {}) => ({
  id: `c${numero}`, numero, clase: nombre.toLowerCase(), nombre, polos: 1, amperes: 20, calibre: '12', tierra: '14', a_mano: false, cuentan: salidas.length, limite: 10, watts: 360,
  salidas: salidas.map((id) => ({ id, nombre: `Contacto ${id}`, espacio: 'Sala' })),
  mangueras: [{ tipo: 'poliducto', diametro: '1/2"', metros: 24.37, de_mas: 0 }], cables: [{ calibre: '12', metros: 48.74, de_mas: 0 }],
  ...mas,
});

const cuadro = (circuitos: unknown[]) => ({ plano_id: 'p1', circuitos, sin_circuito: [], avisos: [], por_armar: null });
const avisos = () => ({ onCambio: vi.fn(), onError: vi.fn() });

beforeEach(() => {
  m.cuadro.current = cuadro([circuito(2, 'Contactos', ['s1', 's2']), circuito(4, 'Mini split', ['k:u'], { amperes: 15, polos: 2, calibre: null, tierra: null, limite: 1, watts: null })]);
  for (const fn of [m.armar, m.nuevo, m.pasar, m.cambiar, m.quitar, m.retrazar]) fn.mockReset().mockResolvedValue({});
  useCircuitoAbierto.setState({ numero: null });
});
afterEach(() => vi.restoreAllMocks());

describe('PanelDeCircuitos', () => {
  it('pinta un renglón por circuito y dice lo que falta', () => {
    render(<PanelDeCircuitos planoId="p1" puedeEditar {...avisos()} />);
    expect(screen.getByText('C2 · Contactos · 2 de 10 · 1 × 20 A · cal. 12 · 24.37 m')).toBeTruthy();
    expect(screen.getByText('C4 · Mini split · 1 de 1 · 2 × 15 A · Sin cable en el catálogo · 24.37 m')).toBeTruthy();
    expect(screen.getByText('Regla general; que lo confirme tu electricista.')).toBeTruthy();
    expect(renglonDelCircuito(circuito(1, 'Alumbrado', [], { mangueras: [] }) as never)).toContain('Sin dato');
  });

  it('abrir un circuito lo resalta, y de ahí se pasa una salida, se crea uno y se cambian pastilla y calibre', async () => {
    const a = avisos();
    render(<PanelDeCircuitos planoId="p1" puedeEditar {...a} />);
    fireEvent.click(screen.getByText(/^C2 · Contactos/));
    expect(useCircuitoAbierto.getState().numero).toBe(2);
    const detalle = within(screen.getByTestId('detalle-del-circuito'));
    fireEvent.change(detalle.getByLabelText(/Contacto s1 1 de/), { target: { value: 'c4' } });
    fireEvent.change(detalle.getByLabelText(/Contacto s2 2 de/), { target: { value: 'nuevo' } });
    fireEvent.change(detalle.getByLabelText('Pastilla de C2 · Contactos'), { target: { value: '30' } });
    fireEvent.change(detalle.getByLabelText('Calibre de C2 · Contactos'), { target: { value: '10' } });
    await waitFor(() => expect(a.onCambio).toHaveBeenCalledTimes(4));
    expect(m.pasar).toHaveBeenCalledWith({ circuitoId: 'c4', data: { salidas: ['s1'] } });
    expect(m.nuevo).toHaveBeenCalledWith({ planoId: 'p1', data: { salidas: ['s2'] } });
    expect(m.cambiar).toHaveBeenCalledWith({ circuitoId: 'c2', data: { amperes: 30 } });
    expect(m.cambiar).toHaveBeenCalledWith({ circuitoId: 'c2', data: { calibre: '10' } });
  });

  it('volver a armar pregunta solo si hay algo cambiado a mano', async () => {
    const pregunta = vi.spyOn(window, 'confirm').mockReturnValue(false);
    const { rerender } = render(<PanelDeCircuitos planoId="p1" puedeEditar {...avisos()} />);
    fireEvent.click(screen.getByText('Volver a armar los circuitos'));
    await waitFor(() => expect(m.armar).toHaveBeenCalledTimes(1));
    expect(pregunta).not.toHaveBeenCalled();
    m.cuadro.current = cuadro([circuito(2, 'Contactos', ['s1'], { a_mano: true })]);
    rerender(<PanelDeCircuitos planoId="p1" puedeEditar {...avisos()} />);
    fireEvent.click(screen.getByText('Volver a armar los circuitos'));
    expect(pregunta).toHaveBeenCalledTimes(1);
    expect(m.armar).toHaveBeenCalledTimes(1);
  });

  it('sin permiso se ve todo y no hay botones que cambien', () => {
    render(<PanelDeCircuitos planoId="p1" puedeEditar={false} {...avisos()} />);
    fireEvent.click(screen.getByText(/^C2 · Contactos/));
    expect(screen.queryByText('Volver a armar los circuitos')).toBeNull();
    expect(screen.queryByRole('combobox')).toBeNull();
    expect(screen.getByText(/Contacto s1/)).toBeTruthy();
  });
});

describe('CircuitoDeLaSalida', () => {
  it('muestra el circuito de la salida suelta o de las de un mueble y la pasa a otro', async () => {
    const a = avisos();
    render(<CircuitoDeLaSalida planoId="p1" salidaId="k" puedeEditar {...a} />);
    fireEvent.change(screen.getByLabelText('Circuito de Contacto k:u'), { target: { value: 'c2' } });
    await waitFor(() => expect(m.pasar).toHaveBeenCalledWith({ circuitoId: 'c2', data: { salidas: ['k:u'] } }));
  });
});

describe('textos de la eléctrica', () => {
  it('el aviso al poner la salida dice su circuito', () => {
    expect(avisoDelAutotrazo({ recorridos: ['a', 'b'], circuito: { numero: 2, nombre: 'Contactos' } })).toBe(' Quedó en C2 · Contactos.');
  });

  it('en arco, el botón es «Arco del otro lado»', async () => {
    const a = avisos();
    render(<RecorridoAutotrazado recorridoId="r1" trazado="auto" nombre="Ducto 1" puedeEditar enArco {...a} />);
    expect(screen.queryByText('Mover el codo')).toBeNull();
    fireEvent.click(screen.getByLabelText('Arco del otro lado de Ducto 1'));
    await waitFor(() => expect(a.onCambio).toHaveBeenCalledWith('Ducto 1: el arco cambió de lado.'));
  });
});
