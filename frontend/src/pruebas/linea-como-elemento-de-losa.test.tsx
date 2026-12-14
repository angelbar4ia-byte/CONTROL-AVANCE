/**
 * Una línea del plano como elemento de la losa (fase 2): en el detalle de la línea elegida, Control de obra la mide como una trabe, contratrabe o
 * nervadura de una zona; la medida deriva de la línea. Costos y los demás no ven la acción.
 */

import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const m = vi.hoisted(() => ({
  agregar: vi.fn(),
  agregarEscalera: vi.fn(),
  agregarCimiento: vi.fn(),
  agregarMuroDeConcreto: vi.fn(),
  agregarZapataCorrida: vi.fn(),
  agregarInstalacion: vi.fn(),
  agregarElectrica: vi.fn(),
  zonas: { current: undefined as unknown },
}));

vi.mock('@/api/generado/instalaciones-autotrazadas/instalaciones-autotrazadas', () => ({
  useAjustarAManoApiV1RecorridosDeInstalacionRecorridoIdVerticesPut: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useVolverATrazarApiV1RecorridosDeInstalacionRecorridoIdVolverATrazarPost: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useMarcarOrigenApiV1PlanosPlanoIdOrigenesDeInstalacionPost: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useCambiarOrigenApiV1OrigenesDeInstalacionOrigenIdPut: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useQuitarOrigenApiV1OrigenesDeInstalacionOrigenIdDelete: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useOrigenesDeLaHojaApiV1PlanosPlanoIdOrigenesDeInstalacionGet: () => ({ data: [] }),
}));
vi.mock('@/api/generado/zonas-de-losa/zonas-de-losa', () => ({
  getResolverMuroApiV1TrazosTrazoIdZonasDeLosaGetQueryKey: (id: string) => ['resolver', id],
  getZonasDelPlanoApiV1PlanosPlanoIdZonasDeLosaGetQueryKey: (id: string) => ['zonas', id],
  useZonasDelPlanoApiV1PlanosPlanoIdZonasDeLosaGet: () => ({ data: m.zonas.current }),
  useResolverMuroApiV1TrazosTrazoIdZonasDeLosaGet: () => ({ data: undefined }),
  useAplicarZonaAlMuroApiV1TrazosTrazoIdZonasDeLosaAplicarPost: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useBorrarZonaApiV1ZonasDeLosaZonaIdDelete: () => ({ mutateAsync: vi.fn() }),
  useCambiarZonaApiV1ZonasDeLosaZonaIdPut: () => ({ mutateAsync: vi.fn() }),
  useCrearZonaApiV1PlanosPlanoIdZonasDeLosaPost: () => ({ mutateAsync: vi.fn() }),
  useFijarLosaApiV1TrazosTrazoIdLosaPut: () => ({ mutateAsync: vi.fn() }),
  useFijarNivelExteriorApiV1TrazosTrazoIdNivelExteriorPut: () => ({ mutateAsync: vi.fn() }),
}));
vi.mock('@/api/generado/losas/losas', () => ({
  useAgregarElementoApiV1ZonasDeLosaZonaIdElementosPost: () => ({ mutateAsync: m.agregar, isPending: false }),
  useDefinicionDeLaLosaApiV1BibliotecaDeElementosLosaClaveGet: () => ({
    data: { elementos_permitidos: [{ clave: 'T-1-15x25', tiene_concepto_de_colado: true }, { clave: 'CT1-15x25', tiene_concepto_de_colado: true }] },
  }),
}));
vi.mock('@/api/generado/cimientos/cimientos', () => ({
  useAgregarCimientoApiV1ZonasDeLosaZonaIdCimientosPost: () => ({ mutateAsync: m.agregarCimiento, isPending: false }),
}));
vi.mock('@/api/generado/muros-de-concreto/muros-de-concreto', () => ({
  useAgregarMuroDeConcretoApiV1ZonasDeLosaZonaIdMurosDeConcretoPost: () => ({ mutateAsync: m.agregarMuroDeConcreto, isPending: false }),
}));
vi.mock('@/api/generado/zapatas-corridas/zapatas-corridas', () => ({
  useAgregarZapataCorridaApiV1ZonasDeLosaZonaIdZapatasCorridasPost: () => ({ mutateAsync: m.agregarZapataCorrida, isPending: false }),
}));
vi.mock('@/api/generado/instalaciones-hidrosanitarias/instalaciones-hidrosanitarias', () => ({
  useAgregarInstalacionApiV1ZonasDeLosaZonaIdInstalacionesHidrosanitariasPost: () => ({ mutateAsync: m.agregarInstalacion, isPending: false }),
  useDefinicionDeLaInstalacionApiV1BibliotecaDeElementosInstalacionHidrosanitariaClaveGet: () => ({
    data: { diametros: ['1/2', '3/4', '1'], aparatos: [], parametros_por_defecto: { diametro: '1/2' } },
  }),
}));
vi.mock('@/api/generado/instalaciones-electricas/instalaciones-electricas', () => ({
  useAgregarInstalacionElectricaApiV1ZonasDeLosaZonaIdInstalacionesElectricasPost: () => ({ mutateAsync: m.agregarElectrica, isPending: false }),
  useDefinicionDeLaInstalacionElectricaApiV1BibliotecaDeElementosInstalacionElectricaClaveGet: () => ({
    data: { aparatos: [], tipos_de_ducto: [{ clave: 'poliducto', diametros: ['1/2', '3/4'] }, { clave: 'poliflex', diametros: ['1/2', '3/4', '1'] }], calibres: ['14', '12', '10', '8'], parametros_por_defecto: { diametro: '1/2', calibre: '14' } },
  }),
}));
vi.mock('@/api/generado/instalaciones-de-gas/instalaciones-de-gas', () => ({
  useAgregarInstalacionDeGasApiV1ZonasDeLosaZonaIdInstalacionesDeGasPost: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useDefinicionDeLaInstalacionDeGasApiV1BibliotecaDeElementosInstalacionDeGasClaveGet: () => ({ data: undefined }),
}));
vi.mock('@/api/generado/escaleras/escaleras', () => ({
  useAgregarEscaleraApiV1ZonasDeLosaZonaIdEscalerasPost: () => ({ mutateAsync: m.agregarEscalera, isPending: false }),
}));
vi.mock('@/app/queryClient', () => ({ queryClient: { invalidateQueries: vi.fn() } }));

