/**
 * El muro de concreto armado (MUR-CONCRETO): la tarjeta de la biblioteca y el panel de la zona solo pintan lo que responde el servidor. Dos conceptos nuevos propuestos
 * (EJ-850 concreto y EJ-851 acero con cimbra) con clave provisional y sin precios; Control de obra edita (espesor, parrilla, espacio) y los demás roles solo leen.
 */

import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const m = vi.hoisted(() => ({
  calcular: vi.fn(),
  proponer: vi.fn(),
  proponerZona: vi.fn(),
  cambiar: vi.fn(),
  quitar: vi.fn(),
  autorizar: vi.fn(),
  rechazar: vi.fn(),
  definicion: { current: undefined as unknown },
  propuestas: { current: [] as unknown[] },
  calculo: { current: undefined as unknown },
  biblioteca: { current: undefined as unknown },
}));

vi.mock('@/api/generado/muros-de-concreto/muros-de-concreto', () => ({
  useDefinicionDelMuroDeConcretoApiV1BibliotecaDeElementosMuroDeConcretoClaveGet: () => ({ data: m.definicion.current, isLoading: false }),
  useCalcularElMuroDeConcretoApiV1BibliotecaDeElementosMuroDeConcretoClaveCalcularPost: () => ({ mutateAsync: m.calcular }),
  usePropuestasDelMuroDeConcretoApiV1BibliotecaDeElementosMuroDeConcretoClavePropuestasGet: () => ({ data: m.propuestas.current }),
  useProponerConceptosDelMuroDeConcretoApiV1BibliotecaDeElementosMuroDeConcretoClavePropuestasConceptoPost: () => ({ mutateAsync: m.proponer, isPending: false }),
  useCalculoDeLosMurosDeConcretoApiV1ZonasDeLosaZonaIdMurosDeConcretoCalculoGet: () => ({ data: m.calculo.current, isLoading: false, isError: false }),
  useProponerConceptosDeLosMurosDeConcretoApiV1ZonasDeLosaZonaIdMurosDeConcretoProponerConceptosPost: () => ({ mutateAsync: m.proponerZona, isPending: false }),
  useCambiarMuroDeConcretoApiV1MurosDeConcretoDeZonaMuroIdPut: () => ({ mutateAsync: m.cambiar, isPending: false }),
  useQuitarMuroDeConcretoApiV1MurosDeConcretoDeZonaMuroIdDelete: () => ({ mutateAsync: m.quitar, isPending: false }),
}));
vi.mock('@/api/generado/biblioteca-de-elementos/biblioteca-de-elementos', () => ({
  useBibliotecaDeElementosApiV1BibliotecaDeElementosGet: () => ({ data: m.biblioteca.current }),
  useAutorizarPropuestaApiV1PropuestasDeEstructuraPropuestaIdAutorizarPost: () => ({ mutateAsync: m.autorizar }),
  useRechazarPropuestaApiV1PropuestasDeEstructuraPropuestaIdRechazarPost: () => ({ mutateAsync: m.rechazar }),
}));
vi.mock('@/app/queryClient', () => ({ queryClient: { invalidateQueries: vi.fn() } }));

import { MurosDeConcretoDeLaZona } from '@/cuantificador/MurosDeConcretoDeLaZona';
import { PantallaDeElementos } from '@/cuantificador/elementos/PantallaDeElementos';
import { TarjetaMuroConcreto } from '@/cuantificador/elementos/TarjetaMuroConcreto';

