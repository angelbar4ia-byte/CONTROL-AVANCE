/**
 * Las salidas de instalaciones como artefacto y su recorrido autotrazado (3.3): el artefacto lista sus partes (cada una, un elemento de un concepto), el recorrido dice si es automático o a
 * mano y deja volver a trazarlo, mover el codo o ajustar vértices, y los orígenes de la hoja se marcan, cambian y quitan. Solo pinta lo que responde el servidor y manda lo capturado.
 */

import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const m = vi.hoisted(() => ({
  volver: vi.fn(),
  ajustar: vi.fn(),
  marcar: vi.fn(),
  cambiar: vi.fn(),
  quitar: vi.fn(),
  origenes: { current: [] as unknown[] },
}));

vi.mock('@/api/generado/instalaciones-autotrazadas/instalaciones-autotrazadas', () => ({
  useVolverATrazarApiV1RecorridosDeInstalacionRecorridoIdVolverATrazarPost: () => ({ mutateAsync: m.volver, isPending: false }),
  useAjustarAManoApiV1RecorridosDeInstalacionRecorridoIdVerticesPut: () => ({ mutateAsync: m.ajustar, isPending: false }),
  useMarcarOrigenApiV1PlanosPlanoIdOrigenesDeInstalacionPost: () => ({ mutateAsync: m.marcar, isPending: false }),
  useCambiarOrigenApiV1OrigenesDeInstalacionOrigenIdPut: () => ({ mutateAsync: m.cambiar, isPending: false }),
  useQuitarOrigenApiV1OrigenesDeInstalacionOrigenIdDelete: () => ({ mutateAsync: m.quitar, isPending: false }),
  useOrigenesDeLaHojaApiV1PlanosPlanoIdOrigenesDeInstalacionGet: () => ({ data: m.origenes.current }),
}));

import { ArtefactoDeLaSalida } from '@/cuantificador/salidas/ArtefactoDeLaSalida';
import { avisoDelAutotrazo, vertices } from '@/cuantificador/salidas/autotrazo';
import { OrigenDelPunto, OrigenesDeInstalacion } from '@/cuantificador/salidas/OrigenesDeInstalacion';
import { RecorridoAutotrazado } from '@/cuantificador/salidas/RecorridoAutotrazado';

const ARTEFACTO = {
  clave: 'SAL-ELE',
  nombre: 'Salida eléctrica',
  partes: [
    { parte: 'salida', nombre: 'Salida con ducto', elemento_clave: 'SAL-ELE.salida', incluida: true, concepto: { clave: 'IEC-01011', descripcion: 'Salida' }, cantidad: 1, unidad: 'sal' },
    { parte: 'ranura', nombre: 'Ranura y conexión', elemento_clave: 'SAL-ELE.ranura', incluida: true, concepto: { clave: 'IEC-02011', descripcion: 'Ranura' }, cantidad: 1, unidad: 'pza' },
    { parte: 'cableado', nombre: 'Cableado', elemento_clave: 'SAL-ELE.cableado', incluida: false, concepto: null, cantidad: null, unidad: null },
    { parte: 'mecanismo', nombre: 'Placa, tapa o luminaria', elemento_clave: 'SAL-ELE.mecanismo', incluida: true, concepto: { clave: 'IEC-03011', descripcion: 'Placa' }, cantidad: 1, unidad: 'pza' },
  ],
};

beforeEach(() => {
  vi.clearAllMocks();
  m.origenes.current = [];
  m.volver.mockResolvedValue({});
  m.ajustar.mockResolvedValue({});
  m.marcar.mockResolvedValue({});
  m.cambiar.mockResolvedValue({});
  m.quitar.mockResolvedValue(undefined);
});

describe('ArtefactoDeLaSalida', () => {
  it('lista las partes como elementos de un concepto y marca la que no va', () => {
    render(<ArtefactoDeLaSalida artefacto={ARTEFACTO as never} />);
    const caja = screen.getByTestId('artefacto-de-la-salida');
    expect(caja.getAttribute('data-artefacto')).toBe('SAL-ELE');
    expect(caja.textContent).toContain('3 de 4 elementos');
    expect(caja.querySelector('[data-parte="ranura"]')?.textContent).toContain('IEC-02011');
    expect(caja.querySelector('[data-parte="cableado"]')?.getAttribute('data-incluida')).toBe('false');
    expect(caja.querySelector('[data-parte="cableado"]')?.textContent).toContain('no va');
  });

  it('sin artefacto no pinta nada', () => {
    const { container } = render(<ArtefactoDeLaSalida artefacto={undefined} />);
    expect(container.firstChild).toBeNull();
  });
});