import { ZonaDeLosaDelTrazo } from '@/cuantificador/ZonasDeLosa';

const ZONAS = {
  plano_id: 'p1', escala_definida: true, puntos_de_nivel: [],
  zonas: [
    { id: 'z1', nombre: 'Entrepiso 3.00', altura_libre_m: '3.000', espesor_m: '0.120' },
    { id: 'z2', nombre: 'Entrepiso 4.20', altura_libre_m: '4.200', espesor_m: '0.200' },
  ],
};

function pintar(puedeEditar: boolean, tipo = 'LineString') {
  const onCambio = vi.fn();
  const onError = vi.fn();
  render(
    <ZonaDeLosaDelTrazo
      trazoId="t1" planoId="p1" tipoDeGeometria={tipo} esMuro={false} losaZonaId={null} losaEspesorM={null} nivelExteriorM={null} rotulo={null}
      puedeEditar={puedeEditar} onCambio={onCambio} onError={onError}
    />,
  );
  return { onCambio, onError };
}

beforeEach(() => {
  m.agregar.mockReset();
  m.agregar.mockResolvedValue({});
  m.agregarCimiento.mockReset();
  m.agregarCimiento.mockResolvedValue({});
  m.agregarMuroDeConcreto.mockReset();
  m.agregarMuroDeConcreto.mockResolvedValue({});
  m.agregarZapataCorrida.mockReset();
  m.agregarZapataCorrida.mockResolvedValue({});
  m.agregarInstalacion.mockReset();
  m.agregarInstalacion.mockResolvedValue({});
  m.agregarElectrica.mockReset();
  m.agregarElectrica.mockResolvedValue({});
  m.agregarEscalera.mockReset();
  m.agregarEscalera.mockResolvedValue({});
  m.zonas.current = ZONAS;
});

