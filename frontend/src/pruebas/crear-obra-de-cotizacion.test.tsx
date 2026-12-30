/** La obra que nace de una cotización aceptada: con qué semanas, desde cuándo y qué días se trabajan. Las semanas las calcula el servidor. */

import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import type { CotizacionDeHojaRespuesta, HojaRespuesta, ObraDeCotizacionRespuesta, ProgramaParaLaObraRespuesta } from '@/api/generado/modelo';

const m = vi.hoisted(() => ({ crear: vi.fn(), cotizaciones: vi.fn(), programa: vi.fn() }));
vi.mock('@/api/generado/cotizaciones-de-hoja/cotizaciones-de-hoja', () => ({
  crearObraDeCotizacionApiV1CotizacionesDeHojaCotizacionIdObraPost: m.crear,
  useListarCotizacionesDeHojaApiV1HojasDePresupuestoHojaIdCotizacionesGet: m.cotizaciones,
  useProgramaParaLaObraApiV1CotizacionesDeHojaCotizacionIdProgramaGet: m.programa,
}));
vi.mock('@/api/generado/proyectos/proyectos', () => ({
  useListarProyectosApiV1ProyectosGet: () => ({ data: [{ id: 'p1', clave: 'PRO', nombre: 'Proyecto' }] }),
  useListarClustersApiV1ClustersGet: () => ({ data: [{ id: 'k1', proyecto_id: 'p1', clave: 'CLU', nombre: 'Cluster' }] }),
}));
vi.mock('@/api/generado/usuarios/usuarios', () => ({ useListarUsuariosApiV1UsuariosGet: () => ({ data: [] }) }));

import { Cotizaciones } from '@/hojas-de-presupuesto/Cotizaciones';
import { loQueTieneSemanas, obraCreada } from '@/hojas-de-presupuesto/reglas';

const PROGRAMA: ProgramaParaLaObraRespuesta = { semanas: 16, arranque: '2027-01-04', propias: 40, de_su_partida: 12, en_toda_la_obra: 5 };
const CREADA: ObraDeCotizacionRespuesta = { obra_id: 'o1', partidas_sin_lugar: [], actividades_generadas: 57, motivo_sin_generar: null, programa: PROGRAMA };
const cotizacion = { id: 'c1', folio: 'COT-0001', estado: 'aceptada', costo_directo: '1000.00', creada_en: '2026-12-01T00:00:00Z', obra_id: null } as CotizacionDeHojaRespuesta;

function abrir() {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <Cotizaciones hoja={{ id: 'h1', renglones: [] } as unknown as HojaRespuesta} rol="control_obra" />
    </QueryClientProvider>,
  );
  fireEvent.click(screen.getByRole('button', { name: 'Crear la obra' }));
  fireEvent.change(screen.getByLabelText('Cluster'), { target: { value: 'k1' } });
  fireEvent.change(screen.getByLabelText('Clave de la obra'), { target: { value: ' ROBLES 01 ' } });
}
const boton = () => screen.getByRole('dialog').querySelector<HTMLButtonElement>('button[type=submit]')!;
const loPedido = async () => {
  fireEvent.click(boton());
  await waitFor(() => expect(m.crear).toHaveBeenCalled());
  return m.crear.mock.lastCall?.[1] as Record<string, unknown>;
};

beforeEach(() => {
  m.crear.mockReset().mockResolvedValue(CREADA);
  m.cotizaciones.mockReturnValue({ data: [cotizacion] });
  m.programa.mockReturnValue({ data: PROGRAMA });
});

describe('crear la obra de una cotización aceptada', () => {
  it('nace con las semanas y el arranque del presupuesto, de lunes a sábado', async () => {
    abrir();
    expect(screen.getByText(loQueTieneSemanas(PROGRAMA))).toBeTruthy();
    expect(await loPedido()).toEqual({
      cluster_id: 'k1',
      clave: 'ROBLES 01',
      plantas: null,
      residente_id: null,
      fecha_inicio: '2027-01-04',
      con_programa: true,
      dias_habiles: [1, 2, 3, 4, 5, 6],
    });
    expect((await screen.findByRole('status')).textContent).toBe(obraCreada('ROBLES 01', CREADA));
  });

  it('se puede quitar la fecha y cambiar los días', async () => {
    abrir();
    fireEvent.click(screen.getByRole('button', { name: 'sábado' }));
    fireEvent.change(screen.getByLabelText(/^Arranque/), { target: { value: '' } });
    expect(await loPedido()).toMatchObject({ fecha_inicio: null, con_programa: true, dias_habiles: [1, 2, 3, 4, 5] });
  });

  it('se puede crear sin las semanas, y conserva el arranque', async () => {
    abrir();
    fireEvent.click(screen.getByLabelText('Con las semanas del presupuesto'));
    expect(screen.queryByRole('group', { name: 'Días hábiles' })).toBeNull();
    expect(await loPedido()).toMatchObject({ fecha_inicio: '2027-01-04', con_programa: false });
  });

  it('sin programa en el presupuesto lo dice, y mientras no lo sabe no deja crearla', async () => {
    m.programa.mockReturnValue({ isLoading: true });
    abrir();
    expect(boton().disabled).toBe(true);
    m.programa.mockReturnValue({ data: { semanas: null, arranque: null, propias: 0, de_su_partida: 0, en_toda_la_obra: 0 } });
    fireEvent.change(screen.getByLabelText('Clave de la obra'), { target: { value: 'ROBLES 02' } });
    expect(screen.getByText(/no tiene programa/)).toBeTruthy();
    expect(screen.queryByLabelText('Con las semanas del presupuesto')).toBeNull();
    expect(await loPedido()).toMatchObject({ clave: 'ROBLES 02', fecha_inicio: null, con_programa: false });
  });

  it('si no se pudo leer el programa se dice, y la obra se puede crear sin él', async () => {
    m.programa.mockReturnValue({ error: { message: 'Sin conexión.' } });
    abrir();
    expect(screen.getByText(/nacería sin él\. Sin conexión\./)).toBeTruthy();
    expect(await loPedido()).toMatchObject({ con_programa: false });
  });

  it('dice de dónde salen las semanas y qué falta por programar', () => {
    expect(loQueTieneSemanas(PROGRAMA)).toBe('Dura 16 semanas. Conceptos: 40 con sus semanas, 12 con las de su partida y 5 sin programar, que duran toda la obra.');
    expect(loQueTieneSemanas({ semanas: 1, propias: 0, de_su_partida: 0, en_toda_la_obra: 1 })).toBe('Dura una semana. Conceptos: 1 sin programar, que dura toda la obra.');
    expect(obraCreada('R-1', CREADA)).toBe('Obra R-1 creada con 57 actividades. Van en las semanas del presupuesto. Por programar: 5, que por ahora duran toda la obra.');
    expect(obraCreada('R-1', { ...CREADA, programa: null, partidas_sin_lugar: ['Extras'] })).toBe('Obra R-1 creada con 57 actividades. Sin etapa del catálogo: Extras.');
    expect(obraCreada('R-1', { ...CREADA, actividades_generadas: 0, motivo_sin_generar: 'Falta un precio.', programa: { ...PROGRAMA, en_toda_la_obra: 0 } })).toBe(
      'Obra R-1 creada con 0 actividades. No se generaron: Falta un precio. Cuando se generen tomarán las semanas del presupuesto.',
    );
  });
});
