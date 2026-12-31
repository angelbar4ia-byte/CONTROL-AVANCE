/**
 * La instalación hidrosanitaria (SAL-HID, SAL-SAN, REC-HID, REC-SAN): la tarjeta de la biblioteca, el panel de la losa y el asignación de un trazo de un punto y de una línea solo pintan lo que
 * responde el servidor. Salida por aparato con los conceptos del catálogo; el recorrido solo cuenta el exceso y muestra la resta; Control de obra edita y los demás roles solo leen.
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
vi.mock('@/api/generado/instalaciones-hidrosanitarias/instalaciones-hidrosanitarias', () => ({
  useDefinicionDeLaInstalacionApiV1BibliotecaDeElementosInstalacionHidrosanitariaClaveGet: (clave: string) => ({ data: m.fichas.current[clave], isLoading: false }),
  useCalcularLaInstalacionApiV1BibliotecaDeElementosInstalacionHidrosanitariaClaveCalcularPost: () => ({ mutateAsync: m.calcular }),
  usePropuestasDeLaInstalacionApiV1BibliotecaDeElementosInstalacionHidrosanitariaClavePropuestasGet: () => ({ data: m.propuestas.current }),
  useProponerConceptoDeLaInstalacionApiV1BibliotecaDeElementosInstalacionHidrosanitariaClavePropuestasConceptoPost: () => ({ mutateAsync: m.proponer, isPending: false }),
  useCalculoDeLasInstalacionesApiV1ZonasDeLosaZonaIdInstalacionesHidrosanitariasCalculoGet: () => ({ data: m.calculo.current, isLoading: false, isError: false }),
  useInstalacionesDeLaZonaApiV1ZonasDeLosaZonaIdInstalacionesHidrosanitariasGet: () => ({ data: m.lista.current }),
  useProponerConceptosDeLasInstalacionesApiV1ZonasDeLosaZonaIdInstalacionesHidrosanitariasProponerConceptosPost: () => ({ mutateAsync: m.proponerZona, isPending: false }),
  useCambiarInstalacionApiV1InstalacionesHidrosanitariasDeZonaInstalacionIdPut: () => ({ mutateAsync: m.cambiar, isPending: false }),
  useQuitarInstalacionApiV1InstalacionesHidrosanitariasDeZonaInstalacionIdDelete: () => ({ mutateAsync: m.quitar, isPending: false }),
  useAgregarInstalacionApiV1ZonasDeLosaZonaIdInstalacionesHidrosanitariasPost: () => ({ mutateAsync: m.agregar, isPending: false }),
}));
vi.mock('@/api/generado/instalaciones-electricas/instalaciones-electricas', () => ({
  useAgregarInstalacionElectricaApiV1ZonasDeLosaZonaIdInstalacionesElectricasPost: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useDefinicionDeLaInstalacionElectricaApiV1BibliotecaDeElementosInstalacionElectricaClaveGet: () => ({
    data: { aparatos: [], tipos_de_ducto: [{ clave: 'poliducto', diametros: ['1/2', '3/4'] }, { clave: 'poliflex', diametros: ['1/2', '3/4', '1'] }], calibres: ['14', '12', '10', '8'], parametros_por_defecto: { diametro: '1/2', calibre: '14' } },
  }),
}));
vi.mock('@/api/generado/instalaciones-de-gas/instalaciones-de-gas', () => ({
  useAgregarInstalacionDeGasApiV1ZonasDeLosaZonaIdInstalacionesDeGasPost: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useDefinicionDeLaInstalacionDeGasApiV1BibliotecaDeElementosInstalacionDeGasClaveGet: () => ({ data: undefined }),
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

import { InstalacionesHidrosanitariasDeLaZona } from '@/cuantificador/InstalacionesHidrosanitariasDeLaZona';
import { PantallaDeElementos } from '@/cuantificador/elementos/PantallaDeElementos';
import { TarjetaInstalacionHidrosanitaria } from '@/cuantificador/elementos/TarjetaInstalacionHidrosanitaria';
import { ZonaDeLosaDelTrazo } from '@/cuantificador/ZonasDeLosa';

const C = (clave: string, extra: Record<string, unknown> = {}) => ({ clave, descripcion: `Concepto ${clave}`, unidad: 'sal', estado: 'catalogo', provisional: false, ...extra });
const NUEVO = (clave: string, diametro: string) => ({ ...C(clave, { unidad: 'ml', estado: 'propuesto', provisional: true }), diametro });
const PENDIENTES = [{ clave: 'H2', texto: 'Tubo que ya trae cada salida = el de su APU.' }];

const FICHA_SAL_HID = {
  clave: 'SAL-HID', nombre: 'Salida hidráulica de aparato', se_mide_por: 'punto del plano por aparato (pza)', forma: 'salida', servicio: 'hidraulica',
  categoria: { clave: 'instalacion_hidraulica', nombre: 'Instalación hidráulica' }, subcategoria: { clave: 'salidas', nombre: 'Salidas de aparato' },
  aparatos: [
    { clave: 'wc', nombre: 'WC', salida: C('IHD-01040'), ranura: C('IHD-02040'), mueble: C('MSA-01010', { unidad: 'pza' }), variantes: [], tubo_m: 1 },
    { clave: 'regadera', nombre: 'Regadera', salida: C('IHD-01050'), ranura: null, mueble: C('MSA-01021', { unidad: 'pza' }), variantes: [], tubo_m: 3 },
  ],
  diametros: [], conceptos_nuevos: [], parametros_por_defecto: {}, formulas: ['Una salida = 1 salida del catálogo + 1 ranura y conexión + 1 mueble.'], pendientes: PENDIENTES,
};
const FICHA_SAL_SAN = {
  ...FICHA_SAL_HID, clave: 'SAL-SAN', nombre: 'Salida sanitaria de aparato', servicio: 'sanitaria', categoria: { clave: 'instalacion_sanitaria', nombre: 'Instalación sanitaria' },
  aparatos: [
    {
      clave: 'wc', nombre: 'WC (4″)', salida: C('ISN-01040'), ranura: null, mueble: null, tubo_m: 3,
      variantes: [{ clave: 'ISN-01040', etiqueta: 'salida lateral', descripcion: 'WC lateral', tubo_m: 3 }, { clave: 'ISN-01041', etiqueta: 'salida trasera', descripcion: 'WC trasera', tubo_m: 3 }],
    },
  ],
};
const FICHA_REC_HID = {
  ...FICHA_SAL_HID, clave: 'REC-HID', nombre: 'Recorrido de tubería hidráulica (CPVC)', se_mide_por: 'metro lineal de trazo, solo el exceso', forma: 'recorrido', subcategoria: { clave: 'recorridos', nombre: 'Recorridos de tubería' },
  diametros: ['1/2', '3/4', '1'], conceptos_nuevos: [NUEVO('EJ-870', '1/2'), NUEVO('EJ-871', '3/4'), NUEVO('EJ-872', '1')], parametros_por_defecto: { diametro: '1/2', servicio_de_agua: null, subida_m: 0 },
  formulas: ['Exceso = máx(0, medido − resta).'],
};
const FICHA_REC_SAN = { ...FICHA_REC_HID, clave: 'REC-SAN', servicio: 'sanitaria', aparatos: FICHA_SAL_SAN.aparatos, diametros: ['2', '3', '4', '6'], conceptos_nuevos: [NUEVO('EJ-873', '2'), NUEVO('EJ-875', '4')], parametros_por_defecto: { diametro: '4', servicio_de_agua: null, subida_m: 0 } };

const CAL_SALIDA = {
  clave: 'SAL-HID', forma: 'salida', servicio: 'hidraulica', parametros: { aparato: 'wc', con_ranura: true, con_mueble: false }, aparato: { clave: 'wc', nombre: 'WC' },
  salida: { clave: 'IHD-01040', descripcion: 'Salida hidráulica para wc' }, tubo_incluido: [{ material: 'cpvc', diametro: '1/2', metros: 1 }], tubo_incluido_m: 1, insumos: [],
  conceptos: [
    { parte: 'salida', elemento_clave: 'SAL-HID', ref: null, concepto: C('IHD-01040'), toma: ['tubo'], cantidad: 1, unidad: 'sal', nota: 'Salida del aparato en la cimentación.', propuesta: null },
    { parte: 'ranura', elemento_clave: 'SAL-HID', ref: null, concepto: C('IHD-02040'), toma: ['ranura'], cantidad: 1, unidad: 'sal', nota: 'Ranura y conexión en el muro.', propuesta: null },
  ],
  por_espacio: [], mano_de_obra: { estado: 'incluida_en_el_catalogo', nota: 'La mano de obra ya viene en el APU de cada concepto.' },
  no_incluye: [{ clave: 'recorrido', texto: 'El tubo que pasa de lo que ya trae la salida se mide con un recorrido.' }], advertencias: ['Aviso de la salida.'], pendientes: [],
};
const CAL_RECORRIDO = {
  clave: 'REC-HID', forma: 'recorrido', servicio: 'hidraulica', parametros: { diametro: '1/2', subida_m: 0 }, material: { clave: 'cpvc', nombre: 'CPVC' }, largo_de_la_linea_m: 10, subida_m: 0,
  medido_m: 10, resta_m: 6, exceso_m: 4, suma: true,
  restas: [
    { salida_id: '0', aparato: 'wc', variante: null, concepto: null, tubo_m: 1, tubo: [] },
    { salida_id: '1', aparato: 'lavamanos', variante: null, concepto: null, tubo_m: 2, tubo: [] },
    { salida_id: '2', aparato: 'regadera', variante: null, concepto: null, tubo_m: 3, tubo: [] },
  ],
  insumos: [{ parte: 'tubo', clave: 'HID-00024', descripcion: 'TUBO CPVC 1/2', unidad: 'M', cantidad: 4, nota: '4 ml × 1 M por ml.' }],
  conceptos: [{ parte: 'recorrido', elemento_clave: 'REC-HID', ref: null, concepto: NUEVO('EJ-870', '1/2'), toma: ['tubo'], cantidad: 4, unidad: 'ml', nota: '4.00 ml de exceso.', propuesta: null }],
  por_espacio: [], mano_de_obra: { estado: 'sin_mano_de_obra', nota: 'Sin mano de obra por ml: no se inventa un destajo.' }, no_incluye: [], advertencias: [], pendientes: [],
};
const PROPUESTA = (estado = 'pendiente') => ({
  id: 'p1', elemento_clave: 'REC-HID', concepto_clave: 'EJ-870', clase: 'concepto_nuevo', estado, version: estado === 'autorizada' ? 1 : null, resumen: 'r', motivos: [], cambios: [],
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
  m.fichas.current = { 'SAL-HID': FICHA_SAL_HID, 'SAL-SAN': FICHA_SAL_SAN, 'REC-HID': FICHA_REC_HID, 'REC-SAN': FICHA_REC_SAN };
  m.propuestas.current = [];
  m.biblioteca.current = [
    {
      clave: 'instalacion_hidraulica', nombre: 'Instalación hidráulica',
      subcategorias: [
        { clave: 'salidas', nombre: 'Salidas', elementos: [{ clave: 'SAL-HID', nombre: 'Salida hidráulica de aparato', tipo: 'salida_hidraulica' }] },
        { clave: 'recorridos', nombre: 'Recorridos', elementos: [{ clave: 'REC-HID', nombre: 'Recorrido', tipo: 'recorrido_hidraulico' }] },
      ],
    },
  ];
});

describe('TarjetaInstalacionHidrosanitaria · salida', () => {
  it('calcula con el aparato y pinta los conceptos del catálogo que toma y el tubo que ya incluye', async () => {
    render(<TarjetaInstalacionHidrosanitaria clave="SAL-HID" rol="costos" />);
    await waitFor(() => expect(m.calcular).toHaveBeenCalledWith({ clave: 'SAL-HID', data: { aparato: 'wc', con_ranura: true, con_mueble: false } }));
    expect(await screen.findByTestId('salida-tubo')).toHaveTextContent('Ya incluye 1.00 m de tubo (1.00 m de CPVC de 1/2″)');
    const filas = document.querySelectorAll('[data-conceptos-de-la-instalacion] [data-concepto]');
    expect([...filas].map((f) => f.getAttribute('data-concepto'))).toEqual(['IHD-01040', 'IHD-02040']);
    expect(filas[0]).toHaveTextContent('Salida (CIM)');
    expect(filas[1]).toHaveTextContent('Ranura y conexión en muro');
    expect(screen.getByTestId('instalacion-mano-de-obra')).toHaveTextContent('La mano de obra ya viene en el APU');
    expect(screen.getByText('Aviso de la salida.')).toBeInTheDocument();
    expect(screen.getByText('H2')).toBeInTheDocument();
    // El mueble se agrega; una regadera no trae ranura en el catálogo y su casilla queda desactivada.
    fireEvent.click(screen.getByLabelText('Mueble'));
    await waitFor(() => expect(m.calcular).toHaveBeenLastCalledWith({ clave: 'SAL-HID', data: { aparato: 'wc', con_ranura: true, con_mueble: true } }));
    fireEvent.change(screen.getByLabelText('Aparato de la salida'), { target: { value: 'regadera' } });
    await waitFor(() => expect(m.calcular).toHaveBeenLastCalledWith({ clave: 'SAL-HID', data: { aparato: 'regadera', con_ranura: false, con_mueble: true } }));
    expect(screen.getByLabelText('Ranura y conexión en muro')).toBeDisabled();
  });

  it('la sanitaria elige la variante exacta del catálogo', async () => {
    m.calcular.mockResolvedValue({ ...CAL_SALIDA, clave: 'SAL-SAN', servicio: 'sanitaria' });
    render(<TarjetaInstalacionHidrosanitaria clave="SAL-SAN" rol="costos" />);
    await waitFor(() => expect(m.calcular).toHaveBeenCalledWith({ clave: 'SAL-SAN', data: { aparato: 'wc', con_ranura: false, con_mueble: false } }));
    fireEvent.change(screen.getByLabelText('Variante de la salida'), { target: { value: 'ISN-01041' } });
    await waitFor(() => expect(m.calcular).toHaveBeenLastCalledWith({ clave: 'SAL-SAN', data: { aparato: 'wc', variante: 'ISN-01041', con_ranura: false, con_mueble: false } }));
  });

  it('un error del servidor se muestra', async () => {
    m.calcular.mockRejectedValue(new Error('El aparato no es de la instalación hidráulica.'));
    render(<TarjetaInstalacionHidrosanitaria clave="SAL-HID" rol="costos" />);
    expect(await screen.findByRole('alert')).toHaveTextContent('El aparato no es de la instalación');
  });
});

describe('TarjetaInstalacionHidrosanitaria · recorrido', () => {
  it('manda las salidas que alimenta y muestra la resta y el exceso', async () => {
    render(<TarjetaInstalacionHidrosanitaria clave="REC-HID" rol="costos" />);
    await waitFor(() => expect(m.calcular).toHaveBeenCalledWith({ clave: 'REC-HID', data: { largo_m: 10, salidas: [] } }));
    fireEvent.click(screen.getByRole('button', { name: 'Agregar una salida que alimenta' }));
    await waitFor(() => expect(m.calcular).toHaveBeenLastCalledWith({ clave: 'REC-HID', data: { largo_m: 10, salidas: [{ aparato: 'wc' }] } }));
    expect(await screen.findByTestId('recorrido-medido')).toHaveTextContent('Medido 10.00 m (10.00 de la línea + 0.00 de subida) · CPVC de 1/2″');
    expect(screen.getByTestId('recorrido-resta')).toHaveTextContent('− tubo que ya traen las 3 salidas conectadas: 6.00 m (wc 1.00 m + lavamanos 2.00 m + regadera 3.00 m)');
    expect(screen.getByTestId('recorrido-exceso')).toHaveTextContent('exceso 4.00 ml');
    const filas = document.querySelectorAll('[data-conceptos-de-la-instalacion] [data-concepto]');
    expect([...filas].map((f) => f.getAttribute('data-concepto'))).toEqual(['EJ-870']);
    expect(filas[0]).toHaveTextContent('4.00 ml');
    expect(screen.getByTestId('instalacion-mano-de-obra')).toHaveTextContent('Sin mano de obra por ml');
    fireEvent.change(screen.getByLabelText('Diámetro del recorrido'), { target: { value: '3/4' } });
    fireEvent.change(screen.getByLabelText('Subida del recorrido en metros'), { target: { value: '2.8' } });
    await waitFor(() =>
      expect(m.calcular).toHaveBeenLastCalledWith({ clave: 'REC-HID', data: { largo_m: 10, diametro: '3/4', subida_m: 2.8, salidas: [{ aparato: 'wc' }] } }),
    );
    fireEvent.click(screen.getByRole('button', { name: 'Quitar la salida 1' }));
    await waitFor(() => expect(m.calcular).toHaveBeenLastCalledWith({ clave: 'REC-HID', data: { largo_m: 10, diametro: '3/4', subida_m: 2.8, salidas: [] } }));
  });

  it('si lo medido no pasa del tubo de las salidas dice que no suma; un largo que no es número no manda el cálculo', async () => {
    m.calcular.mockResolvedValue({ ...CAL_RECORRIDO, exceso_m: 0, suma: false, conceptos: [{ ...CAL_RECORRIDO.conceptos[0], cantidad: 0 }] });
    render(<TarjetaInstalacionHidrosanitaria clave="REC-HID" rol="costos" />);
    expect(await screen.findByTestId('recorrido-exceso')).toHaveTextContent('no suma');
    await waitFor(() => expect(m.calcular).toHaveBeenCalledTimes(1));
    fireEvent.change(screen.getByLabelText('Largo del recorrido en metros'), { target: { value: 'largo' } });
    await new Promise((r) => setTimeout(r, 400));
    expect(m.calcular).toHaveBeenCalledTimes(1);
  });

  it('Costos propone los conceptos sin poder autorizar; Control de obra lo ve pendiente en su bandeja', async () => {
    const { rerender } = render(<TarjetaInstalacionHidrosanitaria clave="REC-HID" rol="costos" />);
    expect(document.querySelector('[data-concepto-propuesto="EJ-870"]')).toHaveAttribute('data-estado-propuesta', 'sin_proponer');
    fireEvent.click(screen.getByRole('button', { name: 'Proponer los conceptos de tubería' }));
    await waitFor(() => expect(m.proponer).toHaveBeenCalledWith({ clave: 'REC-HID' }));
    m.propuestas.current = [PROPUESTA()];
    rerender(<TarjetaInstalacionHidrosanitaria clave="REC-HID" rol="costos" />);
    expect(document.querySelector('[data-concepto-propuesto="EJ-870"]')).toHaveAttribute('data-estado-propuesta', 'pendiente');
    expect(screen.queryByRole('button', { name: 'Autorizar' })).not.toBeInTheDocument();
    rerender(<TarjetaInstalacionHidrosanitaria clave="REC-HID" rol="control_obra" />);
    // Autorizar es de la bandeja de Control de obra (flujo único): la tarjeta solo dice que está pendiente.
    expect(screen.queryByRole('button', { name: 'Autorizar' })).not.toBeInTheDocument();
    expect(screen.getByText(/Pendiente en la bandeja de autorización de Control de obra/)).toBeInTheDocument();
  });

  it('la biblioteca abre la tarjeta de cada elemento de la instalación', () => {
    render(<PantallaDeElementos clave="REC-HID" rol="control_obra" />);
    expect(screen.getByLabelText('REC-HID Recorrido de tubería hidráulica (CPVC)')).toBeInTheDocument();
  });
});

const ZONA = { id: 'z1', plano_id: 'p1', nombre: 'Cimentación', nivel: null, cota_piso_m: '0.000', losas: [] } as never;
const ESPACIOS = [{ id: 'esp1', nombre: 'Baño norte' }, { id: 'esp2', nombre: 'Baño sur' }] as never;

const ITEM = (id: string, clave: string, calculo: Record<string, unknown> | null, extra: Record<string, unknown> = {}) => ({
  id, elemento_clave: clave, trazo_id: `t-${id}`, espacio_id: null, longitud_m: clave.startsWith('REC') ? 10 : null, error: null, calculo, ...extra,
});
const FILA = (id: string, clave: string, extra: Record<string, unknown> = {}) => ({
  id, zona_id: 'z1', elemento_clave: clave, trazo_id: `t-${id}`, aparato: null, variante: null, con_ranura: true, con_mueble: false, diametro: null, servicio_de_agua: null, subida_m: 0,
  espacio_id: null, salidas_conectadas: [], ...extra,
});
const CALCULO_ZONA = (extra: Record<string, unknown> = {}) => ({
  zona: { id: 'z1', plano_id: 'p1', nombre: 'Cimentación', nivel: null, cota_piso_m: 0 },
  escala_definida: true,
  instalaciones: [ITEM('s1', 'SAL-HID', CAL_SALIDA), ITEM('r1', 'REC-HID', CAL_RECORRIDO)],
  totales: { salidas: 1, recorridos: 1, medido_m: 10, resta_m: 6, exceso_m: 4, conceptos: [{ concepto: C('IHD-01040'), unidad: 'sal', cantidad: 1, propuesta: null }, { concepto: NUEVO('EJ-870', '1/2'), unidad: 'ml', cantidad: 4, propuesta: null }] },
  por_espacio: [
    {
      espacio_id: 'esp1', espacio_nombre: 'Baño norte',
      conceptos: [
        {
          parte: 'salida', elemento_clave: 'SAL-HID', ref: null, concepto: C('IHD-01040'), toma: [], cantidad: 1, unidad: 'sal', nota: '',
          resolucion: { estado: 'cuenta', cuenta: true, aviso: null, concepto_id: 'c1', partida_id: 'pa1', partida_nombre: 'Salidas CIM' },
        },
        {
          parte: 'recorrido', elemento_clave: 'REC-HID', ref: null, concepto: NUEVO('EJ-870', '1/2'), toma: [], cantidad: 4, unidad: 'ml', nota: '',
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
  render(<InstalacionesHidrosanitariasDeLaZona zona={ZONA} puedeEditar={puedeEditar} puedeProponer={puedeProponer} espacios={ESPACIOS} onCambio={onCambio} onError={onError} />);
  fireEvent.click(screen.getByRole('button', { name: 'Instalación hidrosanitaria de Cimentación' }));
  return { onCambio, onError };
}

describe('InstalacionesHidrosanitariasDeLaZona', () => {
  beforeEach(() => {
    m.calculo.current = CALCULO_ZONA();
    m.lista.current = [FILA('s1', 'SAL-HID', { aparato: 'wc' }), FILA('r1', 'REC-HID', { diametro: '1/2', salidas_conectadas: ['s1'] })];
  });

  it('está cerrado hasta que se abre y pinta la salida, el recorrido con su resta y lo que paga cada espacio en su partida', () => {
    render(<InstalacionesHidrosanitariasDeLaZona zona={ZONA} puedeEditar onCambio={vi.fn()} onError={vi.fn()} />);
    expect(screen.queryByTestId('cuerpo-de-las-instalaciones')).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Instalación hidrosanitaria de Cimentación' }));
    expect(screen.getByTestId('salida-resumen')).toHaveTextContent('WC · IHD-01040 · trae 1.00 m de tubo');
    expect(screen.getByTestId('recorrido-resumen')).toHaveTextContent('Medido 10.00 m (10.00 de la línea + 0.00 de subida) − tubo de 3 salidas conectadas 6.00 m = exceso 4.00 ml');
    expect(screen.getByLabelText('Tubo que ya traen las salidas conectadas de Recorrido hidráulico 2')).toHaveTextContent('lavamanos : −2.00 m');
    expect(screen.getByTestId('instalaciones-resumen')).toHaveTextContent('1 salidas · 1 recorridos · medido 10.00 m − tubo de las salidas 6.00 m = exceso 4.00 m');
    const tomas = screen.getByRole('table', { name: 'Lo que paga la instalación de cada espacio' });
    expect(tomas.querySelector('[data-concepto="IHD-01040"]')).toHaveAttribute('data-estado-de-partida', 'cuenta');
    expect(tomas.querySelector('[data-concepto="EJ-870"]')).toHaveAttribute('data-estado-de-partida', 'propuesto');
  });

  it('guarda la salida con su aparato, mueble y espacio; el recorrido con diámetro, subida y salidas conectadas; y quita', async () => {
    const { onCambio } = pintar(true);
    fireEvent.click(screen.getByLabelText('Mueble de Salida hidráulica 1'));
    fireEvent.click(screen.getByRole('button', { name: 'Guardar Salida hidráulica 1' }));
    await waitFor(() =>
      expect(m.cambiar).toHaveBeenCalledWith({ instalacionId: 's1', data: { elemento_clave: 'SAL-HID', trazo_id: 't-s1', aparato: 'wc', con_ranura: true, con_mueble: true } }),
    );
    await waitFor(() => expect(onCambio).toHaveBeenCalled());
    fireEvent.change(screen.getByLabelText('Diámetro de Recorrido hidráulico 2'), { target: { value: '3/4' } });
    fireEvent.change(screen.getByLabelText('Subida de Recorrido hidráulico 2'), { target: { value: '2,8' } });
    fireEvent.change(screen.getByLabelText('Servicio de Recorrido hidráulico 2'), { target: { value: 'caliente' } });
    fireEvent.click(screen.getByRole('button', { name: 'Guardar Recorrido hidráulico 2' }));
    await waitFor(() =>
      expect(m.cambiar).toHaveBeenLastCalledWith({
        instalacionId: 'r1',
        data: { elemento_clave: 'REC-HID', trazo_id: 't-r1', diametro: '3/4', servicio_de_agua: 'caliente', subida_m: 2.8, salidas_conectadas: ['s1'] },
      }),
    );
    fireEvent.click(screen.getByLabelText(/Conectar wc s1 a Recorrido hidráulico 2/));
    fireEvent.change(screen.getByLabelText('Espacio de Recorrido hidráulico 2'), { target: { value: 'esp2' } });
    await waitFor(() => expect(m.cambiar).toHaveBeenLastCalledWith({ instalacionId: 'r1', data: expect.objectContaining({ salidas_conectadas: [], espacio_id: 'esp2' }) }));
    fireEvent.click(screen.getByRole('button', { name: 'Quitar Salida hidráulica 1' }));
    await waitFor(() => expect(m.quitar).toHaveBeenCalledWith({ instalacionId: 's1' }));
  });

  it('una subida fuera de rango no se manda y un error del servidor se avisa', async () => {
    const { onError } = pintar(true);
    fireEvent.change(screen.getByLabelText('Subida de Recorrido hidráulico 2'), { target: { value: '99' } });
    fireEvent.click(screen.getByRole('button', { name: 'Guardar Recorrido hidráulico 2' }));
    await waitFor(() => expect(onError).toHaveBeenCalledWith('La subida va de 0 a 30 m.'));
    expect(m.cambiar).not.toHaveBeenCalled();
    fireEvent.change(screen.getByLabelText('Subida de Recorrido hidráulico 2'), { target: { value: '1' } });
    m.cambiar.mockRejectedValue(new Error('Una salida ya está conectada a otro recorrido: su tubo se restaría dos veces.'));
    fireEvent.click(screen.getByRole('button', { name: 'Guardar Recorrido hidráulico 2' }));
    await waitFor(() => expect(onError).toHaveBeenCalledWith(expect.stringContaining('se restaría dos veces')));
  });

  it('propone los conceptos si nadie los ha propuesto; quien solo lee no edita ni propone', async () => {
    const { onCambio } = pintar(true);
    fireEvent.click(screen.getByRole('button', { name: 'Proponer los conceptos de tubería' }));
    await waitFor(() => expect(m.proponerZona).toHaveBeenCalledWith({ zonaId: 'z1' }));
    await waitFor(() => expect(onCambio).toHaveBeenCalledWith(expect.stringContaining('propuestos')));
  });

  it('quien solo lee ve los campos desactivados y sin botones', () => {
    pintar(false, false);
    expect(screen.getByLabelText('Aparato de Salida hidráulica 1')).toBeDisabled();
    expect(screen.getByLabelText('Diámetro de Recorrido hidráulico 2')).toBeDisabled();
    expect(screen.getByLabelText('Espacio de Salida hidráulica 1')).toBeDisabled();
    expect(screen.queryByRole('button', { name: 'Quitar Salida hidráulica 1' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Proponer los conceptos de tubería' })).not.toBeInTheDocument();
  });

  it('una instalación con un dato que no vale muestra su motivo; una zona vacía lo dice', () => {
    m.calculo.current = CALCULO_ZONA({
      instalaciones: [ITEM('s1', 'SAL-HID', null, { error: 'El aparato no existe.' })],
      advertencias: ['Una instalación no se puede calcular: el aparato no existe.'],
    });
    pintar(true);
    expect(screen.getByTestId('instalacion-error')).toHaveTextContent('El aparato no existe.');
    fireEvent.click(screen.getByRole('button', { name: 'Instalación hidrosanitaria de Cimentación' }));
    m.calculo.current = CALCULO_ZONA({ instalaciones: [], por_espacio: [], totales: { salidas: 0, recorridos: 0, medido_m: 0, resta_m: 0, exceso_m: 0, conceptos: [] } });
    fireEvent.click(screen.getByRole('button', { name: 'Instalación hidrosanitaria de Cimentación' }));
    expect(screen.getByText(/La losa no tiene salidas ni recorridos/)).toBeInTheDocument();
  });
});

describe('El desagüe del mini split (PVC HD)', () => {
  const DE_TRES_CUARTOS = {
    ...CAL_RECORRIDO, clave: 'REC-SAN', servicio: 'sanitaria', parametros: { diametro: '3/4', subida_m: 0 }, material: { clave: 'pvc_hd', nombre: 'PVC HD' }, insumos: [],
    conceptos: [{ ...CAL_RECORRIDO.conceptos[0], elemento_clave: 'REC-SAN', concepto: NUEVO('EJ-878', '3/4') }],
    advertencias: ['El catálogo no trae tubo de PVC HD de 3/4″: falta darlo de alta.'],
  };

  it('la ficha de un concepto sin insumo dice que falta en vez de dejar la lista vacía', async () => {
    m.calcular.mockResolvedValue(DE_TRES_CUARTOS);
    render(<TarjetaInstalacionHidrosanitaria clave="REC-SAN" rol="costos" />);
    expect(await screen.findByTestId('instalacion-sin-insumo')).toHaveTextContent('el catálogo no lo trae y hay que darlo de alta');
    expect(screen.getByText('El catálogo no trae tubo de PVC HD de 3/4″: falta darlo de alta.')).toBeInTheDocument();
    expect(document.querySelector('[data-insumo]')).toBeNull();
  });

  it('el botón propone sin citar un rango de claves y el diámetro del formulario sigue al que cambió el servidor', () => {
    m.calculo.current = CALCULO_ZONA();
    m.lista.current = [FILA('s1', 'SAL-HID', { aparato: 'wc' }), FILA('r1', 'REC-HID', { diametro: '1/2', salidas_conectadas: ['s1'] })];
    const props = { zona: ZONA, puedeEditar: true, puedeProponer: true, espacios: ESPACIOS, onCambio: vi.fn(), onError: vi.fn() };
    const { rerender } = render(<InstalacionesHidrosanitariasDeLaZona {...props} />);
    fireEvent.click(screen.getByRole('button', { name: 'Instalación hidrosanitaria de Cimentación' }));
    expect(screen.getByRole('button', { name: 'Proponer los conceptos de tubería' }).textContent).toBe('Proponer los conceptos nuevos de tubería');
    expect(screen.getByLabelText('Diámetro de Recorrido hidráulico 2')).toHaveValue('1/2');
    m.lista.current = [FILA('s1', 'SAL-HID', { aparato: 'wc' }), FILA('r1', 'REC-HID', { diametro: '3/4', salidas_conectadas: ['s1'] })];
    rerender(<InstalacionesHidrosanitariasDeLaZona {...props} />);
    expect(screen.getByLabelText('Diámetro de Recorrido hidráulico 2')).toHaveValue('3/4');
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

  it('un punto se mide como la salida de un aparato, hidráulica o sanitaria, con su variante', async () => {
    const { onCambio } = pintarTrazo(true, 'Point');
    expect(screen.getByTestId('salida-de-aparato-del-punto')).toHaveTextContent('Cada salida toma del catálogo vigente su salida, su ranura en muro y su mueble');
    fireEvent.click(screen.getByRole('button', { name: 'Medir una salida con este punto' }));
    await waitFor(() => expect(m.agregar).toHaveBeenCalledWith({ zonaId: 'z1', data: { elemento_clave: 'SAL-HID', trazo_id: 't1', aparato: 'wc' } }));
    await waitFor(() => expect(onCambio).toHaveBeenCalledWith(expect.stringContaining('Salida de WC agregada a «Planta baja»')));
    fireEvent.change(screen.getByLabelText('Zona de la salida del punto'), { target: { value: 'z2' } });
    fireEvent.change(screen.getByLabelText('Instalación de la salida del punto'), { target: { value: 'SAL-SAN' } });
    fireEvent.change(screen.getByLabelText('Variante de la salida del punto'), { target: { value: 'ISN-01041' } });
    fireEvent.click(screen.getByRole('button', { name: 'Medir una salida con este punto' }));
    await waitFor(() => expect(m.agregar).toHaveBeenLastCalledWith({ zonaId: 'z2', data: { elemento_clave: 'SAL-SAN', trazo_id: 't1', aparato: 'wc', variante: 'ISN-01041' } }));
  });

  it('un error del servidor al medir el punto se avisa', async () => {
    m.agregar.mockRejectedValue(new Error('Ese trazo ya mide otra salida o recorrido: se contaría dos veces.'));
    const { onError } = pintarTrazo(true, 'Point');
    fireEvent.click(screen.getByRole('button', { name: 'Medir una salida con este punto' }));
    await waitFor(() => expect(onError).toHaveBeenCalledWith(expect.stringContaining('se contaría dos veces')));
  });

  it('una línea se mide como el recorrido de una tubería con su diámetro y subida opcionales', async () => {
    const { onCambio, onError } = pintarTrazo(true, 'LineString');
    expect(screen.getByTestId('recorrido-de-tuberia-de-la-linea')).toHaveTextContent('solo cuenta el exceso sobre el tubo que ya trae cada salida conectada');
    fireEvent.click(screen.getByRole('button', { name: 'Medir un recorrido con esta línea' }));
    await waitFor(() => expect(m.agregar).toHaveBeenCalledWith({ zonaId: 'z1', data: { elemento_clave: 'REC-HID', trazo_id: 't1' } }));
    await waitFor(() => expect(onCambio).toHaveBeenCalledWith(expect.stringContaining('Recorrido de tubería agregado a «Planta baja»')));
    fireEvent.change(screen.getByLabelText('Instalación del recorrido de la línea'), { target: { value: 'REC-SAN' } });
    fireEvent.change(screen.getByLabelText('Diámetro del recorrido de la línea'), { target: { value: '4' } });
    fireEvent.change(screen.getByLabelText('Subida del recorrido de la línea'), { target: { value: '3' } });
    fireEvent.click(screen.getByRole('button', { name: 'Medir un recorrido con esta línea' }));
    await waitFor(() => expect(m.agregar).toHaveBeenLastCalledWith({ zonaId: 'z1', data: { elemento_clave: 'REC-SAN', trazo_id: 't1', diametro: '4', subida_m: 3 } }));
    fireEvent.change(screen.getByLabelText('Subida del recorrido de la línea'), { target: { value: '99' } });
    fireEvent.click(screen.getByRole('button', { name: 'Medir un recorrido con esta línea' }));
    await waitFor(() => expect(onError).toHaveBeenCalledWith(expect.stringContaining('0 a 30 m')));
  });

  it('quien no edita no ve las acciones, ni un plano sin zonas', () => {
    pintarTrazo(false, 'Point');
    expect(screen.queryByTestId('salida-de-aparato-del-punto')).not.toBeInTheDocument();
  });

  it('sin zonas en el plano no hay nada que medir', () => {
    m.zonas.current = { ...ZONAS, zonas: [] };
    pintarTrazo(true, 'Point');
    expect(screen.queryByTestId('salida-de-aparato-del-punto')).not.toBeInTheDocument();
  });
});