describe('Una línea como elemento de la losa', () => {
  it('Control de obra la mide como un elemento de una zona: manda la línea, no una cantidad', async () => {
    const { onCambio } = pintar(true);
    const bloque = screen.getByTestId('elemento-de-losa-de-la-linea');
    expect(bloque).toHaveTextContent('la matriz cambia');
    fireEvent.change(screen.getByLabelText('Losa del elemento de losa'), { target: { value: 'z2' } });
    fireEvent.change(screen.getByLabelText('Elemento de losa de la línea'), { target: { value: 'CT1-15x25' } });
    fireEvent.change(screen.getByLabelText('Pago del elemento de la línea'), { target: { value: 'propio' } });
    fireEvent.click(screen.getByRole('button', { name: 'Medir con esta línea' }));
    await waitFor(() =>
      expect(m.agregar).toHaveBeenCalledWith({ zonaId: 'z2', data: { elemento_clave: 'CT1-15x25', modo: 'ml', pago: 'propio', trazo_id: 't1' } }),
    );
    await waitFor(() => expect(onCambio).toHaveBeenCalledWith(expect.stringContaining('CT1-15x25 medido con esta línea')));
  });

  it('por pieza manda el modo pieza con la misma línea', async () => {
    pintar(true);
    fireEvent.change(screen.getByLabelText('Se mide por la línea'), { target: { value: 'pieza' } });
    fireEvent.click(screen.getByRole('button', { name: 'Medir con esta línea' }));
    await waitFor(() =>
      expect(m.agregar).toHaveBeenCalledWith({ zonaId: 'z1', data: { elemento_clave: 'T-1-15x25', modo: 'pieza', pago: 'en_la_losa', trazo_id: 't1' } }),
    );
  });

  it('un error del servidor se avisa y quien no edita no ve la acción; un polígono tampoco la trae', async () => {
    m.agregar.mockRejectedValue(new Error('La línea es de otro plano que la losa.'));
    const { onError } = pintar(true);
    fireEvent.click(screen.getByRole('button', { name: 'Medir con esta línea' }));
    await waitFor(() => expect(onError).toHaveBeenCalledWith('La línea es de otro plano que la losa.'));
  });

  it('la misma línea puede ser el recorrido de una tubería con su diámetro y su subida opcionales', async () => {
    const { onCambio } = pintar(true);
    expect(screen.getByTestId('recorrido-de-tuberia-de-la-linea')).toHaveTextContent('solo cuenta el exceso');
    fireEvent.change(screen.getByLabelText('Zona del recorrido de la línea'), { target: { value: 'z2' } });
    fireEvent.change(screen.getByLabelText('Diámetro del recorrido de la línea'), { target: { value: '3/4' } });
    fireEvent.click(screen.getByRole('button', { name: 'Medir un recorrido con esta línea' }));
    await waitFor(() => expect(m.agregarInstalacion).toHaveBeenCalledWith({ zonaId: 'z2', data: { elemento_clave: 'REC-HID', trazo_id: 't1', diametro: '3/4' } }));
    await waitFor(() => expect(onCambio).toHaveBeenCalledWith(expect.stringContaining('Recorrido de tubería agregado a «Entrepiso 4.20»')));
  });

  it('la misma línea puede ser el recorrido eléctrico de un ducto con su tipo y diámetro, o de un cableado por calibre', async () => {
    const { onCambio } = pintar(true);
    expect(screen.getByTestId('recorrido-electrico-de-la-linea')).toHaveTextContent('solo cuenta el exceso');
    fireEvent.change(screen.getByLabelText('Zona del recorrido eléctrico de la línea'), { target: { value: 'z2' } });
    fireEvent.change(screen.getByLabelText('Tipo de ducto del recorrido de la línea'), { target: { value: 'poliflex' } });
    fireEvent.change(screen.getByLabelText('Diámetro del recorrido eléctrico de la línea'), { target: { value: '1' } });
    fireEvent.click(screen.getByRole('button', { name: 'Medir un recorrido eléctrico con esta línea' }));
    await waitFor(() =>
      expect(m.agregarElectrica).toHaveBeenCalledWith({ zonaId: 'z2', data: { elemento_clave: 'REC-DUC', trazo_id: 't1', tipo_de_ducto: 'poliflex', diametro: '1' } }),
    );
    await waitFor(() => expect(onCambio).toHaveBeenCalledWith(expect.stringContaining('Recorrido de ducto agregado a «Entrepiso 4.20»')));
    fireEvent.change(screen.getByLabelText('Clase del recorrido eléctrico de la línea'), { target: { value: 'REC-CAB' } });
    fireEvent.change(screen.getByLabelText('Calibre del recorrido de la línea'), { target: { value: '12' } });
    fireEvent.change(screen.getByLabelText('Conductores del recorrido de la línea'), { target: { value: '3' } });
    fireEvent.click(screen.getByRole('button', { name: 'Medir un recorrido eléctrico con esta línea' }));
    await waitFor(() =>
      expect(m.agregarElectrica).toHaveBeenLastCalledWith({ zonaId: 'z2', data: { elemento_clave: 'REC-CAB', trazo_id: 't1', calibre: '12', conductores: 3 } }),
    );
  });

  it('solo Control de obra la ve y solo con zonas en el plano', () => {
    pintar(false);
    expect(screen.queryByTestId('elemento-de-losa-de-la-linea')).not.toBeInTheDocument();
    expect(screen.queryByTestId('recorrido-de-tuberia-de-la-linea')).not.toBeInTheDocument();
    expect(screen.queryByTestId('recorrido-electrico-de-la-linea')).not.toBeInTheDocument();
  });

  it('sin zonas en el plano no hay nada que medir', () => {
    m.zonas.current = { ...ZONAS, zonas: [] };
    pintar(true);
    expect(screen.queryByTestId('elemento-de-losa-de-la-linea')).not.toBeInTheDocument();
  });

  it('la escalera, el cimiento, la zapata corrida y el muro de concreto ya no se asignan desde el detalle de la línea: se trazan desde Construir', () => {
    pintar(true);
    for (const id of ['escalera-de-la-linea', 'cimiento-de-la-linea', 'zapata-corrida-de-la-linea', 'muro-de-concreto-de-la-linea']) {
      expect(screen.queryByTestId(id)).not.toBeInTheDocument();
    }
    // Lo que queda en la sección plegada son los recorridos de instalaciones, con su rótulo claro.
    const asignar = screen.getByTestId('asignar-trazo');
    expect(asignar).toHaveTextContent('Asignar esta línea a un recorrido de instalación');
    expect(asignar).not.toHaveTextContent('escalera');
    expect(screen.queryByText(/Usar como/)).not.toBeInTheDocument();
  });
});
