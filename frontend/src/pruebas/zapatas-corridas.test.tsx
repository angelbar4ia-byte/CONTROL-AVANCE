/**
 * La zapata corrida (ZAP-CORRIDA): la tarjeta de la biblioteca y el panel de la zona solo pintan lo que responde el servidor. Un concepto nuevo propuesto (EJ-860, por metro) con la
 * excavación y el relleno incluidos; Control de obra edita (sección, cotas, zanja, acero, espacio) y los demás roles solo leen.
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

vi.mock('@/api/generado/zapatas-corridas/zapatas-corridas', () => ({
  useDefinicionDeLaZapataCorridaApiV1BibliotecaDeElementosZapataCorridaClaveGet: () => ({ data: m.definicion.current, isLoading: false }),
  useCalcularLaZapataCorridaApiV1BibliotecaDeElementosZapataCorridaClaveCalcularPost: () => ({ mutateAsync: m.calcular }),
  usePropuestasDeLaZapataCorridaApiV1BibliotecaDeElementosZapataCorridaClavePropuestasGet: () => ({ data: m.propuestas.current }),
  useProponerConceptoDeLaZapataCorridaApiV1BibliotecaDeElementosZapataCorridaClavePropuestasConceptoPost: () => ({ mutateAsync: m.proponer, isPending: false }),
  useCalculoDeLasZapatasCorridasApiV1ZonasDeLosaZonaIdZapatasCorridasCalculoGet: () => ({ data: m.calculo.current, isLoading: false, isError: false }),
  useProponerConceptosDeLasZapatasCorridasApiV1ZonasDeLosaZonaIdZapatasCorridasProponerConceptosPost: () => ({ mutateAsync: m.proponerZona, isPending: false }),
  useCambiarZapataCorridaApiV1ZapatasCorridasDeZonaZapataIdPut: () => ({ mutateAsync: m.cambiar, isPending: false }),
  useQuitarZapataCorridaApiV1ZapatasCorridasDeZonaZapataIdDelete: () => ({ mutateAsync: m.quitar, isPending: false }),
}));
vi.mock('@/api/generado/biblioteca-de-elementos/biblioteca-de-elementos', () => ({
  useBibliotecaDeElementosApiV1BibliotecaDeElementosGet: () => ({ data: m.biblioteca.current }),
  useAutorizarPropuestaApiV1PropuestasDeEstructuraPropuestaIdAutorizarPost: () => ({ mutateAsync: m.autorizar }),
  useRechazarPropuestaApiV1PropuestasDeEstructuraPropuestaIdRechazarPost: () => ({ mutateAsync: m.rechazar }),
}));
vi.mock('@/app/queryClient', () => ({ queryClient: { invalidateQueries: vi.fn() } }));

import { ZapatasCorridasDeLaZona } from '@/cuantificador/ZapatasCorridasDeLaZona';
import { PantallaDeElementos } from '@/cuantificador/elementos/PantallaDeElementos';
import { TarjetaZapataCorrida } from '@/cuantificador/elementos/TarjetaZapataCorrida';

const PARAMETROS = {
  ancho_cm: 60, peralte_cm: 20, holgura_zanja_cm: 20, ancho_de_lo_que_desplanta_cm: 0, varilla_transversal: 3, separacion_transversal_cm: 15,
  varilla_longitudinal: 3, separacion_longitudinal_cm: 15, recubrimiento_cm: 5,
};
const CONCEPTO = { clave: 'EJ-860', descripcion: 'Zapata corrida de concreto armado, por m', unidad: 'm', estado: 'propuesto', provisional: true };
const FICHA = {
  clave: 'ZAP-CORRIDA', nombre: 'Zapata corrida de concreto armado', se_mide_por: 'metro lineal de trazo', categoria: { clave: 'zapatas', nombre: 'Zapatas' },
  subcategoria: { clave: 'corridas', nombre: 'Zapatas corridas' }, concepto: CONCEPTO, parametros_por_defecto: PARAMETROS,
  varillas: [{ numero: 3, clave: 'ACR-00001', descripcion: 'VARILLA 3/8' }, { numero: 4, clave: 'ACR-00002', descripcion: 'VARILLA 1/2' }],
  concreto: { clave: 'MEZ-01020', descripcion: "CONCRETO H.O. F'C=150", unidad: 'm³' }, cimbra: { clave: 'MAD-00001', descripcion: 'CIMBRA 3 MTS', unidad: 'm²' }, desperdicio_concreto: 0.05,
  formulas: ['Concreto = ancho × peralte × largo.'], pendientes: [{ clave: 'Z1', texto: 'Sin ancho ni peralte del usuario: 60 × 20 por omisión.' }],
};
const CALCULO_SUELTO = {
  clave: 'ZAP-CORRIDA', parametros: PARAMETROS, cotas: { desplante_m: -0.8, terreno_m: 0, lomo_m: -0.6, profundidad_m: 0.8 }, longitud_m: 10,
  seccion: { ancho_m: 0.6, peralte_m: 0.2, area_m2: 0.12, ancho_de_la_zanja_m: 0.8 },
  volumenes: { concreto_m3: 1.2, excavacion_m3: 6.4, relleno_m3: 5.2, sobre_la_zapata_m3: 0, cimbra_m2: 4 },
  acero: { transversales: 67, longitudinales: 4, varillas: [], metros: 87, kg: 60, cruces: 268, alambre_kg: 2.2 },
  insumos: [{ parte: 'concreto', clave: 'MEZ-01020', descripcion: "CONCRETO H.O. F'C=150", unidad: 'm³', cantidad: 1.26, nota: '1.200 m³ más 5 % de desperdicio.' }],
  conceptos: [{ parte: 'zapata', elemento_clave: 'ZAP-CORRIDA', ref: null, concepto: CONCEPTO, toma: ['longitud', 'ancho'], cantidad: 10, unidad: 'm', nota: 'Incluye la excavación y el relleno.', propuesta: null }],
  por_espacio: [], no_incluye: [{ clave: 'dado', texto: 'El dado se mide aparte.' }], mano_de_obra: { estado: 'sin_mano_de_obra', nota: 'Sin mano de obra con importe ni precios.' },
  advertencias: ['Aviso de la zapata.'], pendientes: [],
};
const PROPUESTA = (estado = 'pendiente') => ({
  id: 'p1', elemento_clave: 'ZAP-CORRIDA', concepto_clave: 'EJ-860', clase: 'concepto_nuevo', estado, version: estado === 'autorizada' ? 1 : null, resumen: 'r', motivos: [], cambios: [],
  destajo_por_definir: null, propuso_nombre: 'Costos', propuso_rol: 'costos',
});

beforeEach(() => {
  for (const f of [m.calcular, m.proponer, m.proponerZona, m.cambiar, m.quitar, m.autorizar, m.rechazar]) f.mockReset();
  m.calcular.mockResolvedValue(CALCULO_SUELTO);
  m.proponer.mockResolvedValue({ creadas: ['a'], omitidas: [] });
  m.proponerZona.mockResolvedValue({ creadas: ['a'], omitidas: [] });
  m.cambiar.mockResolvedValue({});
  m.quitar.mockResolvedValue(undefined);
  m.definicion.current = FICHA;
  m.propuestas.current = [];
  m.biblioteca.current = [
    { clave: 'zapatas', nombre: 'Zapatas', subcategorias: [{ clave: 'corridas', nombre: 'Zapatas corridas', elementos: [{ clave: 'ZAP-CORRIDA', nombre: 'Zapata corrida de concreto armado', tipo: 'zapata_corrida' }] }] },
  ];
});

describe('TarjetaZapataCorrida', () => {
  it('calcula con las medidas y cotas que se mandan y pinta el concepto propuesto, la excavación y el relleno incluidos', async () => {
    render(<TarjetaZapataCorrida clave="ZAP-CORRIDA" rol="costos" />);
    await waitFor(() => expect(m.calcular).toHaveBeenCalledWith({ clave: 'ZAP-CORRIDA', data: { longitud_m: 10, cota_desplante_m: -0.8, cota_terreno_m: 0 } }));
    expect(await screen.findByTestId('zapata-seccion')).toHaveTextContent('Sección 60 × 20 cm · desplante -0.80 m · zanja de 80 cm de ancho y 0.80 m de profundidad');
    expect(screen.getByTestId('zapata-volumenes')).toHaveTextContent('Concreto 1.200 m³ · cimbra 4.00 m² · excavación 6.400 m³ · relleno 5.200 m³');
    expect(screen.getByTestId('zapata-acero')).toHaveTextContent('67 varillas transversales y 4 longitudinales');
    const filas = document.querySelectorAll('[data-conceptos-de-la-zapata-corrida] [data-concepto]');
    expect([...filas].map((f) => f.getAttribute('data-concepto'))).toEqual(['EJ-860']);
    expect(filas[0]).toHaveTextContent('10.000 m');
    expect(screen.getByTestId('zapata-sin-mano-de-obra')).toHaveTextContent('Sin mano de obra');
    expect(screen.getByText('Aviso de la zapata.')).toBeInTheDocument();
    expect(screen.getByText('Concreto = ancho × peralte × largo.')).toBeInTheDocument();
    expect(screen.getByText('Z1')).toBeInTheDocument();
    // Cambiar la sección, la zanja y el acero manda el cálculo con esos valores.
    fireEvent.change(screen.getByLabelText('Ancho de la zapata en centímetros'), { target: { value: '80' } });
    fireEvent.change(screen.getByLabelText('Peralte de la zapata en centímetros'), { target: { value: '25' } });
    fireEvent.change(screen.getByLabelText('Holgura de la zanja en centímetros'), { target: { value: '40' } });
    fireEvent.change(screen.getByLabelText('Varilla transversal de la zapata'), { target: { value: '4' } });
    fireEvent.change(screen.getByLabelText('Cota de desplante de la zapata en metros'), { target: { value: '-1.2' } });
    await waitFor(() =>
      expect(m.calcular).toHaveBeenLastCalledWith({
        clave: 'ZAP-CORRIDA',
        data: { longitud_m: 10, cota_desplante_m: -1.2, cota_terreno_m: 0, ancho_cm: 80, peralte_cm: 25, holgura_zanja_cm: 40, varilla_transversal: 4 },
      }),
    );
  });

  it('un valor que no es un número no manda el cálculo y un error del servidor se muestra', async () => {
    render(<TarjetaZapataCorrida clave="ZAP-CORRIDA" rol="costos" />);
    await waitFor(() => expect(m.calcular).toHaveBeenCalledTimes(1));
    fireEvent.change(screen.getByLabelText('Largo de la zapata en metros'), { target: { value: 'largo' } });
    await new Promise((r) => setTimeout(r, 400));
    expect(m.calcular).toHaveBeenCalledTimes(1);
    m.calcular.mockRejectedValue(new Error('El terreno debe estar por encima del desplante: la zanja tiene profundidad.'));
    fireEvent.change(screen.getByLabelText('Largo de la zapata en metros'), { target: { value: '2' } });
    expect(await screen.findByRole('alert')).toHaveTextContent('El terreno debe estar por encima del desplante');
  });

  it('Costos propone el concepto sin poder autorizar; Control de obra lo ve pendiente en su bandeja', async () => {
    const { rerender } = render(<TarjetaZapataCorrida clave="ZAP-CORRIDA" rol="costos" />);
    expect(document.querySelector('[data-concepto-propuesto="EJ-860"]')).toHaveAttribute('data-estado-propuesta', 'sin_proponer');
    fireEvent.click(screen.getByRole('button', { name: 'Proponer el concepto de la zapata corrida' }));
    await waitFor(() => expect(m.proponer).toHaveBeenCalledWith({ clave: 'ZAP-CORRIDA' }));
    m.propuestas.current = [PROPUESTA()];
    rerender(<TarjetaZapataCorrida clave="ZAP-CORRIDA" rol="costos" />);
    expect(document.querySelector('[data-concepto-propuesto="EJ-860"]')).toHaveAttribute('data-estado-propuesta', 'pendiente');
    expect(screen.queryByRole('button', { name: 'Autorizar' })).not.toBeInTheDocument();
    rerender(<TarjetaZapataCorrida clave="ZAP-CORRIDA" rol="control_obra" />);
    // Autorizar es de la bandeja de Control de obra (flujo único): la tarjeta solo dice que está pendiente.
    expect(screen.queryByRole('button', { name: 'Autorizar' })).not.toBeInTheDocument();
    expect(screen.getByText(/Pendiente en la bandeja de autorización de Control de obra/)).toBeInTheDocument();
  });

  it('la biblioteca abre la tarjeta de la zapata corrida', () => {
    render(<PantallaDeElementos clave="ZAP-CORRIDA" rol="control_obra" />);
    expect(screen.getByLabelText('ZAP-CORRIDA Zapata corrida de concreto armado')).toBeInTheDocument();
  });
});

const ZONA = { id: 'z1', plano_id: 'p1', nombre: 'Cimentación', nivel: null, cota_piso_m: '0.000', losas: [] } as never;
const ESPACIOS = [{ id: 'esp1', nombre: 'Zapata norte' }, { id: 'esp2', nombre: 'Zapata sur' }] as never;
const PUNTOS = [{ trazo_id: 'pn1', cota_m: '-0.600', rotulo: 'Desplante ZC-1' }];

const ZAPATA = (extra: Record<string, unknown> = {}, calculo: Record<string, unknown> | null = {}) => ({
  id: 'c1', trazo_id: 'l1', punto_nivel_id: null, espacio_id: null, origen_de_cotas: { desplante: 'explicita', terreno: 'piso_de_la_zona' }, longitud_m: 10, error: null,
  calculo: calculo === null ? null : { ...CALCULO_SUELTO, ...calculo },
  ...extra,
});

const CALCULO_ZONA = (extra: Record<string, unknown> = {}) => ({
  zona: { id: 'z1', plano_id: 'p1', nombre: 'Cimentación', nivel: null, cota_piso_m: 0 },
  escala_definida: true,
  zapatas: [ZAPATA()],
  totales: { longitud_m: 10, concreto_m3: 1.2, excavacion_m3: 6.4, relleno_m3: 5.2, cimbra_m2: 4, conceptos: [{ concepto: CONCEPTO, unidad: 'm', cantidad: 10, propuesta: null }] },
  por_espacio: [
    {
      espacio_id: 'esp1', espacio_nombre: 'Zapata norte',
      conceptos: [
        {
          parte: 'zapata', elemento_clave: 'ZAP-CORRIDA', ref: null, concepto: CONCEPTO, toma: [], cantidad: 10, unidad: 'm', nota: '',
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
  render(<ZapatasCorridasDeLaZona zona={ZONA} puntos={PUNTOS} puedeEditar={puedeEditar} puedeProponer={puedeProponer} espacios={ESPACIOS} onCambio={onCambio} onError={onError} />);
  fireEvent.click(screen.getByRole('button', { name: 'Zapatas corridas de Cimentación' }));
  return { onCambio, onError };
}

describe('ZapatasCorridasDeLaZona', () => {
  beforeEach(() => {
    m.calculo.current = CALCULO_ZONA();
  });

  it('está cerrado hasta que se abre y pinta cotas, zanja, volúmenes y lo que paga cada espacio en su partida', () => {
    render(<ZapatasCorridasDeLaZona zona={ZONA} puedeEditar onCambio={vi.fn()} onError={vi.fn()} />);
    expect(screen.queryByTestId('cuerpo-de-las-zapatas-corridas')).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Zapatas corridas de Cimentación' }));
    const resumen = screen.getByTestId('zapata-corrida-de-la-zona-resumen');
    expect(resumen).toHaveTextContent('Desplante -0.80 m (tecleada) · terreno 0.00 m (del piso de la zona)');
    expect(resumen).toHaveTextContent('zanja de 80 cm por 0.80 m · sección 60 × 20 cm');
    expect(resumen).toHaveTextContent('1.200 m³ de concreto · 6.400 m³ de excavación · 5.200 m³ de relleno');
    expect(screen.getByTestId('zapatas-corridas-resumen')).toHaveTextContent('EJ-860 10.00 m');
    const tomas = screen.getByRole('table', { name: 'Lo que paga la zapata corrida de cada espacio' });
    expect(tomas.querySelector('[data-espacio="Zapata norte"]')).toHaveAttribute('data-estado-de-partida', 'propuesto');
    expect(screen.getByText('Aviso de la zapata.')).toBeInTheDocument();
  });

  it('guarda la sección, las cotas y el acero, usa el punto de nivel, asigna el espacio y quita la zapata', async () => {
    const { onCambio } = pintar(true);
    fireEvent.change(screen.getByLabelText('Cota de desplante de la zapata corrida 1'), { target: { value: '-1.5' } });
    fireEvent.change(screen.getByLabelText('Cota del terreno de la zapata corrida 1'), { target: { value: '0.2' } });
    fireEvent.change(screen.getByLabelText('Ancho de la zapata corrida 1'), { target: { value: '80' } });
    fireEvent.change(screen.getByLabelText('Peralte de la zapata corrida 1'), { target: { value: '25' } });
    fireEvent.change(screen.getByLabelText('Holgura de la zanja de la zapata corrida 1'), { target: { value: '40' } });
    fireEvent.change(screen.getByLabelText('Varilla transversal de la zapata corrida 1'), { target: { value: '4' } });
    fireEvent.click(screen.getByRole('button', { name: 'Guardar la zapata corrida 1' }));
    await waitFor(() =>
      expect(m.cambiar).toHaveBeenCalledWith({
        zapataId: 'c1',
        data: {
          trazo_id: 'l1', cota_desplante_m: -1.5, cota_terreno_m: 0.2, ancho_cm: 80, peralte_cm: 25, holgura_zanja_cm: 40, ancho_de_lo_que_desplanta_cm: 0, varilla_transversal: 4,
          separacion_transversal_cm: 15, varilla_longitudinal: 3, separacion_longitudinal_cm: 15, recubrimiento_cm: 5,
        },
      }),
    );
    await waitFor(() => expect(onCambio).toHaveBeenCalled());
    fireEvent.change(screen.getByLabelText('Cota de desplante de la zapata corrida 1'), { target: { value: '' } });
    fireEvent.change(screen.getByLabelText('Punto de nivel de la zapata corrida 1'), { target: { value: 'pn1' } });
    fireEvent.change(screen.getByLabelText('Espacio de la zapata corrida 1'), { target: { value: 'esp2' } });
    await waitFor(() => expect(m.cambiar).toHaveBeenLastCalledWith({ zapataId: 'c1', data: expect.objectContaining({ punto_nivel_id: 'pn1', espacio_id: 'esp2' }) }));
    fireEvent.click(screen.getByRole('button', { name: 'Quitar la zapata corrida 1' }));
    await waitFor(() => expect(m.quitar).toHaveBeenCalledWith({ zapataId: 'c1' }));
  });

  it('un valor fuera de rango no se manda y un error del servidor se avisa', async () => {
    const { onError } = pintar(true);
    fireEvent.change(screen.getByLabelText('Ancho de la zapata corrida 1'), { target: { value: '5' } });
    fireEvent.click(screen.getByRole('button', { name: 'Guardar la zapata corrida 1' }));
    await waitFor(() => expect(onError).toHaveBeenCalledWith(expect.stringContaining('Revisa los valores de la zapata')));
    expect(m.cambiar).not.toHaveBeenCalled();
    fireEvent.change(screen.getByLabelText('Ancho de la zapata corrida 1'), { target: { value: '60' } });
    fireEvent.change(screen.getByLabelText('Cota del terreno de la zapata corrida 1'), { target: { value: 'arriba' } });
    fireEvent.click(screen.getByRole('button', { name: 'Guardar la zapata corrida 1' }));
    await waitFor(() => expect(onError).toHaveBeenCalledTimes(2));
    fireEvent.change(screen.getByLabelText('Cota del terreno de la zapata corrida 1'), { target: { value: '' } });
    m.cambiar.mockRejectedValue(new Error('Esa línea ya mide un muro de cimentación: una línea mide un solo cimiento.'));
    fireEvent.click(screen.getByRole('button', { name: 'Guardar la zapata corrida 1' }));
    await waitFor(() => expect(onError).toHaveBeenCalledWith(expect.stringContaining('un solo cimiento')));
  });

  it('propone el concepto si nadie lo ha propuesto; quien solo lee no edita ni propone', async () => {
    const { onCambio } = pintar(true);
    fireEvent.click(screen.getByRole('button', { name: 'Proponer el concepto de la zapata corrida' }));
    await waitFor(() => expect(m.proponerZona).toHaveBeenCalledWith({ zonaId: 'z1' }));
    await waitFor(() => expect(onCambio).toHaveBeenCalledWith(expect.stringContaining('EJ-860')));
  });

  it('quien solo lee ve los campos desactivados y sin botones; con el desplante de un punto de nivel lo dice', () => {
    m.calculo.current = CALCULO_ZONA({ zapatas: [ZAPATA({ punto_nivel_id: 'pn1', origen_de_cotas: { desplante: 'punto_de_nivel', terreno: 'piso_de_la_zona' } })] });
    pintar(false, false);
    expect(screen.getByTestId('zapata-corrida-de-la-zona-resumen')).toHaveTextContent('(de un punto de nivel exterior)');
    expect(screen.getByLabelText('Ancho de la zapata corrida 1')).toBeDisabled();
    expect(screen.getByLabelText('Espacio de la zapata corrida 1')).toBeDisabled();
    expect(screen.queryByRole('button', { name: 'Quitar la zapata corrida 1' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Proponer el concepto de la zapata corrida' })).not.toBeInTheDocument();
  });

  it('una zapata con un dato que no vale muestra su motivo y se puede quitar; una zona sin zapatas lo dice', async () => {
    m.calculo.current = CALCULO_ZONA({
      zapatas: [ZAPATA({ error: 'El terreno debe estar por encima del desplante: la zanja tiene profundidad.' }, null)],
      advertencias: ['Una zapata corrida no se puede calcular: el terreno debe estar por encima del desplante.'],
    });
    pintar(true);
    expect(screen.getByTestId('zapata-corrida-error')).toHaveTextContent('por encima del desplante');
    fireEvent.click(screen.getByRole('button', { name: 'Quitar la zapata corrida 1' }));
    await waitFor(() => expect(m.quitar).toHaveBeenCalledWith({ zapataId: 'c1' }));
  });

  it('una zona sin zapatas corridas lo dice', () => {
    m.calculo.current = CALCULO_ZONA({ zapatas: [], por_espacio: [], totales: { longitud_m: 0, concreto_m3: 0, excavacion_m3: 0, relleno_m3: 0, cimbra_m2: 0, conceptos: [] } });
    pintar(true);
    expect(screen.getByText(/La zona no tiene zapatas corridas/)).toBeInTheDocument();
  });
});
