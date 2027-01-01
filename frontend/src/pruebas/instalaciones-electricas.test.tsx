/**
 * La instalación eléctrica (SAL-ELE, REC-DUC, REC-CAB): la tarjeta de la biblioteca, el panel de la losa y el asignación de un trazo de un punto y de una línea solo pintan lo que responde el
 * servidor. Salida con los conceptos del catálogo (salida, ranura, cableado, mecanismo); el recorrido solo cuenta el exceso y muestra la resta; avisa la precedencia D-387/D-388; Control
 * de obra edita y los demás roles solo leen.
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
vi.mock('@/api/generado/instalaciones-electricas/instalaciones-electricas', () => ({
  // La hoja de estas pruebas no tiene circuitos: la tarjeta de la salida no pinta el selector.
  useCuadroDeCircuitosApiV1PlanosPlanoIdCircuitosGet: () => ({ data: undefined }),
  useArmarCircuitosApiV1PlanosPlanoIdCircuitosArmarPost: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useCambiarCircuitoApiV1CircuitosElectricosCircuitoIdPut: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useNuevoCircuitoApiV1PlanosPlanoIdCircuitosPost: () => ({ mutateAsync: vi.fn(), isPending: false }),
  usePasarSalidasAlCircuitoApiV1CircuitosElectricosCircuitoIdSalidasPut: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useQuitarCircuitoApiV1CircuitosElectricosCircuitoIdDelete: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useDefinicionDeLaInstalacionElectricaApiV1BibliotecaDeElementosInstalacionElectricaClaveGet: (clave: string) => ({ data: m.fichas.current[clave], isLoading: false }),
  useCalcularLaInstalacionElectricaApiV1BibliotecaDeElementosInstalacionElectricaClaveCalcularPost: () => ({ mutateAsync: m.calcular }),
  usePropuestasDeLaInstalacionElectricaApiV1BibliotecaDeElementosInstalacionElectricaClavePropuestasGet: () => ({ data: m.propuestas.current }),
  useProponerConceptoDeLaInstalacionElectricaApiV1BibliotecaDeElementosInstalacionElectricaClavePropuestasConceptoPost: () => ({ mutateAsync: m.proponer, isPending: false }),
  useCalculoDeLasInstalacionesElectricasApiV1ZonasDeLosaZonaIdInstalacionesElectricasCalculoGet: () => ({ data: m.calculo.current, isLoading: false, isError: false }),
  useInstalacionesElectricasDeLaZonaApiV1ZonasDeLosaZonaIdInstalacionesElectricasGet: () => ({ data: m.lista.current }),
  useProponerConceptosDeLasInstalacionesElectricasApiV1ZonasDeLosaZonaIdInstalacionesElectricasProponerConceptosPost: () => ({ mutateAsync: m.proponerZona, isPending: false }),
  useCambiarInstalacionElectricaApiV1InstalacionesElectricasDeZonaInstalacionIdPut: () => ({ mutateAsync: m.cambiar, isPending: false }),
  useQuitarInstalacionElectricaApiV1InstalacionesElectricasDeZonaInstalacionIdDelete: () => ({ mutateAsync: m.quitar, isPending: false }),
  useAgregarInstalacionElectricaApiV1ZonasDeLosaZonaIdInstalacionesElectricasPost: () => ({ mutateAsync: m.agregar, isPending: false }),
}));
vi.mock('@/api/generado/instalaciones-de-gas/instalaciones-de-gas', () => ({
  useAgregarInstalacionDeGasApiV1ZonasDeLosaZonaIdInstalacionesDeGasPost: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useDefinicionDeLaInstalacionDeGasApiV1BibliotecaDeElementosInstalacionDeGasClaveGet: () => ({ data: undefined }),
}));
vi.mock('@/api/generado/instalaciones-hidrosanitarias/instalaciones-hidrosanitarias', () => ({
  useAgregarInstalacionApiV1ZonasDeLosaZonaIdInstalacionesHidrosanitariasPost: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useDefinicionDeLaInstalacionApiV1BibliotecaDeElementosInstalacionHidrosanitariaClaveGet: () => ({ data: { diametros: [], aparatos: [], parametros_por_defecto: {} } }),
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

import { InstalacionesElectricasDeLaZona } from '@/cuantificador/InstalacionesElectricasDeLaZona';
import { PantallaDeElementos } from '@/cuantificador/elementos/PantallaDeElementos';
import { TarjetaInstalacionElectrica } from '@/cuantificador/elementos/TarjetaInstalacionElectrica';
import { ZonaDeLosaDelTrazo } from '@/cuantificador/ZonasDeLosa';

const C = (clave: string, extra: Record<string, unknown> = {}) => ({ clave, descripcion: `Concepto ${clave}`, unidad: 'sal', estado: 'catalogo', provisional: false, ...extra });
const NUEVO = (clave: string, variante: string) => ({ ...C(clave, { unidad: 'ml', estado: 'propuesto', provisional: true }), variante });
const PENDIENTES = [{ clave: 'E1', texto: 'Qué variante, tipo y partes llevan por omisión.' }];
const ANOMALIAS = [{ claves: ['IEC-02020'], texto: 'El registro 4x4 trae la chalupa en cantidad −1.' }];

const FICHA_SAL = {
  clave: 'SAL-ELE', nombre: 'Salida eléctrica (contacto, apagador, luminaria…)', se_mide_por: 'punto del plano por salida (pza)', forma: 'salida', familia: '',
  categoria: { clave: 'instalacion_electrica', nombre: 'Instalación eléctrica' }, subcategoria: { clave: 'salidas', nombre: 'Salidas eléctricas' },
  aparatos: [
    {
      clave: 'contacto', nombre: 'Contacto', ranura: C('IEC-02010'),
      variantes: [{ clave: 'IEC-01011', etiqueta: 'ducto de 4 m', descripcion: 'Contacto 4 m', tubo_m: 4 }, { clave: 'IEC-01012', etiqueta: 'ducto de 10 m', descripcion: 'Contacto 10 m', tubo_m: 10 }],
      tipos: [
        { clave: 'duplex', etiqueta: 'Duplex', cableado: C('IEC-10040', { unidad: 'pza' }), mecanismo: C('IEC-11040', { unidad: 'pza' }), cable_m: 21 },
        { clave: 'fuerza', etiqueta: 'De fuerza duplex', cableado: C('IEC-10041', { unidad: 'pza' }), mecanismo: C('IEC-11041', { unidad: 'pza' }), cable_m: 36 },
      ],
    },
    {
      clave: 'spot_plafon', nombre: 'Spot de plafón', ranura: null, variantes: [{ clave: 'IEC-01260', etiqueta: 'ducto de 3 m', descripcion: 'Spot', tubo_m: 3 }],
      tipos: [{ clave: 'estandar', etiqueta: 'Luminaria spot', cableado: null, mecanismo: C('IEC-20040', { unidad: 'pza' }), cable_m: 4 }],
    },
  ],
  tipos_de_ducto: [], calibres: [], diametros: [], conceptos_nuevos: [], parametros_por_defecto: {}, formulas: ['Una salida = 1 salida + 1 ranura + 1 cableado + 1 mecanismo.'],
  anomalias: ANOMALIAS, pendientes: PENDIENTES,
};
const FICHA_DUC = {
  ...FICHA_SAL, clave: 'REC-DUC', nombre: 'Recorrido de poliducto o poliflex', se_mide_por: 'metro lineal de trazo, solo el exceso', forma: 'recorrido', familia: 'ducto',
  subcategoria: { clave: 'recorridos', nombre: 'Recorridos' }, aparatos: [], anomalias: [],
  tipos_de_ducto: [{ clave: 'poliducto', diametros: ['1/2', '3/4'] }, { clave: 'poliflex', diametros: ['1/2', '3/4', '1'] }],
  conceptos_nuevos: [NUEVO('EJ-890', 'poliducto:1/2'), NUEVO('EJ-891', 'poliducto:3/4'), NUEVO('EJ-894', 'poliflex:1')], parametros_por_defecto: { tipo_de_ducto: 'poliducto', diametro: '1/2', subida_m: 0 },
  formulas: ['Exceso = máx(0, medido − resta).'],
};
const FICHA_CAB = {
  ...FICHA_DUC, clave: 'REC-CAB', nombre: 'Recorrido de cableado por calibre', familia: 'cable', tipos_de_ducto: [], calibres: ['14', '12', '10', '8'],
  conceptos_nuevos: [NUEVO('EJ-895', '14'), NUEVO('EJ-896', '12')], parametros_por_defecto: { calibre: '14', conductores: 2, subida_m: 0 },
};

const CAL_SALIDA = {
  clave: 'SAL-ELE', forma: 'salida', familia: '', parametros: { aparato: 'contacto', tipo: 'duplex', con_ranura: true, con_cableado: true, con_mecanismo: true }, aparato: { clave: 'contacto', nombre: 'Contacto' },
  salida: { clave: 'IEC-01011', descripcion: 'Salida eléctrica para contacto' }, tubo_incluido: [{ material: 'poliducto', diametro: '1/2', metros: 4 }, { material: 'cable', diametro: '12', metros: 12 }],
  tubo_incluido_m: 4, cable_incluido_m: 21, insumos: [],
  conceptos: [
    { parte: 'salida', elemento_clave: 'SAL-ELE', ref: null, concepto: C('IEC-01011'), toma: ['ducto'], cantidad: 1, unidad: 'sal', nota: 'Salida del aparato con su ducto.', propuesta: null },
    { parte: 'ranura', elemento_clave: 'SAL-ELE', ref: null, concepto: C('IEC-02010'), toma: ['ranura'], cantidad: 1, unidad: 'sal', nota: 'Ranura y conexión en el muro.', propuesta: null },
    { parte: 'cableado', elemento_clave: 'SAL-ELE', ref: null, concepto: C('IEC-10040', { unidad: 'pza' }), toma: ['cable'], cantidad: 1, unidad: 'pza', nota: 'Cableado.', propuesta: null },
    { parte: 'mecanismo', elemento_clave: 'SAL-ELE', ref: null, concepto: C('IEC-11040', { unidad: 'pza' }), toma: ['pieza'], cantidad: 1, unidad: 'pza', nota: 'Placa.', propuesta: null },
  ],
  por_espacio: [], mano_de_obra: { estado: 'incluida_en_el_catalogo', nota: 'La mano de obra ya viene en el APU de cada concepto.' },
  no_incluye: [{ clave: 'recorrido', texto: 'El ducto que pasa de lo que ya trae la salida se mide con un recorrido.' }], advertencias: ['Aviso de la salida.'], pendientes: [],
};
const CAL_DUCTO = {
  clave: 'REC-DUC', forma: 'recorrido', familia: 'ducto', parametros: { tipo_de_ducto: 'poliducto', diametro: '1/2', subida_m: 0 }, material: { clave: 'poliducto', nombre: 'poliducto reforzado' },
  largo_de_la_linea_m: 12, subida_m: 0, trayecto_m: 12, conductores: null, medido_m: 12, resta_m: 8, exceso_m: 4, suma: true,
  restas: [
    { salida_id: '0', aparato: 'apagador', variante: null, concepto: null, tubo_m: 4, tubo: [] },
    { salida_id: '1', aparato: 'contacto', variante: null, concepto: null, tubo_m: 4, tubo: [] },
  ],
  insumos: [{ parte: 'ducto', clave: 'ELE-00001', descripcion: 'POLIDUCTO NARANJA 100 MTS 1/2', unidad: 'RLL', cantidad: 0.04, nota: '4 ml × 0.01 RLL por ml.' }],
  conceptos: [{ parte: 'recorrido', elemento_clave: 'REC-DUC', ref: null, concepto: NUEVO('EJ-890', 'poliducto:1/2'), toma: ['ducto'], cantidad: 4, unidad: 'ml', nota: '4.00 ml de exceso.', propuesta: null }],
  por_espacio: [], mano_de_obra: { estado: 'sin_mano_de_obra', nota: 'Sin mano de obra por ml: no se inventa un destajo.' }, no_incluye: [], advertencias: [], pendientes: [],
};
const CAL_CABLE = {
  ...CAL_DUCTO, clave: 'REC-CAB', familia: 'cable', parametros: { calibre: '14', conductores: 2, subida_m: 0 }, material: { clave: 'cable', nombre: 'Cable calibre 14' }, largo_de_la_linea_m: 15,
  trayecto_m: 15, conductores: 2, medido_m: 30, resta_m: 16, exceso_m: 14,
  restas: [{ salida_id: '0', aparato: 'apagador', variante: null, concepto: null, tubo_m: 12, tubo: [] }, { salida_id: '1', aparato: 'spot_plafon', variante: null, concepto: null, tubo_m: 4, tubo: [] }],
  conceptos: [{ parte: 'recorrido', elemento_clave: 'REC-CAB', ref: null, concepto: NUEVO('EJ-895', '14'), toma: ['cable'], cantidad: 14, unidad: 'ml', nota: '14.00 ml de exceso.', propuesta: null }],
};
const PROPUESTA = (estado = 'pendiente') => ({
  id: 'p1', elemento_clave: 'REC-DUC', concepto_clave: 'EJ-890', clase: 'concepto_nuevo', estado, version: estado === 'autorizada' ? 1 : null, resumen: 'r', motivos: [], cambios: [],
  destajo_por_definir: null, propuso_nombre: 'Costos', propuso_rol: 'costos',
});

beforeEach(() => {
  for (const f of [m.calcular, m.proponer, m.proponerZona, m.cambiar, m.quitar, m.agregar, m.autorizar, m.rechazar]) f.mockReset();
  m.calcular.mockImplementation(async ({ clave }: { clave: string }) => (clave === 'SAL-ELE' ? CAL_SALIDA : clave === 'REC-DUC' ? CAL_DUCTO : CAL_CABLE));
  m.proponer.mockResolvedValue({ creadas: ['a'], omitidas: [] });
  m.proponerZona.mockResolvedValue({ creadas: ['a'], omitidas: [] });
  m.cambiar.mockResolvedValue({});
  m.quitar.mockResolvedValue(undefined);
  m.agregar.mockResolvedValue({});
  m.fichas.current = { 'SAL-ELE': FICHA_SAL, 'REC-DUC': FICHA_DUC, 'REC-CAB': FICHA_CAB };
  m.propuestas.current = [];
  m.biblioteca.current = [
    {
      clave: 'instalacion_electrica', nombre: 'Instalación eléctrica',
      subcategorias: [
        { clave: 'salidas', nombre: 'Salidas', elementos: [{ clave: 'SAL-ELE', nombre: 'Salida eléctrica', tipo: 'salida_electrica' }] },
        { clave: 'recorridos', nombre: 'Recorridos', elementos: [{ clave: 'REC-DUC', nombre: 'Recorrido de ducto', tipo: 'recorrido_de_ducto' }, { clave: 'REC-CAB', nombre: 'Recorrido de cableado', tipo: 'recorrido_de_cableado' }] },
      ],
    },
  ];
});

describe('TarjetaInstalacionElectrica · salida', () => {
  it('calcula con el aparato y pinta los cuatro conceptos del catálogo que toma, el ducto y el cable que ya incluye', async () => {
    render(<TarjetaInstalacionElectrica clave="SAL-ELE" rol="costos" />);
    await waitFor(() =>
      expect(m.calcular).toHaveBeenCalledWith({ clave: 'SAL-ELE', data: { aparato: 'contacto', con_ranura: true, con_cableado: true, con_mecanismo: true } }),
    );
    expect(await screen.findByTestId('salida-ducto')).toHaveTextContent('Ya incluye 4.00 m de ducto y 21.00 m de conductor (4.00 m de poliducto de 1/2″ + 12.00 m de cable cal. 12)');
    const filas = document.querySelectorAll('[data-conceptos-de-la-instalacion] [data-concepto]');
    expect([...filas].map((f) => f.getAttribute('data-concepto'))).toEqual(['IEC-01011', 'IEC-02010', 'IEC-10040', 'IEC-11040']);
    expect(filas[0]).toHaveTextContent('Salida con ducto (losa)');
    expect(filas[1]).toHaveTextContent('Ranura y conexión en muro');
    expect(filas[2]).toHaveTextContent('Cableado');
    expect(filas[3]).toHaveTextContent('Placa, tapa o luminaria');
    expect(screen.getByTestId('instalacion-mano-de-obra')).toHaveTextContent('La mano de obra ya viene en el APU');
    expect(screen.getByText('Aviso de la salida.')).toBeInTheDocument();
    expect(screen.getByText('E1')).toBeInTheDocument();
    expect(screen.getByLabelText('Anomalías del catálogo')).toHaveTextContent('IEC-02020');
  });

  it('la variante y el tipo eligen la clave exacta; lo que el catálogo no trae queda desactivado', async () => {
    render(<TarjetaInstalacionElectrica clave="SAL-ELE" rol="costos" />);
    await waitFor(() => expect(m.calcular).toHaveBeenCalledTimes(1));
    fireEvent.change(screen.getByLabelText('Variante de la salida eléctrica'), { target: { value: 'IEC-01012' } });
    fireEvent.change(screen.getByLabelText('Tipo de la salida eléctrica'), { target: { value: 'fuerza' } });
    await waitFor(() =>
      expect(m.calcular).toHaveBeenLastCalledWith({
        clave: 'SAL-ELE', data: { aparato: 'contacto', variante: 'IEC-01012', tipo: 'fuerza', con_ranura: true, con_cableado: true, con_mecanismo: true },
      }),
    );
    fireEvent.click(screen.getByLabelText('Cableado'));
    await waitFor(() => expect(m.calcular).toHaveBeenLastCalledWith({ clave: 'SAL-ELE', data: expect.objectContaining({ con_cableado: false }) }));
    fireEvent.change(screen.getByLabelText('Aparato de la salida eléctrica'), { target: { value: 'spot_plafon' } });
    await waitFor(() =>
      expect(m.calcular).toHaveBeenLastCalledWith({ clave: 'SAL-ELE', data: { aparato: 'spot_plafon', con_ranura: false, con_cableado: false, con_mecanismo: true } }),
    );
    expect(screen.getByLabelText('Ranura y conexión en muro')).toBeDisabled();
    expect(screen.getByLabelText('Cableado')).toBeDisabled();
  });

  it('un error del servidor se muestra', async () => {
    m.calcular.mockRejectedValue(new Error('El aparato no es una salida eléctrica.'));
    render(<TarjetaInstalacionElectrica clave="SAL-ELE" rol="costos" />);
    expect(await screen.findByRole('alert')).toHaveTextContent('no es una salida eléctrica');
  });
});

describe('TarjetaInstalacionElectrica · recorrido', () => {
  it('el ducto manda tipo, diámetro, subida y las salidas que alimenta, y muestra la resta y el exceso', async () => {
    render(<TarjetaInstalacionElectrica clave="REC-DUC" rol="costos" />);
    await waitFor(() => expect(m.calcular).toHaveBeenCalledWith({ clave: 'REC-DUC', data: { largo_m: 10, tipo_de_ducto: 'poliducto', salidas: [] } }));
    fireEvent.click(screen.getByRole('button', { name: 'Agregar una salida que alimenta' }));
    await waitFor(() => expect(m.calcular).toHaveBeenLastCalledWith({ clave: 'REC-DUC', data: { largo_m: 10, tipo_de_ducto: 'poliducto', salidas: [{ aparato: 'apagador' }] } }));
    expect(await screen.findByTestId('recorrido-medido')).toHaveTextContent('Medido 12.00 m (12.00 de la línea + 0.00 de subida) · poliducto reforzado de 1/2″');
    expect(screen.getByTestId('recorrido-resta')).toHaveTextContent('− lo que ya traen las 2 salidas conectadas: 8.00 m (apagador 4.00 m + contacto 4.00 m)');
    expect(screen.getByTestId('recorrido-exceso')).toHaveTextContent('exceso 4.00 ml');
    const filas = document.querySelectorAll('[data-conceptos-de-la-instalacion] [data-concepto]');
    expect([...filas].map((f) => f.getAttribute('data-concepto'))).toEqual(['EJ-890']);
    expect(screen.getByTestId('instalacion-mano-de-obra')).toHaveTextContent('Sin mano de obra por ml');
    fireEvent.change(screen.getByLabelText('Tipo de ducto del recorrido'), { target: { value: 'poliflex' } });
    fireEvent.change(screen.getByLabelText('Diámetro del recorrido'), { target: { value: '1' } });
    fireEvent.change(screen.getByLabelText('Subida del recorrido en metros'), { target: { value: '2.8' } });
    await waitFor(() =>
      expect(m.calcular).toHaveBeenLastCalledWith({ clave: 'REC-DUC', data: { largo_m: 10, tipo_de_ducto: 'poliflex', diametro: '1', subida_m: 2.8, salidas: [{ aparato: 'apagador' }] } }),
    );
    fireEvent.click(screen.getByRole('button', { name: 'Quitar la salida 1' }));
    await waitFor(() => expect(m.calcular).toHaveBeenLastCalledWith({ clave: 'REC-DUC', data: expect.objectContaining({ salidas: [] }) }));
  });

  it('el cableado manda calibre y conductores y mide en metros de conductor', async () => {
    render(<TarjetaInstalacionElectrica clave="REC-CAB" rol="costos" />);
    await waitFor(() => expect(m.calcular).toHaveBeenCalledWith({ clave: 'REC-CAB', data: { largo_m: 10, salidas: [] } }));
    fireEvent.change(screen.getByLabelText('Calibre del recorrido'), { target: { value: '12' } });
    fireEvent.change(screen.getByLabelText('Conductores del recorrido'), { target: { value: '3' } });
    await waitFor(() => expect(m.calcular).toHaveBeenLastCalledWith({ clave: 'REC-CAB', data: { largo_m: 10, calibre: '12', conductores: 3, salidas: [] } }));
    expect(await screen.findByTestId('recorrido-medido')).toHaveTextContent('Medido 30.00 m de conductor (15.00 de la línea + 0.00 de subida × 2 conductores) · Cable calibre 14');
    expect(screen.getByTestId('recorrido-exceso')).toHaveTextContent('exceso 14.00 ml');
    fireEvent.change(screen.getByLabelText('Conductores del recorrido'), { target: { value: '9' } });
    await new Promise((r) => setTimeout(r, 400));
    expect(m.calcular).toHaveBeenCalledTimes(2);
  });

  it('si lo medido no pasa de lo que traen las salidas dice que no suma; un largo que no es número no manda el cálculo', async () => {
    m.calcular.mockResolvedValue({ ...CAL_DUCTO, exceso_m: 0, suma: false, conceptos: [{ ...CAL_DUCTO.conceptos[0], cantidad: 0 }] });
    render(<TarjetaInstalacionElectrica clave="REC-DUC" rol="costos" />);
    expect(await screen.findByTestId('recorrido-exceso')).toHaveTextContent('no suma');
    await waitFor(() => expect(m.calcular).toHaveBeenCalledTimes(1));
    fireEvent.change(screen.getByLabelText('Largo del recorrido en metros'), { target: { value: 'largo' } });
    await new Promise((r) => setTimeout(r, 400));
    expect(m.calcular).toHaveBeenCalledTimes(1);
  });

  it('Costos propone los conceptos sin poder autorizar; Control de obra lo ve pendiente en su bandeja', async () => {
    const { rerender } = render(<TarjetaInstalacionElectrica clave="REC-DUC" rol="costos" />);
    expect(document.querySelector('[data-concepto-propuesto="EJ-890"]')).toHaveAttribute('data-estado-propuesta', 'sin_proponer');
    fireEvent.click(screen.getByRole('button', { name: 'Proponer los conceptos de ducto y cableado' }));
    await waitFor(() => expect(m.proponer).toHaveBeenCalledWith({ clave: 'REC-DUC' }));
    m.propuestas.current = [PROPUESTA()];
    rerender(<TarjetaInstalacionElectrica clave="REC-DUC" rol="costos" />);
    expect(document.querySelector('[data-concepto-propuesto="EJ-890"]')).toHaveAttribute('data-estado-propuesta', 'pendiente');
    expect(screen.queryByRole('button', { name: 'Autorizar' })).not.toBeInTheDocument();
    rerender(<TarjetaInstalacionElectrica clave="REC-DUC" rol="control_obra" />);
    // Autorizar es de la bandeja de Control de obra (flujo único): la tarjeta solo dice que está pendiente.
    expect(screen.queryByRole('button', { name: 'Autorizar' })).not.toBeInTheDocument();
    expect(screen.getByText(/Pendiente en la bandeja de autorización de Control de obra/)).toBeInTheDocument();
  });

  it('la biblioteca abre la tarjeta de cada elemento de la instalación eléctrica', () => {
    render(<PantallaDeElementos clave="REC-CAB" rol="control_obra" />);
    expect(screen.getByLabelText('REC-CAB Recorrido de cableado por calibre')).toBeInTheDocument();
  });
});

const ZONA = { id: 'z1', plano_id: 'p1', nombre: 'Cimentación', nivel: null, cota_piso_m: '0.000', losas: [] } as never;
const ESPACIOS = [{ id: 'esp1', nombre: 'Sala' }, { id: 'esp2', nombre: 'Cocina' }] as never;

const ITEM = (id: string, clave: string, calculo: Record<string, unknown> | null, extra: Record<string, unknown> = {}) => ({
  id, elemento_clave: clave, trazo_id: `t-${id}`, espacio_id: null, longitud_m: clave.startsWith('REC') ? 12 : null, error: null, calculo, ...extra,
});
const FILA = (id: string, clave: string, extra: Record<string, unknown> = {}) => ({
  id, zona_id: 'z1', elemento_clave: clave, trazo_id: `t-${id}`, aparato: null, variante: null, tipo: null, con_ranura: true, con_cableado: true, con_mecanismo: true, tipo_de_ducto: null,
  diametro: null, calibre: null, conductores: null, subida_m: 0, espacio_id: null, salidas_conectadas: [], ...extra,
});
const PRECEDENCIA = {
  espacio_id: 'esp1', espacio_nombre: 'Sala', nivel: 'Planta baja', ranura: 'IEC-02010', etapa_de_la_ranura: 'Instalaciones eléctricas PB', cadena: 'EST-02310', etapa_de_la_cadena: 'Estructura',
  texto: 'La cadena de cerramiento EST-02310 (etapa «Estructura») está antes que la ranura eléctrica IEC-02010 (etapa «Instalaciones eléctricas PB») de Sala: va antes (D-387/D-388).',
};
const CALCULO_ZONA = (extra: Record<string, unknown> = {}) => ({
  zona: { id: 'z1', plano_id: 'p1', nombre: 'Cimentación', nivel: null, cota_piso_m: 0 },
  escala_definida: true,
  instalaciones: [ITEM('s1', 'SAL-ELE', CAL_SALIDA), ITEM('r1', 'REC-DUC', CAL_DUCTO), ITEM('c1', 'REC-CAB', CAL_CABLE)],
  totales: {
    salidas: 1, recorridos: 2, ducto: { medido_m: 12, resta_m: 8, exceso_m: 4 }, cable: { medido_m: 30, resta_m: 16, exceso_m: 14 },
    conceptos: [{ concepto: C('IEC-01011'), unidad: 'sal', cantidad: 1, propuesta: null }, { concepto: NUEVO('EJ-890', 'poliducto:1/2'), unidad: 'ml', cantidad: 4, propuesta: null }],
  },
  por_espacio: [
    {
      espacio_id: 'esp1', espacio_nombre: 'Sala',
      conceptos: [
        {
          parte: 'salida', elemento_clave: 'SAL-ELE', ref: null, concepto: C('IEC-01011'), toma: [], cantidad: 1, unidad: 'sal', nota: '',
          resolucion: { estado: 'cuenta', cuenta: true, aviso: null, concepto_id: 'c1', partida_id: 'pa1', partida_nombre: 'Salidas CIM' },
        },
        {
          parte: 'recorrido', elemento_clave: 'REC-DUC', ref: null, concepto: NUEVO('EJ-890', 'poliducto:1/2'), toma: [], cantidad: 4, unidad: 'ml', nota: '',
          resolucion: { estado: 'propuesto', cuenta: false, aviso: 'Aún es una propuesta.', concepto_id: null, partida_id: null, partida_nombre: null },
        },
      ],
    },
  ],
  precedencias: [PRECEDENCIA],
  advertencias: [PRECEDENCIA.texto],
  ...extra,
});

function pintar(puedeEditar: boolean, puedeProponer = puedeEditar) {
  const onCambio = vi.fn();
  const onError = vi.fn();
  render(<InstalacionesElectricasDeLaZona zona={ZONA} puedeEditar={puedeEditar} puedeProponer={puedeProponer} espacios={ESPACIOS} onCambio={onCambio} onError={onError} />);
  fireEvent.click(screen.getByRole('button', { name: 'Instalación eléctrica de Cimentación' }));
  return { onCambio, onError };
}

describe('InstalacionesElectricasDeLaZona', () => {
  beforeEach(() => {
    m.calculo.current = CALCULO_ZONA();
    m.lista.current = [
      FILA('s1', 'SAL-ELE', { aparato: 'contacto', variante: 'IEC-01011', tipo: 'duplex' }),
      FILA('r1', 'REC-DUC', { tipo_de_ducto: 'poliducto', diametro: '1/2', salidas_conectadas: ['s1'] }),
      FILA('c1', 'REC-CAB', { calibre: '14', conductores: 2, salidas_conectadas: ['s1'] }),
    ];
  });

  it('está cerrado hasta que se abre y pinta la salida, los recorridos con su resta, la precedencia y lo que paga cada espacio en su partida', () => {
    render(<InstalacionesElectricasDeLaZona zona={ZONA} puedeEditar onCambio={vi.fn()} onError={vi.fn()} />);
    expect(screen.queryByTestId('cuerpo-de-las-instalaciones-electricas')).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Instalación eléctrica de Cimentación' }));
    expect(screen.getByTestId('salida-electrica-resumen')).toHaveTextContent('Contacto · IEC-01011 · trae 4.00 m de ducto y 21.00 m de cable');
    const [ducto, cable] = screen.getAllByTestId('recorrido-electrico-resumen');
    expect(ducto).toHaveTextContent('Medido 12.00 m (12.00 de la línea + 0.00 de subida) − ducto de 2 salidas conectadas 8.00 m = exceso 4.00 ml');
    expect(cable).toHaveTextContent('Medido 30.00 m de conductor (15.00 m × 2) − cable de 2 salidas conectadas 16.00 m = exceso 14.00 ml');
    expect(screen.getByLabelText('Lo que ya traen las salidas conectadas de Recorrido de ducto 2')).toHaveTextContent('contacto : −4.00 m');
    expect(screen.getByTestId('instalaciones-electricas-resumen')).toHaveTextContent('ducto: medido 12.00 m − lo que traen las salidas 8.00 m = exceso 4.00 m · cable: medido 30.00 m − 16.00 m = exceso 14.00 m');
    const precedencia = screen.getByTestId('precedencias-de-muro');
    expect(precedencia).toHaveTextContent('D-387/D-388');
    expect(precedencia.querySelector('[data-cadena="EST-02310"][data-ranura="IEC-02010"]')).not.toBeNull();
    const tomas = screen.getByRole('table', { name: 'Lo que paga la instalación eléctrica de cada espacio' });
    expect(tomas.querySelector('[data-concepto="IEC-01011"]')).toHaveAttribute('data-estado-de-partida', 'cuenta');
    expect(tomas.querySelector('[data-concepto="EJ-890"]')).toHaveAttribute('data-estado-de-partida', 'propuesto');
  });

  it('sin precedencias no hay aviso de D-387/D-388', () => {
    m.calculo.current = CALCULO_ZONA({ precedencias: [], advertencias: [] });
    pintar(true);
    expect(screen.queryByTestId('precedencias-de-muro')).not.toBeInTheDocument();
  });

  it('guarda la salida con su tipo y partes; el ducto con tipo, diámetro y salidas; el cableado con calibre y conductores; y quita', async () => {
    const { onCambio } = pintar(true);
    fireEvent.click(screen.getByLabelText('Cableado de Salida eléctrica 1'));
    fireEvent.change(screen.getByLabelText('Tipo de Salida eléctrica 1'), { target: { value: 'fuerza' } });
    fireEvent.click(screen.getByRole('button', { name: 'Guardar Salida eléctrica 1' }));
    await waitFor(() =>
      expect(m.cambiar).toHaveBeenCalledWith({
        instalacionId: 's1',
        data: { elemento_clave: 'SAL-ELE', trazo_id: 't-s1', aparato: 'contacto', variante: 'IEC-01011', tipo: 'fuerza', con_ranura: true, con_cableado: false, con_mecanismo: true },
      }),
    );
    await waitFor(() => expect(onCambio).toHaveBeenCalled());
    fireEvent.change(screen.getByLabelText('Tipo de ducto de Recorrido de ducto 2'), { target: { value: 'poliflex' } });
    fireEvent.change(screen.getByLabelText('Diámetro de Recorrido de ducto 2'), { target: { value: '1' } });
    fireEvent.change(screen.getByLabelText('Subida de Recorrido de ducto 2'), { target: { value: '2,8' } });
    fireEvent.click(screen.getByRole('button', { name: 'Guardar Recorrido de ducto 2' }));
    await waitFor(() =>
      expect(m.cambiar).toHaveBeenLastCalledWith({
        instalacionId: 'r1', data: { elemento_clave: 'REC-DUC', trazo_id: 't-r1', tipo_de_ducto: 'poliflex', diametro: '1', subida_m: 2.8, salidas_conectadas: ['s1'] },
      }),
    );
    fireEvent.change(screen.getByLabelText('Calibre de Recorrido de cableado 3'), { target: { value: '10' } });
    fireEvent.change(screen.getByLabelText('Conductores de Recorrido de cableado 3'), { target: { value: '3' } });
    fireEvent.click(screen.getByRole('button', { name: 'Guardar Recorrido de cableado 3' }));
    await waitFor(() =>
      expect(m.cambiar).toHaveBeenLastCalledWith({
        instalacionId: 'c1', data: { elemento_clave: 'REC-CAB', trazo_id: 't-c1', calibre: '10', conductores: 3, subida_m: 0, salidas_conectadas: ['s1'] },
      }),
    );
    fireEvent.click(screen.getAllByLabelText(/Conectar contacto s1 a Recorrido de ducto 2/)[0]!);
    fireEvent.change(screen.getByLabelText('Espacio de Recorrido de ducto 2'), { target: { value: 'esp2' } });
    await waitFor(() => expect(m.cambiar).toHaveBeenLastCalledWith({ instalacionId: 'r1', data: expect.objectContaining({ salidas_conectadas: [], espacio_id: 'esp2' }) }));
    fireEvent.click(screen.getByRole('button', { name: 'Quitar Salida eléctrica 1' }));
    await waitFor(() => expect(m.quitar).toHaveBeenCalledWith({ instalacionId: 's1' }));
  });

  it('una subida o unos conductores fuera de rango no se mandan y un error del servidor se avisa', async () => {
    const { onError } = pintar(true);
    fireEvent.change(screen.getByLabelText('Subida de Recorrido de ducto 2'), { target: { value: '99' } });
    fireEvent.click(screen.getByRole('button', { name: 'Guardar Recorrido de ducto 2' }));
    await waitFor(() => expect(onError).toHaveBeenCalledWith('La subida va de 0 a 30 m.'));
    expect(m.cambiar).not.toHaveBeenCalled();
    fireEvent.change(screen.getByLabelText('Conductores de Recorrido de cableado 3'), { target: { value: '9' } });
    fireEvent.click(screen.getByRole('button', { name: 'Guardar Recorrido de cableado 3' }));
    await waitFor(() => expect(onError).toHaveBeenCalledWith('La subida va de 0 a 30 m y los conductores de 1 a 6.'));
    fireEvent.change(screen.getByLabelText('Subida de Recorrido de ducto 2'), { target: { value: '1' } });
    m.cambiar.mockRejectedValue(new Error('Una salida ya está conectada a otro recorrido de ducto: su ducto se restaría dos veces.'));
    fireEvent.click(screen.getByRole('button', { name: 'Guardar Recorrido de ducto 2' }));
    await waitFor(() => expect(onError).toHaveBeenCalledWith(expect.stringContaining('se restaría dos veces')));
  });

  it('propone los conceptos si nadie los ha propuesto', async () => {
    const { onCambio } = pintar(true);
    fireEvent.click(screen.getByRole('button', { name: 'Proponer los conceptos de ducto y cableado' }));
    await waitFor(() => expect(m.proponerZona).toHaveBeenCalledWith({ zonaId: 'z1' }));
    await waitFor(() => expect(onCambio).toHaveBeenCalledWith(expect.stringContaining('propuestos')));
  });

  it('quien solo lee ve los campos desactivados y sin botones', () => {
    pintar(false, false);
    expect(screen.getByLabelText('Aparato de Salida eléctrica 1')).toBeDisabled();
    expect(screen.getByLabelText('Diámetro de Recorrido de ducto 2')).toBeDisabled();
    expect(screen.getByLabelText('Espacio de Salida eléctrica 1')).toBeDisabled();
    expect(screen.queryByRole('button', { name: 'Quitar Salida eléctrica 1' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Proponer los conceptos de ducto y cableado' })).not.toBeInTheDocument();
  });

  it('una instalación con un dato que no vale muestra su motivo; una zona vacía lo dice', () => {
    m.calculo.current = CALCULO_ZONA({
      instalaciones: [ITEM('s1', 'SAL-ELE', null, { error: 'El aparato no existe.' })], precedencias: [], advertencias: ['Una instalación no se puede calcular: el aparato no existe.'],
    });
    pintar(true);
    expect(screen.getByTestId('instalacion-electrica-error')).toHaveTextContent('El aparato no existe.');
    fireEvent.click(screen.getByRole('button', { name: 'Instalación eléctrica de Cimentación' }));
    m.calculo.current = CALCULO_ZONA({
      instalaciones: [], por_espacio: [], precedencias: [], advertencias: [],
      totales: { salidas: 0, recorridos: 0, ducto: { medido_m: 0, resta_m: 0, exceso_m: 0 }, cable: { medido_m: 0, resta_m: 0, exceso_m: 0 }, conceptos: [] },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Instalación eléctrica de Cimentación' }));
    expect(screen.getByText(/La losa no tiene salidas ni recorridos/)).toBeInTheDocument();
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

describe('Asignar un trazo: en un punto y en una línea', () => {
  beforeEach(() => {
    m.zonas.current = ZONAS;
  });

  it('un punto se mide como una salida eléctrica con su ducto y su tipo', async () => {
    const { onCambio } = pintarTrazo(true, 'Point');
    expect(screen.getByTestId('salida-electrica-del-punto')).toHaveTextContent('su salida con ducto, su ranura en muro, su cableado y su placa o luminaria');
    fireEvent.click(screen.getByRole('button', { name: 'Medir una salida eléctrica con este punto' }));
    await waitFor(() => expect(m.agregar).toHaveBeenCalledWith({ zonaId: 'z1', data: { elemento_clave: 'SAL-ELE', trazo_id: 't1', aparato: 'contacto' } }));
    await waitFor(() => expect(onCambio).toHaveBeenCalledWith(expect.stringContaining('Salida de Contacto agregada a «Planta baja»')));
    fireEvent.change(screen.getByLabelText('Zona de la salida eléctrica del punto'), { target: { value: 'z2' } });
    fireEvent.change(screen.getByLabelText('Variante de la salida eléctrica del punto'), { target: { value: 'IEC-01012' } });
    fireEvent.change(screen.getByLabelText('Tipo de la salida eléctrica del punto'), { target: { value: 'fuerza' } });
    fireEvent.click(screen.getByRole('button', { name: 'Medir una salida eléctrica con este punto' }));
    await waitFor(() =>
      expect(m.agregar).toHaveBeenLastCalledWith({ zonaId: 'z2', data: { elemento_clave: 'SAL-ELE', trazo_id: 't1', aparato: 'contacto', variante: 'IEC-01012', tipo: 'fuerza' } }),
    );
  });

  it('un error del servidor al medir el punto se avisa', async () => {
    m.agregar.mockRejectedValue(new Error('Ese trazo ya mide otra salida o recorrido: se contaría dos veces.'));
    const { onError } = pintarTrazo(true, 'Point');
    fireEvent.click(screen.getByRole('button', { name: 'Medir una salida eléctrica con este punto' }));
    await waitFor(() => expect(onError).toHaveBeenCalledWith(expect.stringContaining('se contaría dos veces')));
  });

  it('una línea se mide como recorrido de ducto o de cableado con sus parámetros opcionales', async () => {
    const { onCambio, onError } = pintarTrazo(true, 'LineString');
    expect(screen.getByTestId('recorrido-electrico-de-la-linea')).toHaveTextContent('solo cuenta el exceso sobre el ducto o el cable que ya trae cada salida conectada');
    fireEvent.click(screen.getByRole('button', { name: 'Medir un recorrido eléctrico con esta línea' }));
    await waitFor(() => expect(m.agregar).toHaveBeenCalledWith({ zonaId: 'z1', data: { elemento_clave: 'REC-DUC', trazo_id: 't1', tipo_de_ducto: 'poliducto' } }));
    await waitFor(() => expect(onCambio).toHaveBeenCalledWith(expect.stringContaining('Recorrido de ducto agregado a «Planta baja»')));
    fireEvent.change(screen.getByLabelText('Clase del recorrido eléctrico de la línea'), { target: { value: 'REC-CAB' } });
    fireEvent.change(screen.getByLabelText('Calibre del recorrido de la línea'), { target: { value: '10' } });
    fireEvent.change(screen.getByLabelText('Conductores del recorrido de la línea'), { target: { value: '3' } });
    fireEvent.change(screen.getByLabelText('Subida del recorrido eléctrico de la línea'), { target: { value: '3' } });
    fireEvent.click(screen.getByRole('button', { name: 'Medir un recorrido eléctrico con esta línea' }));
    await waitFor(() =>
      expect(m.agregar).toHaveBeenLastCalledWith({ zonaId: 'z1', data: { elemento_clave: 'REC-CAB', trazo_id: 't1', calibre: '10', conductores: 3, subida_m: 3 } }),
    );
    fireEvent.change(screen.getByLabelText('Subida del recorrido eléctrico de la línea'), { target: { value: '99' } });
    fireEvent.click(screen.getByRole('button', { name: 'Medir un recorrido eléctrico con esta línea' }));
    await waitFor(() => expect(onError).toHaveBeenCalledWith(expect.stringContaining('0 a 30 m')));
    fireEvent.change(screen.getByLabelText('Subida del recorrido eléctrico de la línea'), { target: { value: '' } });
    fireEvent.change(screen.getByLabelText('Conductores del recorrido de la línea'), { target: { value: '8' } });
    fireEvent.click(screen.getByRole('button', { name: 'Medir un recorrido eléctrico con esta línea' }));
    await waitFor(() => expect(onError).toHaveBeenCalledWith('Los conductores van de 1 a 6.'));
  });

  it('quien no edita no ve las acciones, ni un plano sin zonas', () => {
    pintarTrazo(false, 'Point');
    expect(screen.queryByTestId('salida-electrica-del-punto')).not.toBeInTheDocument();
  });

  it('sin zonas en el plano no hay nada que medir', () => {
    m.zonas.current = { ...ZONAS, zonas: [] };
    pintarTrazo(true, 'Point');
    expect(screen.queryByTestId('salida-electrica-del-punto')).not.toBeInTheDocument();
  });
});