const PARAMETROS = { espesor_cm: 12, parrillas: 1, varilla_vertical: 3, separacion_vertical_cm: 20, varilla_horizontal: 3, separacion_horizontal_cm: 20 };
const CONCRETO = { clave: 'EJ-850', descripcion: 'Concreto de muro de concreto armado', unidad: 'm³', estado: 'propuesto', provisional: true };
const ACERO = { clave: 'EJ-851', descripcion: 'Acero y cimbra de muro de concreto armado', unidad: 'm²', estado: 'propuesto', provisional: true };
const FICHA = {
  clave: 'MUR-CONCRETO', nombre: 'Muro de concreto armado', se_mide_por: 'metro lineal de trazo × altura × espesor', categoria: { clave: 'muros_concreto', nombre: 'Muros de concreto' },
  subcategoria: { clave: 'armados', nombre: 'Concreto armado' }, concepto_de_concreto: CONCRETO, concepto_de_acero_y_cimbra: ACERO, parametros_por_defecto: PARAMETROS,
  varillas: [{ numero: 3, clave: 'ACR-00001', descripcion: 'VARILLA 3/8' }, { numero: 4, clave: 'ACR-00002', descripcion: 'VARILLA 1/2' }],
  concreto: { clave: 'MEZ-01020', descripcion: "CONCRETO H.O. F'C=150", unidad: 'm³' }, cimbra: { clave: 'MAD-00001', descripcion: 'CIMBRA 3 MTS', unidad: 'm²' }, desperdicio_concreto: 0.05,
  pendientes: [{ clave: 'M1', texto: 'El material del usuario no da el espesor: 12 cm por omisión.' }],
};
const CALCULO_SUELTO = {
  clave: 'MUR-CONCRETO', parametros: PARAMETROS, longitud_m: 4, altura_minima_m: 3, altura_maxima_m: 3, area_bruta_m2: 12, vanos_m2: 2, area_neta_m2: 10, volumen_m3: 1.2, cimbra_m2: 20,
  tramos: [], acero: { parrillas: 1, varillas: [], metros: 250, kg: 140, cruces: 80, alambre_kg: 0.66 },
  insumos: [{ parte: 'concreto', clave: 'MEZ-01020', descripcion: "CONCRETO H.O. F'C=150", unidad: 'm³', cantidad: 1.26, nota: '1.200 m³ más 5 % de desperdicio.' }],
  conceptos: [
    { parte: 'concreto', elemento_clave: 'MUR-CONCRETO', ref: null, concepto: CONCRETO, toma: ['largo', 'altura', 'espesor'], cantidad: 1.2, unidad: 'm³', nota: 'n', propuesta: null },
    { parte: 'acero_y_cimbra', elemento_clave: 'MUR-CONCRETO', ref: null, concepto: ACERO, toma: ['largo', 'altura'], cantidad: 10, unidad: 'm²', nota: 'n', propuesta: null },
  ],
  por_espacio: [], no_incluye: [{ clave: 'arranque', texto: 'El arranque se mide aparte.' }], mano_de_obra: { estado: 'sin_mano_de_obra', nota: 'Sin mano de obra con importe ni precios.' },
  advertencias: ['Aviso del muro.'], pendientes: [],
};
const PROPUESTA = (clave: string, estado = 'pendiente') => ({
  id: `p-${clave}`, elemento_clave: 'MUR-CONCRETO', concepto_clave: clave, clase: 'concepto_nuevo', estado, version: estado === 'autorizada' ? 1 : null, resumen: 'r', motivos: [], cambios: [],
  destajo_por_definir: null, propuso_nombre: 'Costos', propuso_rol: 'costos',
});

beforeEach(() => {
  for (const f of [m.calcular, m.proponer, m.proponerZona, m.cambiar, m.quitar, m.autorizar, m.rechazar]) f.mockReset();
  m.calcular.mockResolvedValue(CALCULO_SUELTO);
  m.proponer.mockResolvedValue({ creadas: ['a', 'b'], omitidas: [] });
  m.proponerZona.mockResolvedValue({ creadas: ['a', 'b'], omitidas: [] });
  m.cambiar.mockResolvedValue({});
  m.quitar.mockResolvedValue(undefined);
  m.definicion.current = FICHA;
  m.propuestas.current = [];
  m.biblioteca.current = [
    { clave: 'muros_concreto', nombre: 'Muros de concreto', subcategorias: [{ clave: 'armados', nombre: 'Concreto armado', elementos: [{ clave: 'MUR-CONCRETO', nombre: 'Muro de concreto armado', tipo: 'concreto_armado_muro' }] }] },
  ];
});

