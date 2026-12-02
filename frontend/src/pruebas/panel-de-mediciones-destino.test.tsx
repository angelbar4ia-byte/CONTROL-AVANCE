/**
 * Una medición se crea sobre el concepto en foco y, si se miden igual (m² con área), se asigna sola a él. Para saberlo hace falta la unidad
 * del concepto, que llega con la lista de actividades: mientras esa lista carga, «Nueva medición» espera (antes la medición nacía sin
 * asignar, y el E2E de mediciones fallaba de forma intermitente al buscar «Quitar la asignación de Losa de cimentación»).
 */

import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const m = vi.hoisted(() => ({ crear: vi.fn(), asignar: vi.fn() }));

vi.mock('@/api/generado/mediciones/mediciones', () => {
  const mut = (fn: unknown) => () => ({ mutateAsync: fn, isPending: false });
  return {
    useAsignarMedicionApiV1MedicionesMedicionIdAsignacionesPost: mut(m.asignar),
    useCrearMedicionApiV1PlanosPlanoIdMedicionesPost: mut(m.crear),
    usePonerElementoEnMedicionApiV1MedicionesMedicionIdElementoPut: mut(vi.fn()),
    useRenombrarMedicionApiV1MedicionesMedicionIdPatch: mut(vi.fn()),
    useEliminarMedicionApiV1MedicionesMedicionIdDelete: mut(vi.fn()),
    useQuitarAsignacionApiV1AsignacionesDeMedicionAsignacionIdDelete: mut(vi.fn()),
  };
});

import { PanelDeMediciones, type DestinoDeMedicion } from '@/cuantificador/PanelDeMediciones';

const DESTINO: DestinoDeMedicion = { actividadId: 'a1', nombre: 'CIM-1 Losa', unidad: 'm²' };

function pintar(extra: { destino: DestinoDeMedicion | null; destinoCargando: boolean }) {
  const onCambio = vi.fn();
  const vista = render(
    <PanelDeMediciones
      planoId="p1"
      mediciones={[]}
      cargando={false}
      actividades={[]}
      elementos={[]}
      conceptoEnFoco="a1"
      onPedirDestino={vi.fn()}
      activaId={null}
      onActivar={vi.fn()}
      onCambio={onCambio}
      onError={vi.fn()}
      {...extra}
    />,
  );
  return { onCambio, vista };
}

describe('PanelDeMediciones · destino que aún carga', () => {
  beforeEach(() => {
    m.crear.mockReset().mockResolvedValue({ id: 'm1' });
    m.asignar.mockReset().mockResolvedValue({});
  });

  it('no deja crear mientras la unidad del concepto no llega', () => {
    pintar({ destino: { ...DESTINO, nombre: '', unidad: null }, destinoCargando: true });
    expect((screen.getByRole('button', { name: /Nueva medición/ }) as HTMLButtonElement).disabled).toBe(true);
  });

  it('con la unidad ya conocida crea la medición y la asigna al concepto', async () => {
    pintar({ destino: DESTINO, destinoCargando: false });
    fireEvent.click(screen.getByRole('button', { name: /Nueva medición/ }));
    fireEvent.change(screen.getByLabelText('Nombre de la medición'), { target: { value: 'Losa de cimentación' } });
    fireEvent.click(screen.getByRole('button', { name: 'Crear medición' }));
    await waitFor(() => expect(m.asignar).toHaveBeenCalledTimes(1));
    expect(m.asignar.mock.calls[0]![0]).toMatchObject({ medicionId: 'm1', data: { actividad_id: 'a1', medida: 'area' } });
  });

  it('si el destino se queda cargando con el formulario abierto, no crea a medias', async () => {
    const { vista } = pintar({ destino: DESTINO, destinoCargando: false });
    fireEvent.click(screen.getByRole('button', { name: /Nueva medición/ }));
    fireEvent.change(screen.getByLabelText('Nombre de la medición'), { target: { value: 'Losa' } });
    vista.rerender(
      <PanelDeMediciones
        planoId="p1" mediciones={[]} cargando={false} actividades={[]} elementos={[]} conceptoEnFoco="a1"
        destino={{ ...DESTINO, unidad: null }} destinoCargando activaId={null} onActivar={vi.fn()} onCambio={vi.fn()} onError={vi.fn()}
      />,
    );
    expect((screen.getByRole('button', { name: 'Crear medición' }) as HTMLButtonElement).disabled).toBe(true);
    expect(m.crear).not.toHaveBeenCalled();
  });
});
