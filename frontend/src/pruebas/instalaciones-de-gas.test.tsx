/**
 * La instalación de gas (SAL-GAS, REC-GAS): la tarjeta de la biblioteca, el panel de la zona y el asignación de un trazo de un punto y de una línea solo pintan lo que responde el servidor.
 * Salida por aparato con los conceptos del catálogo; el recorrido solo cuenta el exceso y muestra la resta; Control de obra edita y los demás roles solo leen.
 */

import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const m = vi.hoisted(() => ({
  calcular: vi.fn(),
  proponer: vi.fn(),
  proponerZona: vi.fn(),
  cambiar: vi.fn(),
  quitar: vi.fn(),
  agregar: vi.fn(),
  autorizar: vi.fn(),
  rechazar: vi.fn(),
  fichas: { current: {} as Record<string, unknown> },
  propuestas: { current: [] as unknown[] },
  calculo: { current: undefined as unknown },
  lista: { current: [] as unknown[] },
  biblioteca: { current: undefined as unknown },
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
vi.mock('@/api/generado/instalaciones-de-gas/instalaciones-de-gas', () => ({
  useDefinicionDeLaInstalacionDeGasApiV1BibliotecaDeElementosInstalacionDeGasClaveGet: (clave: string) => ({ data: m.fichas.current[clave], isLoading: false }),
  useCalcularLaInstalacionDeGasApiV1BibliotecaDeElementosInstalacionDeGasClaveCalcularPost: () => ({ mutateAsync: m.calcular }),
  usePropuestasDeLaInstalacionDeGasApiV1BibliotecaDeElementosInstalacionDeGasClavePropuestasGet: () => ({ data: m.propuestas.current }),
  useProponerConceptoDeLaInstalacionDeGasApiV1BibliotecaDeElementosInstalacionDeGasClavePropuestasConceptoPost: () => ({ mutateAsync: m.proponer, isPending: false }),
  useCalculoDeLasInstalacionesDeGasApiV1ZonasDeLosaZonaIdInstalacionesDeGasCalculoGet: () => ({ data: m.calculo.current, isLoading: false, isError: false }),
  useInstalacionesDeGasDeLaZonaApiV1ZonasDeLosaZonaIdInstalacionesDeGasGet: () => ({ data: m.lista.current }),
  useProponerConceptosDeLasInstalacionesDeGasApiV1ZonasDeLosaZonaIdInstalacionesDeGasProponerConceptosPost: () => ({ mutateAsync: m.proponerZona, isPending: false }),
  useCambiarInstalacionDeGasApiV1InstalacionesDeGasDeZonaInstalacionIdPut: () => ({ mutateAsync: m.cambiar, isPending: false }),
  useQuitarInstalacionDeGasApiV1InstalacionesDeGasDeZonaInstalacionIdDelete: () => ({ mutateAsync: m.quitar, isPending: false }),
  useAgregarInstalacionDeGasApiV1ZonasDeLosaZonaIdInstalacionesDeGasPost: () => ({ mutateAsync: m.agregar, isPending: false }),
}));
vi.mock('@/api/generado/instalaciones-electricas/instalaciones-electricas', () => ({
  useAgregarInstalacionElectricaApiV1ZonasDeLosaZonaIdInstalacionesElectricasPost: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useDefinicionDeLaInstalacionElectricaApiV1BibliotecaDeElementosInstalacionElectricaClaveGet: () => ({ data: undefined }),
}));
vi.mock('@/api/generado/instalaciones-hidrosanitarias/instalaciones-hidrosanitarias', () => ({
  useAgregarInstalacionApiV1ZonasDeLosaZonaIdInstalacionesHidrosanitariasPost: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useDefinicionDeLaInstalacionApiV1BibliotecaDeElementosInstalacionHidrosanitariaClaveGet: () => ({ data: undefined }),
}));
vi.mock('@/api/generado/biblioteca-de-elementos/biblioteca-de-elementos', () => ({
  useBibliotecaDeElementosApiV1BibliotecaDeElementosGet: () => ({ data: m.biblioteca.current }),
  useAutorizarPropuestaApiV1PropuestasDeEstructuraPropuestaIdAutorizarPost: () => ({ mutateAsync: m.autorizar }),
  useRechazarPropuestaApiV1PropuestasDeEstructuraPropuestaIdRechazarPost: () => ({ mutateAsync: m.rechazar }),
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
  useFijarNivelExteriorApiV1TrazosTrazoIdNivelExteriorPut: () => ({ mutateAsync: vi.fn(), isPending: false }),
}));
vi.mock('@/api/generado/losas/losas', () => ({
  useAgregarElementoApiV1ZonasDeLosaZonaIdElementosPost: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useDefinicionDeLaLosaApiV1BibliotecaDeElementosLosaClaveGet: () => ({ data: { elementos_permitidos: [] } }),
}));
vi.mock('@/api/generado/cimientos/cimientos', () => ({ useAgregarCimientoApiV1ZonasDeLosaZonaIdCimientosPost: () => ({ mutateAsync: vi.fn(), isPending: false }) }));
vi.mock('@/api/generado/muros-de-concreto/muros-de-concreto', () => ({ useAgregarMuroDeConcretoApiV1ZonasDeLosaZonaIdMurosDeConcretoPost: () => ({ mutateAsync: vi.fn(), isPending: false }) }));
vi.mock('@/api/generado/zapatas-corridas/zapatas-corridas', () => ({ useAgregarZapataCorridaApiV1ZonasDeLosaZonaIdZapatasCorridasPost: () => ({ mutateAsync: vi.fn(), isPending: false }) }));
vi.mock('@/api/generado/escaleras/escaleras', () => ({ useAgregarEscaleraApiV1ZonasDeLosaZonaIdEscalerasPost: () => ({ mutateAsync: vi.fn(), isPending: false }) }));
vi.mock('@/app/queryClient', () => ({ queryClient: { invalidateQueries: vi.fn() } }));

import { InstalacionesDeGasDeLaZona } from '@/cuantificador/InstalacionesDeGasDeLaZona';
import { PantallaDeElementos } from '@/cuantificador/elementos/PantallaDeElementos';
import { TarjetaInstalacionDeGas } from '@/cuantificador/elementos/TarjetaInstalacionDeGas';
import { ZonaDeLosaDelTrazo } from '@/cuantificador/ZonasDeLosa';

const C = (clave: string, extra: Record<string, unknown> = {}) => ({ clave, descripcion: `Concepto ${clave}`, unidad: 'sal', estado: 'catalogo', provisional: false, ...extra });
const NUEVO = (clave: string, diametro: string) => ({ ...C(clave, { unidad: 'ml', estado: 'propuesto', provisional: true }), diametro });
const PENDIENTES = [{ clave: 'G2', texto: 'Tubo que ya trae cada salida = el de su APU.' }];

const FICHA_SAL_GAS = {
  clave: 'SAL-GAS', nombre: 'Salida de gas de aparato', se_mide_por: 'punto del plano por aparato (pza)', forma: 'salida', servicio: 'gas',
  categoria: { clave: 'instalacion_gas', nombre: 'Instalación de gas' }, subcategoria: { clave: 'salidas', nombre: 'Salidas de aparato' },
  aparatos: [
    { clave: 'estufa', nombre: 'Estufa', salida: C('IGAS-01030'), ranura: C('IGAS-02030'), mueble: C('EQU-02010', { unidad: 'pza' }), variantes: [{ clave: 'IGAS-01030', etiqueta: '8 m', descripcion: 'Estufa 8 m', tubo_m: 12, desarrollo_m: 8 }], tubo_m: 12 },
    {
      clave: 'recamara', nombre: 'Recámara', salida: C('IGAS-01110'), ranura: C('IGAS-02110'), mueble: null, tubo_m: 5,
      variantes: [{ clave: 'IGAS-01110', etiqueta: '3 m', descripcion: 'Recámara 3 m', tubo_m: 5, desarrollo_m: 3 }, { clave: 'IGAS-01111', etiqueta: '8 m', descripcion: 'Recámara 8 m', tubo_m: 10, desarrollo_m: 8 }],
    },
    { clave: 'caja_de_valvulas', nombre: 'Caja de válvulas (modelo Zafiro)', salida: null, ranura: C('IGAS-02130'), mueble: null, variantes: [], tubo_m: 0 },
  ],
  diametros: [], conceptos_nuevos: [], parametros_por_defecto: {}, formulas: ['Una salida = 1 salida del catálogo + 1 ranura y conexión + 1 equipo.'], pendientes: PENDIENTES,
};
const FICHA_REC_GAS = {
  ...FICHA_SAL_GAS, clave: 'REC-GAS', nombre: 'Recorrido de tubería de gas (PE-AL-PE)', se_mide_por: 'metro lineal de trazo, solo el exceso', forma: 'recorrido', subcategoria: { clave: 'recorridos', nombre: 'Recorridos de tubería' },
  diametros: ['3/8'], conceptos_nuevos: [NUEVO('EJ-880', '3/8')], parametros_por_defecto: { diametro: '3/8', servicio_de_agua: null, subida_m: 0 }, formulas: ['Exceso = máx(0, medido − resta).'],
};

const CAL_SALIDA = {
  clave: 'SAL-GAS', forma: 'salida', servicio: 'gas', parametros: { aparato: 'estufa', variante: 'IGAS-01030', con_ranura: true, con_mueble: false }, aparato: { clave: 'estufa', nombre: 'Estufa' },
  salida: { clave: 'IGAS-01030', descripcion: 'Salida de gas para Estufa', desarrollo_m: 8 }, tubo_incluido: [{ material: 'pe_al_pe', diametro: '3/8', metros: 12 }], tubo_incluido_m: 12, insumos: [],
  conceptos: [
    { parte: 'salida', elemento_clave: 'SAL-GAS', ref: null, concepto: C('IGAS-01030'), toma: ['tubo'], cantidad: 1, unidad: 'sal', nota: 'Salida del aparato en la cimentación.', propuesta: null },
    { parte: 'ranura', elemento_clave: 'SAL-GAS', ref: null, concepto: C('IGAS-02030'), toma: ['ranura'], cantidad: 1, unidad: 'sal', nota: 'Ranura y conexión en el muro.', propuesta: null },
  ],
  por_espacio: [], mano_de_obra: { estado: 'incluida_en_el_catalogo', nota: 'La mano de obra ya viene en el APU de cada concepto.' },
  no_incluye: [{ clave: 'recorrido', texto: 'El tubo que pasa de lo que ya trae la salida se mide con un recorrido.' }], advertencias: ['Aviso de la salida.'], pendientes: [],
};
const CAL_RECORRIDO = {
  clave: 'REC-GAS', forma: 'recorrido', servicio: 'gas', parametros: { diametro: '3/8', subida_m: 0 }, material: { clave: 'pe_al_pe', nombre: 'PE-AL-PE (GAS PRO)' }, largo_de_la_linea_m: 25, subida_m: 0,
  medido_m: 25, resta_m: 20, exceso_m: 5, suma: true,
  restas: [
    { salida_id: '0', aparato: 'estufa', variante: null, concepto: null, tubo_m: 12, tubo: [] },
    { salida_id: '1', aparato: 'boiler', variante: null, concepto: null, tubo_m: 8, tubo: [] },
  ],
  insumos: [{ parte: 'tubo', clave: 'IGS-00014', descripcion: 'Tubo PE-AL-PE 3/8', unidad: 'RLL', cantidad: 0.05, nota: '5 ml × 0.01 RLL por ml.' }],
  conceptos: [{ parte: 'recorrido', elemento_clave: 'REC-GAS', ref: null, concepto: NUEVO('EJ-880', '3/8'), toma: ['tubo'], cantidad: 5, unidad: 'ml', nota: '5.00 ml de exceso.', propuesta: null }],
  por_espacio: [], mano_de_obra: { estado: 'sin_mano_de_obra', nota: 'Sin mano de obra por ml: no se inventa un destajo.' }, no_incluye: [], advertencias: [], pendientes: [],
};
const PROPUESTA = (estado = 'pendiente') => ({
  id: 'p1', elemento_clave: 'REC-GAS', concepto_clave: 'EJ-880', clase: 'concepto_nuevo', estado, version: estado === 'autorizada' ? 1 : null, resumen: 'r', motivos: [], cambios: [],
  destajo_por_definir: null, propuso_nombre: 'Costos', propuso_rol: 'costos',
});

beforeEach(() => {
  for (const f of [m.calcular, m.proponer, m.proponerZona, m.cambiar, m.quitar, m.agregar, m.autorizar, m.rechazar]) f.mockReset();
  m.calcular.mockImplementation(async ({ clave }: { clave: string }) => (clave.startsWith('SAL') ? CAL_SALIDA : CAL_RECORRIDO));
  m.proponer.mockResolvedValue({ creadas: ['a'], omitidas: [] });
  m.proponerZona.mockResolvedValue({ creadas: ['a'], omitidas: [] });
  m.cambiar.mockResolvedValue({});
  m.quitar.mockResolvedValue(undefined);
  m.agregar.mockResolvedValue({});
  m.fichas.current = { 'SAL-GAS': FICHA_SAL_GAS, 'REC-GAS': FICHA_REC_GAS };
  m.propuestas.current = [];
  m.biblioteca.current = [
    {
      clave: 'instalacion_gas', nombre: 'Instalación de gas',
      subcategorias: [
        { clave: 'salidas', nombre: 'Salidas', elementos: [{ clave: 'SAL-GAS', nombre: 'Salida de gas de aparato', tipo: 'salida_gas' }] },
        { clave: 'recorridos', nombre: 'Recorridos', elementos: [{ clave: 'REC-GAS', nombre: 'Recorrido', tipo: 'recorrido_gas' }] },
      ],
    },
  ];
});

describe('TarjetaInstalacionDeGas · salida', () => {
  it('calcula con el aparato y pinta los conceptos del catálogo que toma y el tubo que ya incluye', async () => {
    render(<TarjetaInstalacionDeGas clave="SAL-GAS" rol="costos" />);
    await waitFor(() => expect(m.calcular).toHaveBeenCalledWith({ clave: 'SAL-GAS', data: { aparato: 'estufa', con_ranura: true, con_mueble: false } }));
    expect(await screen.findByTestId('salida-tubo')).toHaveTextContent('Ya incluye 12.00 m de tubo (12.00 m de PE-AL-PE de 3/8″)');
    expect(screen.getByTestId('salida-tubo')).toHaveTextContent('desarrollo 8.00 m');
    const filas = document.querySelectorAll('[data-conceptos-de-la-instalacion] [data-concepto]');
    expect([...filas].map((f) => f.getAttribute('data-concepto'))).toEqual(['IGAS-01030', 'IGAS-02030']);
    expect(filas[0]).toHaveTextContent('Salida (CIM)');
    expect(filas[1]).toHaveTextContent('Ranura y conexión en muro');
    expect(screen.getByTestId('instalacion-mano-de-obra')).toHaveTextContent('La mano de obra ya viene en el APU');
    expect(screen.getByText('Aviso de la salida.')).toBeInTheDocument();
    expect(screen.getByText('G2')).toBeInTheDocument();
    // El equipo se agrega; la recámara trae dos variantes y no trae equipo.
    fireEvent.click(screen.getByLabelText('Equipo'));
    await waitFor(() => expect(m.calcular).toHaveBeenLastCalledWith({ clave: 'SAL-GAS', data: { aparato: 'estufa', con_ranura: true, con_mueble: true } }));
    fireEvent.change(screen.getByLabelText('Aparato de la salida'), { target: { value: 'recamara' } });
    await waitFor(() => expect(m.calcular).toHaveBeenLastCalledWith({ clave: 'SAL-GAS', data: { aparato: 'recamara', con_ranura: true, con_mueble: false } }));
    expect(screen.getByLabelText('Equipo')).toBeDisabled();
    fireEvent.change(screen.getByLabelText('Variante de la salida'), { target: { value: 'IGAS-01111' } });
    await waitFor(() => expect(m.calcular).toHaveBeenLastCalledWith({ clave: 'SAL-GAS', data: { aparato: 'recamara', variante: 'IGAS-01111', con_ranura: true, con_mueble: false } }));
  });

  it('la caja de válvulas solo trae ranura: no tiene variantes y su casilla queda marcada y desactivada', async () => {
    render(<TarjetaInstalacionDeGas clave="SAL-GAS" rol="costos" />);
    await waitFor(() => expect(m.calcular).toHaveBeenCalled());
    fireEvent.change(screen.getByLabelText('Aparato de la salida'), { target: { value: 'caja_de_valvulas' } });
    await waitFor(() => expect(m.calcular).toHaveBeenLastCalledWith({ clave: 'SAL-GAS', data: { aparato: 'caja_de_valvulas', con_ranura: true, con_mueble: false } }));
    expect(screen.queryByLabelText('Variante de la salida')).not.toBeInTheDocument();
    expect(screen.getByLabelText('Ranura y conexión en muro')).toBeDisabled();
    expect(screen.getByLabelText('Ranura y conexión en muro')).toBeChecked();
  });

  it('un error del servidor se muestra', async () => {
    m.calcular.mockRejectedValue(new Error('El aparato no es de la instalación de gas.'));
    render(<TarjetaInstalacionDeGas clave="SAL-GAS" rol="costos" />);
    expect(await screen.findByRole('alert')).toHaveTextContent('El aparato no es de la instalación');
  });
});

describe('TarjetaInstalacionDeGas · recorrido', () => {
  it('manda las salidas que alimenta y muestra la resta y el exceso', async () => {
    render(<TarjetaInstalacionDeGas clave="REC-GAS" rol="costos" />);
    await waitFor(() => expect(m.calcular).toHaveBeenCalledWith({ clave: 'REC-GAS', data: { largo_m: 10, salidas: [] } }));
    fireEvent.click(screen.getByRole('button', { name: 'Agregar una salida que alimenta' }));
    await waitFor(() => expect(m.calcular).toHaveBeenLastCalledWith({ clave: 'REC-GAS', data: { largo_m: 10, salidas: [{ aparato: 'estufa' }] } }));
    expect(await screen.findByTestId('recorrido-medido')).toHaveTextContent('Medido 25.00 m (25.00 de la línea + 0.00 de subida) · PE-AL-PE (GAS PRO) de 3/8″');
    expect(screen.getByTestId('recorrido-resta')).toHaveTextContent('− tubo que ya traen las 2 salidas conectadas: 20.00 m (estufa 12.00 m + boiler 8.00 m)');
    expect(screen.getByTestId('recorrido-exceso')).toHaveTextContent('exceso 5.00 ml');
    const filas = document.querySelectorAll('[data-conceptos-de-la-instalacion] [data-concepto]');
    expect([...filas].map((f) => f.getAttribute('data-concepto'))).toEqual(['EJ-880']);
    expect(filas[0]).toHaveTextContent('5.00 ml');
    expect(screen.getByTestId('instalacion-mano-de-obra')).toHaveTextContent('Sin mano de obra por ml');
    fireEvent.change(screen.getByLabelText('Subida del recorrido en metros'), { target: { value: '2.8' } });
    await waitFor(() => expect(m.calcular).toHaveBeenLastCalledWith({ clave: 'REC-GAS', data: { largo_m: 10, subida_m: 2.8, salidas: [{ aparato: 'estufa' }] } }));
    fireEvent.click(screen.getByRole('button', { name: 'Quitar la salida 1' }));
    await waitFor(() => expect(m.calcular).toHaveBeenLastCalledWith({ clave: 'REC-GAS', data: { largo_m: 10, subida_m: 2.8, salidas: [] } }));
  });

  it('si lo medido no pasa del tubo de las salidas dice que no suma; un largo que no es número no manda el cálculo', async () => {
    m.calcular.mockResolvedValue({ ...CAL_RECORRIDO, exceso_m: 0, suma: false, conceptos: [{ ...CAL_RECORRIDO.conceptos[0], cantidad: 0 }] });
    render(<TarjetaInstalacionDeGas clave="REC-GAS" rol="costos" />);
    expect(await screen.findByTestId('recorrido-exceso')).toHaveTextContent('no suma');
    await waitFor(() => expect(m.calcular).toHaveBeenCalledTimes(1));
    fireEvent.change(screen.getByLabelText('Largo del recorrido en metros'), { target: { value: 'largo' } });
    await new Promise((r) => setTimeout(r, 400));
    expect(m.calcular).toHaveBeenCalledTimes(1);
  });

  it('Costos propone el concepto sin poder autorizar; Control de obra lo ve pendiente en su bandeja', async () => {
    const { rerender } = render(<TarjetaInstalacionDeGas clave="REC-GAS" rol="costos" />);
    expect(document.querySelector('[data-concepto-propuesto="EJ-880"]')).toHaveAttribute('data-estado-propuesta', 'sin_proponer');
    fireEvent.click(screen.getByRole('button', { name: 'Proponer el concepto de tubería de gas' }));
    await waitFor(() => expect(m.proponer).toHaveBeenCalledWith({ clave: 'REC-GAS' }));
    m.propuestas.current = [PROPUESTA()];
    rerender(<TarjetaInstalacionDeGas clave="REC-GAS" rol="costos" />);
    expect(document.querySelector('[data-concepto-propuesto="EJ-880"]')).toHaveAttribute('data-estado-propuesta', 'pendiente');
    expect(screen.queryByRole('button', { name: 'Autorizar' })).not.toBeInTheDocument();
    rerender(<TarjetaInstalacionDeGas clave="REC-GAS" rol="control_obra" />);
    // Autorizar es de la bandeja de Control de obra (flujo único): la tarjeta solo dice que está pendiente.
    expect(screen.queryByRole('button', { name: 'Autorizar' })).not.toBeInTheDocument();
    expect(screen.getByText(/Pendiente en la bandeja de autorización de Control de obra/)).toBeInTheDocument();
  });

  it('la biblioteca abre la tarjeta de cada elemento de la instalación de gas', () => {
    render(<PantallaDeElementos clave="REC-GAS" rol="control_obra" />);
    expect(screen.getByLabelText('REC-GAS Recorrido de tubería de gas (PE-AL-PE)')).toBeInTheDocument();
  });
});

const ZONA = { id: 'z1', plano_id: 'p1', nombre: 'Cimentación', nivel: null, cota_piso_m: '0.000', losas: [] } as never;
const ESPACIOS = [{ id: 'esp1', nombre: 'Cocina norte' }, { id: 'esp2', nombre: 'Cocina sur' }] as never;

const ITEM = (id: string, clave: string, calculo: Record<string, unknown> | null, extra: Record<string, unknown> = {}) => ({
  id, elemento_clave: clave, trazo_id: `t-${id}`, espacio_id: null, longitud_m: clave.startsWith('REC') ? 25 : null, error: null, calculo, ...extra,
});
const FILA = (id: string, clave: string, extra: Record<string, unknown> = {}) => ({
  id, zona_id: 'z1', elemento_clave: clave, trazo_id: `t-${id}`, aparato: null, variante: null, con_ranura: true, con_mueble: false, diametro: null, subida_m: 0, espacio_id: null, salidas_conectadas: [], ...extra,
});
const CALCULO_ZONA = (extra: Record<string, unknown> = {}) => ({
  zona: { id: 'z1', plano_id: 'p1', nombre: 'Cimentación', nivel: null, cota_piso_m: 0 },
  escala_definida: true,
  instalaciones: [ITEM('s1', 'SAL-GAS', CAL_SALIDA), ITEM('r1', 'REC-GAS', CAL_RECORRIDO)],
  totales: { salidas: 1, recorridos: 1, medido_m: 25, resta_m: 20, exceso_m: 5, conceptos: [{ concepto: C('IGAS-01030'), unidad: 'sal', cantidad: 1, propuesta: null }, { concepto: NUEVO('EJ-880', '3/8'), unidad: 'ml', cantidad: 5, propuesta: null }] },
  por_espacio: [
    {
      espacio_id: 'esp1', espacio_nombre: 'Cocina norte',
      conceptos: [
        {
          parte: 'salida', elemento_clave: 'SAL-GAS', ref: null, concepto: C('IGAS-01030'), toma: [], cantidad: 1, unidad: 'sal', nota: '',
          resolucion: { estado: 'cuenta', cuenta: true, aviso: null, concepto_id: 'c1', partida_id: 'pa1', partida_nombre: 'Salidas CIM' },
        },
        {
          parte: 'recorrido', elemento_clave: 'REC-GAS', ref: null, concepto: NUEVO('EJ-880', '3/8'), toma: [], cantidad: 5, unidad: 'ml', nota: '',
          resolucion: { estado: 'propuesto', cuenta: false, aviso: 'Aún es una propuesta.', concepto_id: null, partida_id: null, partida_nombre: null },
        },
      ],
    },
  ],
  advertencias: [],
  ...extra,
});

function pintar(puedeEditar: boolean, puedeProponer = puedeEditar) {
  const onCambio = vi.fn();
  const onError = vi.fn();
  render(<InstalacionesDeGasDeLaZona zona={ZONA} puedeEditar={puedeEditar} puedeProponer={puedeProponer} espacios={ESPACIOS} onCambio={onCambio} onError={onError} />);
  fireEvent.click(screen.getByRole('button', { name: 'Instalación de gas de Cimentación' }));
  return { onCambio, onError };
}

describe('InstalacionesDeGasDeLaZona', () => {
  beforeEach(() => {
    m.calculo.current = CALCULO_ZONA();
    m.lista.current = [FILA('s1', 'SAL-GAS', { aparato: 'estufa', variante: 'IGAS-01030' }), FILA('r1', 'REC-GAS', { diametro: '3/8', salidas_conectadas: ['s1'] })];
  });

  it('está cerrado hasta que se abre y pinta la salida, el recorrido con su resta y lo que paga cada espacio en su partida', () => {
    render(<InstalacionesDeGasDeLaZona zona={ZONA} puedeEditar onCambio={vi.fn()} onError={vi.fn()} />);
    expect(screen.queryByTestId('cuerpo-de-las-instalaciones-de-gas')).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Instalación de gas de Cimentación' }));
    expect(screen.getByTestId('salida-de-gas-resumen')).toHaveTextContent('Estufa · IGAS-01030 · trae 12.00 m de tubo');
    expect(screen.getByTestId('recorrido-de-gas-resumen')).toHaveTextContent('Medido 25.00 m (25.00 de la línea + 0.00 de subida) − tubo de 2 salidas conectadas 20.00 m = exceso 5.00 ml');
    expect(screen.getByLabelText('Tubo que ya traen las salidas conectadas de Recorrido de gas 2')).toHaveTextContent('boiler : −8.00 m');
    expect(screen.getByTestId('instalaciones-de-gas-resumen')).toHaveTextContent('1 salidas · 1 recorridos · medido 25.00 m − tubo de las salidas 20.00 m = exceso 5.00 m');
    const tomas = screen.getByRole('table', { name: 'Lo que paga la instalación de gas de cada espacio' });
    expect(tomas.querySelector('[data-concepto="IGAS-01030"]')).toHaveAttribute('data-estado-de-partida', 'cuenta');
    expect(tomas.querySelector('[data-concepto="EJ-880"]')).toHaveAttribute('data-estado-de-partida', 'propuesto');
  });

  it('guarda la salida con su aparato, equipo y espacio; el recorrido con subida y salidas conectadas; y quita', async () => {
    const { onCambio } = pintar(true);
    fireEvent.click(screen.getByLabelText('Equipo de Salida de gas 1'));
    fireEvent.click(screen.getByRole('button', { name: 'Guardar Salida de gas 1' }));
    await waitFor(() =>
      expect(m.cambiar).toHaveBeenCalledWith({ instalacionId: 's1', data: { elemento_clave: 'SAL-GAS', trazo_id: 't-s1', aparato: 'estufa', variante: 'IGAS-01030', con_ranura: true, con_mueble: true } }),
    );
    await waitFor(() => expect(onCambio).toHaveBeenCalled());
    fireEvent.change(screen.getByLabelText('Subida de Recorrido de gas 2'), { target: { value: '2,8' } });
    fireEvent.click(screen.getByRole('button', { name: 'Guardar Recorrido de gas 2' }));
    await waitFor(() =>
      expect(m.cambiar).toHaveBeenLastCalledWith({
        instalacionId: 'r1',
        data: { elemento_clave: 'REC-GAS', trazo_id: 't-r1', diametro: '3/8', subida_m: 2.8, salidas_conectadas: ['s1'] },
      }),
    );
    fireEvent.click(screen.getByLabelText(/Conectar estufa s1 a Recorrido de gas 2/));
    fireEvent.change(screen.getByLabelText('Espacio de Recorrido de gas 2'), { target: { value: 'esp2' } });
    await waitFor(() => expect(m.cambiar).toHaveBeenLastCalledWith({ instalacionId: 'r1', data: expect.objectContaining({ salidas_conectadas: [], espacio_id: 'esp2' }) }));
    fireEvent.click(screen.getByRole('button', { name: 'Quitar Salida de gas 1' }));
    await waitFor(() => expect(m.quitar).toHaveBeenCalledWith({ instalacionId: 's1' }));
  });

  it('una subida fuera de rango no se manda y un error del servidor se avisa', async () => {
    const { onError } = pintar(true);
    fireEvent.change(screen.getByLabelText('Subida de Recorrido de gas 2'), { target: { value: '99' } });
    fireEvent.click(screen.getByRole('button', { name: 'Guardar Recorrido de gas 2' }));
    await waitFor(() => expect(onError).toHaveBeenCalledWith('La subida va de 0 a 30 m.'));
    expect(m.cambiar).not.toHaveBeenCalled();
    fireEvent.change(screen.getByLabelText('Subida de Recorrido de gas 2'), { target: { value: '1' } });
    m.cambiar.mockRejectedValue(new Error('Una salida ya está conectada a otro recorrido: su tubo se restaría dos veces.'));
    fireEvent.click(screen.getByRole('button', { name: 'Guardar Recorrido de gas 2' }));
    await waitFor(() => expect(onError).toHaveBeenCalledWith(expect.stringContaining('se restaría dos veces')));
  });

  it('propone el concepto si nadie lo ha propuesto; quien solo lee no edita ni propone', async () => {
    const { onCambio } = pintar(true);
    fireEvent.click(screen.getByRole('button', { name: 'Proponer el concepto de tubería de gas' }));
    await waitFor(() => expect(m.proponerZona).toHaveBeenCalledWith({ zonaId: 'z1' }));
    await waitFor(() => expect(onCambio).toHaveBeenCalledWith(expect.stringContaining('propuesto')));
  });

  it('quien solo lee ve los campos desactivados y sin botones', () => {
    pintar(false, false);
    expect(screen.getByLabelText('Aparato de Salida de gas 1')).toBeDisabled();
    expect(screen.getByLabelText('Diámetro de Recorrido de gas 2')).toBeDisabled();
    expect(screen.getByLabelText('Espacio de Salida de gas 1')).toBeDisabled();
    expect(screen.queryByRole('button', { name: 'Quitar Salida de gas 1' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Proponer el concepto de tubería de gas' })).not.toBeInTheDocument();
  });

  it('una instalación con un dato que no vale muestra su motivo; una zona vacía lo dice', () => {
    m.calculo.current = CALCULO_ZONA({
      instalaciones: [ITEM('s1', 'SAL-GAS', null, { error: 'El aparato no existe.' })],
      advertencias: ['Una instalación no se puede calcular: el aparato no existe.'],
    });
    pintar(true);
    expect(screen.getByTestId('instalacion-de-gas-error')).toHaveTextContent('El aparato no existe.');
    fireEvent.click(screen.getByRole('button', { name: 'Instalación de gas de Cimentación' }));
    m.calculo.current = CALCULO_ZONA({ instalaciones: [], por_espacio: [], totales: { salidas: 0, recorridos: 0, medido_m: 0, resta_m: 0, exceso_m: 0, conceptos: [] } });
    fireEvent.click(screen.getByRole('button', { name: 'Instalación de gas de Cimentación' }));
    expect(screen.getByText(/La zona no tiene salidas ni recorridos/)).toBeInTheDocument();
  });
});

const ZONAS = {
  plano_id: 'p1', escala_definida: true, puntos_de_nivel: [],
  zonas: [{ id: 'z1', nombre: 'Planta baja', altura_libre_m: '3.000', espesor_m: '0.120' }, { id: 'z2', nombre: 'Planta alta', altura_libre_m: '3.000', espesor_m: '0.120' }],
};

function pintarTrazo(puedeEditar: boolean, tipo: string) {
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

describe('Asignar un trazo: de gas en un punto y en una línea', () => {
  beforeEach(() => {
    m.zonas.current = ZONAS;
  });

  it('un punto se mide como la salida de gas de un aparato, con su variante', async () => {
    const { onCambio } = pintarTrazo(true, 'Point');
    expect(screen.getByTestId('salida-de-gas-del-punto')).toHaveTextContent('Cada salida de gas toma del catálogo vigente su salida, su ranura en muro y su equipo');
    fireEvent.click(screen.getByRole('button', { name: 'Medir una salida de gas con este punto' }));
    await waitFor(() => expect(m.agregar).toHaveBeenCalledWith({ zonaId: 'z1', data: { elemento_clave: 'SAL-GAS', trazo_id: 't1', aparato: 'estufa' } }));
    await waitFor(() => expect(onCambio).toHaveBeenCalledWith(expect.stringContaining('Salida de gas de Estufa agregada a «Planta baja»')));
    fireEvent.change(screen.getByLabelText('Zona de la salida de gas del punto'), { target: { value: 'z2' } });
    fireEvent.change(screen.getByLabelText('Aparato de la salida de gas del punto'), { target: { value: 'recamara' } });
    fireEvent.change(screen.getByLabelText('Variante de la salida de gas del punto'), { target: { value: 'IGAS-01111' } });
    fireEvent.click(screen.getByRole('button', { name: 'Medir una salida de gas con este punto' }));
    await waitFor(() => expect(m.agregar).toHaveBeenLastCalledWith({ zonaId: 'z2', data: { elemento_clave: 'SAL-GAS', trazo_id: 't1', aparato: 'recamara', variante: 'IGAS-01111' } }));
  });

  it('un error del servidor al medir el punto se avisa', async () => {
    m.agregar.mockRejectedValue(new Error('Ese trazo ya mide otra salida o recorrido: se contaría dos veces.'));
    const { onError } = pintarTrazo(true, 'Point');
    fireEvent.click(screen.getByRole('button', { name: 'Medir una salida de gas con este punto' }));
    await waitFor(() => expect(onError).toHaveBeenCalledWith(expect.stringContaining('se contaría dos veces')));
  });

  it('una línea se mide como el recorrido de una tubería de gas con su subida opcional', async () => {
    const { onCambio, onError } = pintarTrazo(true, 'LineString');
    expect(screen.getByTestId('recorrido-de-gas-de-la-linea')).toHaveTextContent('solo cuenta el exceso sobre el tubo que ya trae cada salida conectada');
    fireEvent.click(screen.getByRole('button', { name: 'Medir un recorrido de gas con esta línea' }));
    await waitFor(() => expect(m.agregar).toHaveBeenCalledWith({ zonaId: 'z1', data: { elemento_clave: 'REC-GAS', trazo_id: 't1' } }));
    await waitFor(() => expect(onCambio).toHaveBeenCalledWith(expect.stringContaining('Recorrido de gas agregado a «Planta baja»')));
    fireEvent.change(screen.getByLabelText('Subida del recorrido de gas de la línea'), { target: { value: '3' } });
    fireEvent.click(screen.getByRole('button', { name: 'Medir un recorrido de gas con esta línea' }));
    await waitFor(() => expect(m.agregar).toHaveBeenLastCalledWith({ zonaId: 'z1', data: { elemento_clave: 'REC-GAS', trazo_id: 't1', subida_m: 3 } }));
    fireEvent.change(screen.getByLabelText('Subida del recorrido de gas de la línea'), { target: { value: '99' } });
    fireEvent.click(screen.getByRole('button', { name: 'Medir un recorrido de gas con esta línea' }));
    await waitFor(() => expect(onError).toHaveBeenCalledWith(expect.stringContaining('0 a 30 m')));
  });

  it('quien no edita no ve las acciones, ni un plano sin zonas', () => {
    pintarTrazo(false, 'Point');
    expect(screen.queryByTestId('salida-de-gas-del-punto')).not.toBeInTheDocument();
  });

  it('sin zonas en el plano no hay nada que medir', () => {
    m.zonas.current = { ...ZONAS, zonas: [] };
    pintarTrazo(true, 'Point');
    expect(screen.queryByTestId('salida-de-gas-del-punto')).not.toBeInTheDocument();
  });
});