describe('TarjetaMuroConcreto', () => {
  it('calcula con las medidas y la parrilla que se mandan y pinta los dos conceptos propuestos, el acero y la cimbra', async () => {
    render(<TarjetaMuroConcreto clave="MUR-CONCRETO" rol="costos" />);
    await waitFor(() => expect(m.calcular).toHaveBeenCalledWith({ clave: 'MUR-CONCRETO', data: { tramos: [{ longitud_m: 4, altura_m: 3, vanos_m2: 0 }] } }));
    expect(await screen.findByTestId('muro-de-concreto-area')).toHaveTextContent('12.00 m² brutos − 2.00 m² de vanos = 10.00 m² netos');
    expect(screen.getByTestId('muro-de-concreto-volumen')).toHaveTextContent('Concreto 1.200 m³ (12.0 cm de espesor)');
    expect(screen.getByTestId('muro-de-concreto-acero')).toHaveTextContent('Una parrilla');
    const filas = document.querySelectorAll('[data-conceptos-del-muro-de-concreto] [data-concepto]');
    expect([...filas].map((f) => f.getAttribute('data-concepto'))).toEqual(['EJ-850', 'EJ-851']);
    expect(filas[1]).toHaveTextContent('10.000 m²');
    expect(screen.getByTestId('muro-de-concreto-sin-mano-de-obra')).toHaveTextContent('Sin mano de obra');
    expect(screen.getByText('Aviso del muro.')).toBeInTheDocument();
    expect(screen.getByText('M1')).toBeInTheDocument();
    // Cambiar el espesor y la parrilla manda el cálculo con esos valores.
    fireEvent.change(screen.getByLabelText('Espesor del muro en centímetros'), { target: { value: '20' } });
    fireEvent.change(screen.getByLabelText('Parrillas del muro'), { target: { value: '2' } });
    fireEvent.change(screen.getByLabelText('Varilla vertical del muro'), { target: { value: '4' } });
    fireEvent.change(screen.getByLabelText('Separación de las varillas horizontales en centímetros'), { target: { value: '15' } });
    await waitFor(() =>
      expect(m.calcular).toHaveBeenLastCalledWith({
        clave: 'MUR-CONCRETO',
        data: { tramos: [{ longitud_m: 4, altura_m: 3, vanos_m2: 0 }], espesor_cm: 20, parrillas: 2, varilla_vertical: 4, separacion_horizontal_cm: 15 },
      }),
    );
  });

  it('un valor que no es un número no manda el cálculo y un error del servidor se muestra', async () => {
    render(<TarjetaMuroConcreto clave="MUR-CONCRETO" rol="costos" />);
    await waitFor(() => expect(m.calcular).toHaveBeenCalledTimes(1));
    fireEvent.change(screen.getByLabelText('Largo del muro en metros'), { target: { value: 'largo' } });
    await new Promise((r) => setTimeout(r, 400));
    expect(m.calcular).toHaveBeenCalledTimes(1);
    m.calcular.mockRejectedValue(new Error('Los vanos cubren todo el muro: no queda área que colar.'));
    fireEvent.change(screen.getByLabelText('Largo del muro en metros'), { target: { value: '2' } });
    expect(await screen.findByRole('alert')).toHaveTextContent('Los vanos cubren todo el muro');
  });

  it('Costos propone los dos conceptos sin poder autorizar; Control de obra lo ve pendiente en su bandeja', async () => {
    m.propuestas.current = [PROPUESTA('EJ-850')];
    const { rerender } = render(<TarjetaMuroConcreto clave="MUR-CONCRETO" rol="costos" />);
    const concreto = document.querySelector('[data-concepto-propuesto="EJ-850"]');
    expect(concreto).toHaveAttribute('data-estado-propuesta', 'pendiente');
    expect(document.querySelector('[data-concepto-propuesto="EJ-851"]')).toHaveAttribute('data-estado-propuesta', 'sin_proponer');
    expect(screen.queryByRole('button', { name: 'Autorizar' })).not.toBeInTheDocument();
    fireEvent.click(screen.getAllByRole('button', { name: 'Proponer los conceptos del muro de concreto' })[0]!);
    await waitFor(() => expect(m.proponer).toHaveBeenCalledWith({ clave: 'MUR-CONCRETO' }));
    rerender(<TarjetaMuroConcreto clave="MUR-CONCRETO" rol="control_obra" />);
    expect(screen.queryByRole('button', { name: 'Autorizar' })).not.toBeInTheDocument();
    expect(screen.getAllByText(/Pendiente en la bandeja de autorización de Control de obra/).length).toBeGreaterThan(0);
  });

  it('la biblioteca abre la tarjeta del muro de concreto', () => {
    render(<PantallaDeElementos clave="MUR-CONCRETO" rol="control_obra" />);
    expect(screen.getByLabelText('MUR-CONCRETO Muro de concreto armado')).toBeInTheDocument();
  });
});

