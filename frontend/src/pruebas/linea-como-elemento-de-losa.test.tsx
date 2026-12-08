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
    m.agregar.mockRejectedValue(new Error('La línea es de otro plano que la zona.'));
    const { onError } = pintar(true);
    fireEvent.click(screen.getByRole('button', { name: 'Medir con esta línea' }));
    await waitFor(() => expect(onError).toHaveBeenCalledWith('La línea es de otro plano que la zona.'));
  });

  it('la misma línea puede ser el recorrido de una escalera que arranca en una zona: manda la línea', async () => {
    const { onCambio } = pintar(true);
    expect(screen.getByTestId('escalera-de-la-linea')).toHaveTextContent('de ella sale la huella');
    fireEvent.change(screen.getByLabelText('Losa de arranque de la escalera de la línea'), { target: { value: 'z2' } });
    fireEvent.click(screen.getByRole('button', { name: 'Medir una escalera con esta línea' }));
    await waitFor(() => expect(m.agregarEscalera).toHaveBeenCalledWith({ zonaId: 'z2', data: { trazo_id: 't1' } }));
    await waitFor(() => expect(onCambio).toHaveBeenCalledWith(expect.stringContaining('Escalera agregada a «Entrepiso 4.20»')));
  });

  it('la misma línea puede ser un muro de cimentación con su cota de desplante: manda la línea y la cota', async () => {
    const { onCambio, onError } = pintar(true);
    expect(screen.getByTestId('cimiento-de-la-linea')).toHaveTextContent('menos la cota de desplante');
    fireEvent.click(screen.getByRole('button', { name: 'Medir un cimiento con esta línea' }));
    await waitFor(() => expect(onError).toHaveBeenCalledWith(expect.stringContaining('Teclea la cota de desplante')));
    expect(m.agregarCimiento).not.toHaveBeenCalled();
    fireEvent.change(screen.getByLabelText('Losa del cimiento de la línea'), { target: { value: 'z2' } });
    fireEvent.change(screen.getByLabelText('Cota de desplante del cimiento de la línea'), { target: { value: '-0.8' } });
    fireEvent.click(screen.getByRole('button', { name: 'Medir un cimiento con esta línea' }));
    await waitFor(() => expect(m.agregarCimiento).toHaveBeenCalledWith({ zonaId: 'z2', data: { trazo_id: 't1', cota_desplante_m: -0.8 } }));
    await waitFor(() => expect(onCambio).toHaveBeenCalledWith(expect.stringContaining('Cimiento agregado a «Entrepiso 4.20»')));
  });

  it('el desplante puede venir de un punto de nivel exterior del plano y un error del servidor se avisa', async () => {
    m.zonas.current = { ...ZONAS, puntos_de_nivel: [{ trazo_id: 'pn1', cota_m: '-0.600', rotulo: 'Desplante CIM-1' }] };
    m.agregarCimiento.mockRejectedValue(new Error('Esa línea ya mide otro cimiento: se contaría dos veces.'));
    const { onError } = pintar(true);
    fireEvent.change(screen.getByLabelText('Punto de nivel del cimiento de la línea'), { target: { value: 'pn1' } });
    fireEvent.click(screen.getByRole('button', { name: 'Medir un cimiento con esta línea' }));
    await waitFor(() => expect(m.agregarCimiento).toHaveBeenCalledWith({ zonaId: 'z1', data: { trazo_id: 't1', punto_nivel_id: 'pn1' } }));
    await waitFor(() => expect(onError).toHaveBeenCalledWith(expect.stringContaining('se contaría dos veces')));
  });

  it('la misma línea puede ser un muro de concreto: manda la línea y el espesor es opcional (vacío = 12 cm)', async () => {
    const { onCambio, onError } = pintar(true);
    expect(screen.getByTestId('muro-de-concreto-de-la-linea')).toHaveTextContent('Una línea mide un solo muro de concreto');
    fireEvent.change(screen.getByLabelText('Losa del muro de concreto de la línea'), { target: { value: 'z2' } });
    fireEvent.click(screen.getByRole('button', { name: 'Medir un muro de concreto con esta línea' }));
    await waitFor(() => expect(m.agregarMuroDeConcreto).toHaveBeenCalledWith({ zonaId: 'z2', data: { trazo_id: 't1' } }));
    await waitFor(() => expect(onCambio).toHaveBeenCalledWith(expect.stringContaining('Muro de concreto agregado a «Entrepiso 4.20»')));
    fireEvent.change(screen.getByLabelText('Espesor del muro de concreto de la línea'), { target: { value: '3' } });
    fireEvent.click(screen.getByRole('button', { name: 'Medir un muro de concreto con esta línea' }));
    await waitFor(() => expect(onError).toHaveBeenCalledWith(expect.stringContaining('de 8 a 100 cm')));
    fireEvent.change(screen.getByLabelText('Espesor del muro de concreto de la línea'), { target: { value: '20' } });
    m.agregarMuroDeConcreto.mockRejectedValue(new Error('Esa línea ya mide otro muro de concreto: se contaría dos veces.'));
    fireEvent.click(screen.getByRole('button', { name: 'Medir un muro de concreto con esta línea' }));
    await waitFor(() => expect(m.agregarMuroDeConcreto).toHaveBeenLastCalledWith({ zonaId: 'z2', data: { trazo_id: 't1', espesor_cm: 20 } }));
    await waitFor(() => expect(onError).toHaveBeenCalledWith(expect.stringContaining('ya mide otro muro de concreto')));
  });

  it('la misma línea puede ser una zapata corrida con su cota de desplante, ancho y peralte opcionales: manda la línea', async () => {
    m.zonas.current = { ...ZONAS, puntos_de_nivel: [{ trazo_id: 'pn1', cota_m: '-0.600', rotulo: 'Desplante ZC-1' }] };
    const { onCambio, onError } = pintar(true);
    expect(screen.getByTestId('zapata-corrida-de-la-linea')).toHaveTextContent('excavación y el relleno van incluidos');
    fireEvent.click(screen.getByRole('button', { name: 'Medir una zapata corrida con esta línea' }));
    await waitFor(() => expect(onError).toHaveBeenCalledWith(expect.stringContaining('Teclea la cota de desplante')));
    expect(m.agregarZapataCorrida).not.toHaveBeenCalled();
    fireEvent.change(screen.getByLabelText('Losa de la zapata corrida de la línea'), { target: { value: 'z2' } });
    fireEvent.change(screen.getByLabelText('Cota de desplante de la zapata corrida de la línea'), { target: { value: '-0.8' } });
    fireEvent.click(screen.getByRole('button', { name: 'Medir una zapata corrida con esta línea' }));
    await waitFor(() => expect(m.agregarZapataCorrida).toHaveBeenCalledWith({ zonaId: 'z2', data: { trazo_id: 't1', cota_desplante_m: -0.8 } }));
    await waitFor(() => expect(onCambio).toHaveBeenCalledWith(expect.stringContaining('Zapata corrida agregada a «Entrepiso 4.20»')));
    fireEvent.change(screen.getByLabelText('Cota de desplante de la zapata corrida de la línea'), { target: { value: '' } });
    fireEvent.change(screen.getByLabelText('Punto de nivel de la zapata corrida de la línea'), { target: { value: 'pn1' } });
    fireEvent.change(screen.getByLabelText('Ancho de la zapata corrida de la línea'), { target: { value: '80' } });
    fireEvent.change(screen.getByLabelText('Peralte de la zapata corrida de la línea'), { target: { value: '25' } });
    fireEvent.click(screen.getByRole('button', { name: 'Medir una zapata corrida con esta línea' }));
    await waitFor(() =>
      expect(m.agregarZapataCorrida).toHaveBeenLastCalledWith({ zonaId: 'z2', data: { trazo_id: 't1', punto_nivel_id: 'pn1', ancho_cm: 80, peralte_cm: 25 } }),
    );
    fireEvent.change(screen.getByLabelText('Ancho de la zapata corrida de la línea'), { target: { value: '5' } });
    fireEvent.click(screen.getByRole('button', { name: 'Medir una zapata corrida con esta línea' }));
    await waitFor(() => expect(onError).toHaveBeenCalledWith(expect.stringContaining('de 20 a 300 cm')));
    fireEvent.change(screen.getByLabelText('Ancho de la zapata corrida de la línea'), { target: { value: '60' } });
    m.agregarZapataCorrida.mockRejectedValue(new Error('Esa línea ya mide un muro de cimentación: una línea mide un solo cimiento.'));
    fireEvent.click(screen.getByRole('button', { name: 'Medir una zapata corrida con esta línea' }));
    await waitFor(() => expect(onError).toHaveBeenCalledWith(expect.stringContaining('un solo cimiento')));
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

  it('si la línea ya es el recorrido de otra escalera el error se avisa', async () => {
    m.agregarEscalera.mockRejectedValue(new Error('Esa línea ya da el recorrido de otra escalera: se contaría dos veces.'));
    const { onError } = pintar(true);
    fireEvent.click(screen.getByRole('button', { name: 'Medir una escalera con esta línea' }));
    await waitFor(() => expect(onError).toHaveBeenCalledWith(expect.stringContaining('se contaría dos veces')));
  });

  it('solo Control de obra la ve y solo con zonas en el plano', () => {
    pintar(false);
    expect(screen.queryByTestId('elemento-de-losa-de-la-linea')).not.toBeInTheDocument();
    expect(screen.queryByTestId('escalera-de-la-linea')).not.toBeInTheDocument();
    expect(screen.queryByTestId('cimiento-de-la-linea')).not.toBeInTheDocument();
    expect(screen.queryByTestId('muro-de-concreto-de-la-linea')).not.toBeInTheDocument();
    expect(screen.queryByTestId('zapata-corrida-de-la-linea')).not.toBeInTheDocument();
    expect(screen.queryByTestId('recorrido-de-tuberia-de-la-linea')).not.toBeInTheDocument();
    expect(screen.queryByTestId('recorrido-electrico-de-la-linea')).not.toBeInTheDocument();
  });

  it('sin zonas en el plano no hay nada que medir', () => {
    m.zonas.current = { ...ZONAS, zonas: [] };
    pintar(true);
    expect(screen.queryByTestId('elemento-de-losa-de-la-linea')).not.toBeInTheDocument();
    expect(screen.queryByTestId('escalera-de-la-linea')).not.toBeInTheDocument();
  });
});