describe('RecorridoAutotrazado', () => {
  const alertas = () => ({ onCambio: vi.fn(), onError: vi.fn() });

  it('dice si es automático o a mano', () => {
    const { rerender } = render(<RecorridoAutotrazado recorridoId="r1" trazado="auto" nombre="Ducto 1" puedeEditar onCambio={vi.fn()} onError={vi.fn()} />);
    expect(screen.getByTestId('recorrido-autotrazado').getAttribute('data-trazado')).toBe('auto');
    expect(screen.getByText('automático')).toBeTruthy();
    rerender(<RecorridoAutotrazado recorridoId="r1" trazado="manual" nombre="Ducto 1" puedeEditar onCambio={vi.fn()} onError={vi.fn()} />);
    expect(screen.getByText('a mano')).toBeTruthy();
  });

  it('volver a trazar y mover el codo mandan lo pedido al servidor', async () => {
    const a = alertas();
    render(<RecorridoAutotrazado recorridoId="r1" trazado="manual" nombre="Ducto 1" puedeEditar {...a} />);
    fireEvent.click(screen.getByLabelText('Volver a trazar Ducto 1'));
    await waitFor(() => expect(m.volver).toHaveBeenCalledWith({ recorridoId: 'r1', data: {} }));
    fireEvent.click(screen.getByLabelText('Mover el codo de Ducto 1'));
    await waitFor(() => expect(m.volver).toHaveBeenCalledWith({ recorridoId: 'r1', data: { horizontal_primero: false } }));
    expect(a.onCambio).toHaveBeenCalledTimes(2);
  });

  it('ajusta los vértices a mano y rechaza lo que no vale sin mandar nada', async () => {
    const a = alertas();
    render(<RecorridoAutotrazado recorridoId="r1" trazado="auto" nombre="Ducto 1" puedeEditar {...a} />);
    fireEvent.click(screen.getByLabelText('Ajustar a mano Ducto 1'));
    fireEvent.change(screen.getByLabelText('Vértices de Ducto 1'), { target: { value: '2 3' } });
    fireEvent.click(screen.getByLabelText('Aplicar los vértices de Ducto 1'));
    expect(a.onError).toHaveBeenCalled();
    expect(m.ajustar).not.toHaveBeenCalled();
    fireEvent.change(screen.getByLabelText('Vértices de Ducto 1'), { target: { value: '2 3; 2 8; 10 8' } });
    fireEvent.click(screen.getByLabelText('Aplicar los vértices de Ducto 1'));
    await waitFor(() =>
      expect(m.ajustar).toHaveBeenCalledWith({
        recorridoId: 'r1',
        data: {
          vertices: [
            [2, 3],
            [2, 8],
            [10, 8],
          ],
        },
      }),
    );
  });

  it('quien solo lee ve el estado y ningún botón', () => {
    render(<RecorridoAutotrazado recorridoId="r1" trazado="auto" nombre="Ducto 1" puedeEditar={false} onCambio={vi.fn()} onError={vi.fn()} />);
    expect(screen.getByText('automático')).toBeTruthy();
    expect(screen.queryByLabelText('Volver a trazar Ducto 1')).toBeNull();
  });
});

describe('OrigenesDeInstalacion', () => {
  it('lista los orígenes, cambia su servicio y los quita (solo Control de obra)', async () => {
    m.origenes.current = [{ id: 'o1', plano_id: 'p1', servicio: 'electrica', trazo_id: 't1', nombre: 'Tablero' }];
    const onCambio = vi.fn();
    render(<OrigenesDeInstalacion planoId="p1" puedeEditar onCambio={onCambio} onError={vi.fn()} />);
    expect(screen.getByTestId('origen-de-instalacion').getAttribute('data-servicio')).toBe('electrica');
    fireEvent.change(screen.getByLabelText('Servicio del origen Tablero'), { target: { value: 'gas' } });
    await waitFor(() => expect(m.cambiar).toHaveBeenCalledWith({ origenId: 'o1', data: { servicio: 'gas' } }));
    fireEvent.click(screen.getByLabelText('Quitar el origen Tablero'));
    await waitFor(() => expect(m.quitar).toHaveBeenCalledWith({ origenId: 'o1' }));
  });

  it('sin orígenes avisa que las salidas no traen recorrido; quien solo lee no ve el panel vacío', () => {
    const { rerender, container } = render(<OrigenesDeInstalacion planoId="p1" puedeEditar onCambio={vi.fn()} onError={vi.fn()} />);
    expect(screen.getByText(/no tiene orígenes/)).toBeTruthy();
    rerender(<OrigenesDeInstalacion planoId="p1" puedeEditar={false} onCambio={vi.fn()} onError={vi.fn()} />);
    expect(container.firstChild).toBeNull();
  });

  it('marca el punto como origen de un servicio con su nombre', async () => {
    const onCambio = vi.fn();
    render(<OrigenDelPunto planoId="p1" trazoId="t9" onCambio={onCambio} onError={vi.fn()} />);
    fireEvent.change(screen.getByLabelText('Servicio del origen del punto'), { target: { value: 'sanitaria' } });
    fireEvent.change(screen.getByLabelText('Nombre del origen del punto'), { target: { value: 'Registro' } });
    fireEvent.click(screen.getByText('Usar este punto como origen'));
    await waitFor(() => expect(m.marcar).toHaveBeenCalledWith({ planoId: 'p1', data: { servicio: 'sanitaria', trazo_id: 't9', nombre: 'Registro' } }));
    expect(onCambio).toHaveBeenCalledWith(expect.stringContaining('sanitaria'));
  });
});

describe('autotrazo', () => {
  it('dice qué pasó con el recorrido al agregar una salida', () => {
    expect(avisoDelAutotrazo(undefined)).toBe('');
    expect(avisoDelAutotrazo({ recorridos: [], aviso: 'No hay el centro de carga marcado.' })).toContain('No hay el centro de carga');
    expect(avisoDelAutotrazo({ recorridos: ['a'] })).toContain('Su recorrido salió');
    expect(avisoDelAutotrazo({ recorridos: ['a', 'b'] })).toContain('Sus 2 recorridos');
  });

  it('los vértices necesitan al menos dos puntos con dos números', () => {
    expect(vertices('0 0; 4 0')).toEqual([[0, 0], [4, 0]]);
    expect(vertices('0,0\n4,0\n4,3')).toEqual([[0, 0], [4, 0], [4, 3]]);
    expect(vertices('0 0')).toBeNull();
    expect(vertices('0 0; 4')).toBeNull();
    expect(vertices('0 0; a b')).toBeNull();
  });
});
