/**
 * «Alinear con otra hoja»: al elegir otra hoja base, lo marcado en la anterior no sirve para la nueva (son coordenadas de otra hoja). La API va simulada.
 */

import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const m = vi.hoisted(() => {
  const calcular = { mutateAsync: vi.fn(), isPending: false };
  const plano = (id: string, nombre: string) => ({ id, nombre, archivo_url: `planos/${id}.dwg`, version: 1 });
  return {
    calcular,
    planos: { data: [plano('ele', 'Instalación eléctrica'), plano('arq', 'Arquitectura PB'), plano('est', 'Estructura PB')] },
    estado: { data: { hoja_base_sugerida: 'arq', candidatas: [{ id: 'arq', nombre: 'Arquitectura PB' }, { id: 'est', nombre: 'Estructura PB' }] } },
    trazos: { data: { features: [] } },
  };
});

vi.mock('@/api/generado/cuantificacion/cuantificacion', () => ({
  useListarPlanosApiV1ObrasObraIdPlanosGet: () => m.planos,
  useArchivoDePlanoApiV1PlanosPlanoIdArchivoGet: () => ({ data: undefined }),
  useTrazosDePlanoApiV1PlanosPlanoIdTrazosGet: () => m.trazos,
}));
vi.mock('@/api/generado/alineacion-de-hojas/alineacion-de-hojas', () => ({
  getAlineacionDeLaHojaApiV1PlanosPlanoIdAlineacionGetQueryKey: () => [],
  useAlineacionDeLaHojaApiV1PlanosPlanoIdAlineacionGet: () => m.estado,
  useCalcularOConfirmarAlineacionApiV1PlanosPlanoIdAlineacionPost: () => m.calcular,
}));
vi.mock('@/api/generado/red-de-muros/red-de-muros', () => ({ useVerRedApiV1PlanosPlanoIdRedDeMurosGet: () => ({ data: undefined }) }));
vi.mock('@/app/queryClient', () => ({ queryClient: { invalidateQueries: vi.fn() } }));

import { AlinearHojas } from '@/cuantificador/alineacion/AlinearHojas';

const hoja = () => within(screen.getByTestId('alinear-hoja'));
const base = () => within(screen.getByTestId('alinear-base'));
const campo = (de: ReturnType<typeof within>) => de.getByLabelText(/^Coordenadas de los dos puntos/) as HTMLInputElement;

function teclear(de: ReturnType<typeof within>, texto: string) {
  fireEvent.change(campo(de), { target: { value: texto } });
  fireEvent.click(de.getByRole('button', { name: /^Usar las coordenadas/ }));
}

function marcarTodo() {
  render(<AlinearHojas obraId="obra" planoId="ele" onCerrar={vi.fn()} onConfirmada={vi.fn()} />);
  teclear(hoja(), '1 2; 3 4');
  teclear(base(), '0 0; 1000 0');
}

const elegirBase = (id: string) => fireEvent.change(screen.getByTestId('alinear-hoja-base'), { target: { value: id } });
const confirmar = () => screen.getByTestId<HTMLButtonElement>('alinear-confirmar');

describe('Alinear con otra hoja: cambiar la hoja base', () => {
  beforeEach(() => {
    m.calcular.mutateAsync.mockReset();
  });

  it('borra lo marcado y tecleado en la base anterior y el resultado, conserva esta hoja y no deja confirmar hasta marcar en la nueva', async () => {
    m.calcular.mutateAsync.mockResolvedValue({ ajuste: null, rechazos: [], aceptable: true });
    marcarTodo();
    await waitFor(() => expect(confirmar().disabled).toBe(false));

    elegirBase('est');
    expect(screen.getByTestId('alinear-base-puntos').textContent).toBe('Marca dos puntos (un clic en cada uno).');
    expect(campo(base()).value).toBe('');
    expect(screen.getByTestId('alinear-hoja-puntos').textContent).toContain('Punto 2: (3.00, 4.00)');
    expect(campo(hoja()).value).toBe('1 2; 3 4');
    expect(screen.getByTestId('alinear-resultado').dataset.aceptable).toBe('pendiente');
    expect(screen.queryByTestId('alinear-aceptable')).toBeNull();
    expect(confirmar().disabled).toBe(true);
    expect(m.calcular.mutateAsync).toHaveBeenCalledTimes(1); // no se calculó la base nueva con los puntos de la anterior

    teclear(base(), '5 5; 6 6');
    await waitFor(() => expect(confirmar().disabled).toBe(false));
    expect(m.calcular.mutateAsync).toHaveBeenLastCalledWith({
      planoId: 'ele',
      data: { plano_base_id: 'est', puntos_hoja: [[1, 2], [3, 4]], puntos_base: [[5, 5], [6, 6]], confirmar: false },
    });
  });

  it('quita el aviso de error de la base anterior', async () => {
    m.calcular.mutateAsync.mockRejectedValue(new Error('No se pudo calcular.'));
    marcarTodo();
    await screen.findByRole('alert');
    // Sin los puntos de la base no se recalcula y el aviso sigue ahí: cambiar de hoja también tiene que quitarlo.
    fireEvent.click(base().getByRole('button', { name: 'Quitar los puntos' }));
    expect(screen.getByRole('alert')).toBeTruthy();

    elegirBase('est');
    expect(screen.queryByRole('alert')).toBeNull();
    expect(confirmar().disabled).toBe(true);
  });
});