const ZONA = { id: 'z1', plano_id: 'p1', nombre: 'Planta baja', nivel: null, cota_piso_m: '0.000', losas: [] } as never;
const ESPACIOS = [{ id: 'esp1', nombre: 'Muro norte' }, { id: 'esp2', nombre: 'Muro sur' }] as never;

const MURO = (extra: Record<string, unknown> = {}, calculo: Record<string, unknown> | null = {}) => ({
  id: 'm1', trazo_id: 'l1', espacio_id: null, origen_de_altura: [{ desde_m: 0, hasta_m: 4, origen_de_altura: 'trazo' }], error: null,
  calculo: calculo === null ? null : { ...CALCULO_SUELTO, conceptos: CALCULO_SUELTO.conceptos.map((c) => ({ ...c, propuesta: null })), ...calculo },
  ...extra,
});

const CALCULO_ZONA = (extra: Record<string, unknown> = {}) => ({
  zona: { id: 'z1', plano_id: 'p1', nombre: 'Planta baja', nivel: null, cota_piso_m: 0 },
  escala_definida: true,
  muros: [MURO()],
  totales: {
    longitud_m: 4, area_neta_m2: 10, volumen_m3: 1.2,
    conceptos: [{ concepto: CONCRETO, unidad: 'm³', cantidad: 1.2, propuesta: null }, { concepto: ACERO, unidad: 'm²', cantidad: 10, propuesta: null }],
  },
  por_espacio: [
    {
      espacio_id: 'esp1', espacio_nombre: 'Muro norte',
      conceptos: [
        {
          parte: 'concreto', elemento_clave: 'MUR-CONCRETO', ref: null, concepto: CONCRETO, toma: [], cantidad: 1.2, unidad: 'm³', nota: '',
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
  render(<MurosDeConcretoDeLaZona zona={ZONA} puedeEditar={puedeEditar} puedeProponer={puedeProponer} espacios={ESPACIOS} onCambio={onCambio} onError={onError} />);
  fireEvent.click(screen.getByRole('button', { name: 'Muros de concreto de Planta baja' }));
  return { onCambio, onError };
}

describe('MurosDeConcretoDeLaZona', () => {
  beforeEach(() => {
    m.calculo.current = CALCULO_ZONA();
  });

  it('está cerrado hasta que se abre y pinta el largo, la altura con su origen, el área neta, lo que paga cada espacio y su estado de partida', () => {
    render(<MurosDeConcretoDeLaZona zona={ZONA} puedeEditar onCambio={vi.fn()} onError={vi.fn()} />);
    expect(screen.queryByTestId('cuerpo-de-los-muros-de-concreto')).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Muros de concreto de Planta baja' }));
    const resumen = screen.getByTestId('muro-de-concreto-de-la-zona-resumen');
    expect(resumen).toHaveTextContent('4.00 m de largo × 3.00 m de alto (del trazo)');
    expect(resumen).toHaveTextContent('10.00 m² netos · 1.200 m³ de concreto');
    expect(screen.getByTestId('muros-de-concreto-resumen')).toHaveTextContent('EJ-850 1.200 m³ · EJ-851 10.000 m²');
    const tomas = screen.getByRole('table', { name: 'Lo que paga el muro de concreto de cada espacio' });
    expect(tomas.querySelector('[data-espacio="Muro norte"]')).toHaveAttribute('data-estado-de-partida', 'propuesto');
    expect(screen.getByText('Aviso del muro.')).toBeInTheDocument();
  });

  it('guarda el espesor y la parrilla, asigna el espacio y quita el muro', async () => {
    const { onCambio } = pintar(true);
    fireEvent.change(screen.getByLabelText('Espesor del muro de concreto 1'), { target: { value: '20' } });
    fireEvent.change(screen.getByLabelText('Parrillas del muro de concreto 1'), { target: { value: '2' } });
    fireEvent.change(screen.getByLabelText('Varilla vertical del muro de concreto 1'), { target: { value: '4' } });
    fireEvent.change(screen.getByLabelText('Separación vertical del muro de concreto 1'), { target: { value: '25' } });
    fireEvent.click(screen.getByRole('button', { name: 'Guardar el muro de concreto 1' }));
    await waitFor(() =>
      expect(m.cambiar).toHaveBeenCalledWith({
        muroId: 'm1',
        data: { trazo_id: 'l1', espesor_cm: 20, parrillas: 2, varilla_vertical: 4, separacion_vertical_cm: 25, varilla_horizontal: 3, separacion_horizontal_cm: 20 },
      }),
    );
    await waitFor(() => expect(onCambio).toHaveBeenCalled());
    fireEvent.change(screen.getByLabelText('Espacio del muro de concreto 1'), { target: { value: 'esp2' } });
    await waitFor(() => expect(m.cambiar).toHaveBeenLastCalledWith({ muroId: 'm1', data: expect.objectContaining({ espacio_id: 'esp2' }) }));
    fireEvent.click(screen.getByRole('button', { name: 'Quitar el muro de concreto 1' }));
    await waitFor(() => expect(m.quitar).toHaveBeenCalledWith({ muroId: 'm1' }));
  });

  it('un espesor fuera de rango no se manda y un error del servidor se avisa', async () => {
    const { onError } = pintar(true);
    fireEvent.change(screen.getByLabelText('Espesor del muro de concreto 1'), { target: { value: '3' } });
    fireEvent.click(screen.getByRole('button', { name: 'Guardar el muro de concreto 1' }));
    await waitFor(() => expect(onError).toHaveBeenCalledWith(expect.stringContaining('espesor va de 8 a 100')));
    expect(m.cambiar).not.toHaveBeenCalled();
    fireEvent.change(screen.getByLabelText('Espesor del muro de concreto 1'), { target: { value: '12' } });
    m.cambiar.mockRejectedValue(new Error('Esa línea ya mide otro muro de concreto: se contaría dos veces.'));
    fireEvent.click(screen.getByRole('button', { name: 'Guardar el muro de concreto 1' }));
    await waitFor(() => expect(onError).toHaveBeenCalledWith(expect.stringContaining('ya mide otro')));
  });

  it('propone los dos conceptos si nadie los ha propuesto; quien solo lee no edita ni propone', async () => {
    const { onCambio } = pintar(true);
    fireEvent.click(screen.getByRole('button', { name: 'Proponer los conceptos del muro de concreto' }));
    await waitFor(() => expect(m.proponerZona).toHaveBeenCalledWith({ zonaId: 'z1' }));
    await waitFor(() => expect(onCambio).toHaveBeenCalledWith(expect.stringContaining('EJ-850 y EJ-851')));
  });

  it('quien solo lee no ve los botones y los campos están desactivados', () => {
    pintar(false, false);
    expect(screen.getByLabelText('Espesor del muro de concreto 1')).toBeDisabled();
    expect(screen.queryByRole('button', { name: 'Quitar el muro de concreto 1' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Proponer los conceptos del muro de concreto' })).not.toBeInTheDocument();
  });

  it('un muro con un dato que no vale muestra su motivo y se puede quitar; una zona sin muros lo dice', async () => {
    m.calculo.current = CALCULO_ZONA({
      muros: [MURO({ error: 'Los vanos cubren todo el muro: no queda área que colar.' }, null)],
      advertencias: ['Un muro de concreto no se puede calcular: los vanos cubren todo el muro.'],
    });
    pintar(true);
    expect(screen.getByTestId('muro-de-concreto-error')).toHaveTextContent('Los vanos cubren todo el muro');
    fireEvent.click(screen.getByRole('button', { name: 'Quitar el muro de concreto 1' }));
    await waitFor(() => expect(m.quitar).toHaveBeenCalledWith({ muroId: 'm1' }));
  });

  it('una zona sin muros de concreto lo dice', () => {
    m.calculo.current = CALCULO_ZONA({ muros: [], por_espacio: [], totales: { longitud_m: 0, area_neta_m2: 0, volumen_m3: 0, conceptos: [] } });
    pintar(true);
    expect(screen.getByText(/La zona no tiene muros de concreto/)).toBeInTheDocument();
  });
});
