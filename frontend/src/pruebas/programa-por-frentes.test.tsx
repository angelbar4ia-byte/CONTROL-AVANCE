/**
 * El programa de la obra por frentes: cada grupo es un frente del catálogo, con sus actividades en
 * el orden de la obra, que es el que manda el servidor. El frente de una actividad sale de su etapa.
 */

import { fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import type {
  ActividadProgramadaRespuesta,
  FrenteDelProgramaRespuesta,
  FrenteRespuesta,
  ProgramaObraRespuesta,
  RutaCriticaRespuesta,
} from '@/api/generado/modelo';
import type { Rol } from '@/shell/navegacion';

const m = vi.hoisted(() => ({
  rol: 'control_obra' as Rol,
  frentes: vi.fn(),
  programa: vi.fn(),
  ruta: vi.fn(),
  descargar: vi.fn(),
}));
vi.mock('@/app/sesion', () => ({ useSesion: () => ({ sesion: { rol: m.rol } }) }));
vi.mock('@/api/generado/obras/obras', () => ({
  useListarObrasApiV1ObrasGet: () => ({ data: [{ id: 'o1', clave: 'CASA 01' }] }),
}));
vi.mock('@/api/generado/proyectos/proyectos', () => ({
  useListarFrentesApiV1FrentesGet: m.frentes,
}));
vi.mock('@/api/generado/programacion/programacion', async (original) => ({
  ...(await original<object>()),
  useObtenerProgramaDeObraApiV1ObrasObraIdProgramaGet: m.programa,
  useObtenerRutaCriticaApiV1ObrasObraIdRutaCriticaGet: m.ruta,
  useObtenerArbolDelProgramaApiV1ObrasObraIdProgramaArbolGet: () => ({}),
  useListarEdicionesDelProgramaApiV1ObrasObraIdProgramaEdicionesGet: () => ({ data: [] }),
}));
vi.mock('@/lib/csv', async (original) => ({
  ...(await original<object>()),
  descargarCsv: m.descargar,
}));

import { valorDeBitacora } from '@/programacion/BitacoraDelPrograma';
import { agruparPorFrente, construirFilas, type FilaGantt } from '@/programacion/filas';
import {
  cambiosDeProgramacion,
  formularioDeFila,
  opcionesDeFrente,
} from '@/programacion/formulario';
import Programacion from '@/programacion/Programacion';

const FRENTES: readonly FrenteRespuesta[] = [
  { id: 'f-hid', clave: 'HID', nombre: 'Hidráulica', orden: 5 },
  { id: 'f-alb', clave: 'ALB', nombre: 'Albañilería', orden: 5 },
  { id: 'f-est', clave: 'EST', nombre: 'Estructura', orden: 3 },
  { id: 'f-old', clave: 'OLD', nombre: 'Obra vieja', orden: 9, estatus: 'inactivo' },
];

const CIM = 'CIMENTACIÓN';
const PB = 'PLANTA BAJA';
const PA = 'PLANTA ALTA';

/** Como llega del servidor: en el orden de la obra, con los frentes intercalados. */
const ACTIVIDADES: readonly (readonly [string, string | null, string | null, string | null])[] = [
  ['Cimbra de zapatas', 'f-est', CIM, 'Estructura'],
  ['Tubería enterrada', 'f-hid', CIM, 'Hidráulica'],
  ['Castillos', 'f-est', PB, 'Estructura'],
  ['Losa', 'f-est', PB, 'Estructura'],
  ['Muro de block', 'f-alb', PB, 'Albañilería'],
  ['Castillos', 'f-est', PA, 'Estructura'],
  ['Pintura vieja', 'f-old', PA, 'Pintura'],
  ['Limpieza', null, null, null],
  ['Salidas de agua', 'f-hid', PA, 'Hidráulica'],
  ['Anclas del vecino', 'f-est', null, null],
];

const PROGRAMA = {
  versiones: [],
  actividades: ACTIVIDADES.map(
    ([descripcion, frente, nivel, etapa], i): ActividadProgramadaRespuesta => ({
      id: `a${i}`,
      descripcion,
      frente_id: frente,
      frente_de_etapa_id: frente,
      etapa_id: null,
      etapa_descripcion: etapa,
      nivel_id: null,
      nivel_descripcion: nivel,
      duracion_dias: '2',
      inicio_dias: null,
      dependencias: [],
      tramos: [],
      fecha_inicio: '2026-03-02',
      fecha_termino: '2026-03-04',
      avance_pct: '0',
      estatus: 'pendiente',
      bloqueada: false,
      es_critica: false,
      holgura: '0',
      desfase: '0',
    }),
  ),
} as unknown as ProgramaObraRespuesta;
const RUTA = {
  actividades: [],
  fecha_corte: '2026-03-02',
  calendario: { dias_habiles: [1, 2, 3, 4, 5, 6] },
} as unknown as RutaCriticaRespuesta;

const EN_PANTALLA = [
  'EST · Estructura',
  'CIMENTACIÓN · Estructura',
  'Cimbra de zapatas',
  'PLANTA BAJA · Estructura',
  'Castillos',
  'Losa',
  'PLANTA ALTA · Estructura',
  'Castillos',
  'Sin etapa',
  'Anclas del vecino',
  'ALB · Albañilería',
  'PLANTA BAJA · Albañilería',
  'Muro de block',
  'HID · Hidráulica',
  'CIMENTACIÓN · Hidráulica',
  'Tubería enterrada',
  'PLANTA ALTA · Hidráulica',
  'Salidas de agua',
  'OLD · Obra vieja (dado de baja)',
  'PLANTA ALTA · Pintura',
  'Pintura vieja',
  // Sin nivel ni etapa no hay encabezado que poner.
  'Sin frente asignado',
  'Limpieza',
];

function abrir(rol: Rol = 'control_obra') {
  m.rol = rol;
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={['/programas']}>
        <Programacion />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}
const renglones = () =>
  [...document.querySelectorAll('.gantt__group, .gantt__label > span:first-child')].map(
    (nodo) => nodo.firstChild?.textContent,
  );

beforeEach(() => {
  m.descargar.mockReset();
  m.frentes.mockReturnValue({ data: FRENTES });
  m.programa.mockReturnValue({ data: PROGRAMA });
  m.ruta.mockReturnValue({ data: RUTA });
});

describe('el programa por frentes', () => {
  it('va frente por frente, como en el catálogo, y cada uno en el orden de la obra', () => {
    // Los castillos de cada planta no se confunden: van bajo el encabezado de su etapa.
    abrir();
    expect(renglones()).toEqual(EN_PANTALLA);
    // Se piden también los dados de baja: si no, el grupo no tendría nombre.
    expect(m.frentes.mock.lastCall?.[0]).toEqual({ incluir_inactivos: true });
  });

  it('el CSV sale en el orden de la pantalla', () => {
    abrir();
    fireEvent.click(screen.getByRole('button', { name: 'Exportar CSV' }));
    const [nombre, csv] = m.descargar.mock.lastCall as [string, string];
    expect(nombre).toBe('programa-CASA 01.csv');
    expect(
      csv
        .split('\r\n')
        .slice(1)
        .filter((linea) => linea !== '')
        .map((linea) => linea.split(',').slice(0, 3)),
    ).toEqual([
      ['Cimbra de zapatas', 'Estructura', CIM],
      ['Castillos', 'Estructura', PB],
      ['Losa', 'Estructura', PB],
      ['Castillos', 'Estructura', PA],
      ['Anclas del vecino', 'Estructura', ''],
      ['Muro de block', 'Albañilería', PB],
      ['Tubería enterrada', 'Hidráulica', CIM],
      ['Salidas de agua', 'Hidráulica', PA],
      ['Pintura vieja', 'Obra vieja', PA],
      ['Limpieza', '', ''],
    ]);
  });

  it('dice cuántas no tienen frente, y a Control de obra lo lleva a repartir las etapas', () => {
    abrir();
    expect(screen.getByRole('note').textContent).toContain('1 actividad(es) sin frente');
    expect(screen.getByRole('link', { name: 'Frentes de obra' }).getAttribute('href')).toBe('/frentes');
    // En el árbol no hay grupos por frente: ahí el aviso sobra.
    fireEvent.click(screen.getByLabelText('Ver como árbol WBS'));
    expect(screen.queryByRole('note')).toBeNull();
  });

  it('a quien no las reparte le dice quién lo hace, sin enlace', () => {
    abrir('super_intendente');
    expect(screen.getByRole('note').textContent).toContain('Control de obra dice cuáles');
    expect(screen.queryByRole('link', { name: 'Frentes de obra' })).toBeNull();
  });

  it('el Super intendente, que solo lee la ruta crítica, ve los mismos encabezados', () => {
    m.programa.mockReturnValue({});
    m.ruta.mockReturnValue({
      data: {
        ...RUTA,
        actividades: PROGRAMA.actividades.map(({ id, ...a }) => ({
          ...a,
          actividad_id: id,
          inicio_temprano: a.fecha_inicio,
          fin_temprano: a.fecha_termino,
        })),
      },
    });
    abrir('super_intendente');
    expect(renglones()).toEqual(EN_PANTALLA);
  });

  it('el panel dice de qué planta es, y las predecesoras también', () => {
    abrir();
    fireEvent.click(screen.getAllByRole('button', { name: /^Castillos/ })[1]!);
    const panel = screen.getByRole('dialog');
    expect(panel.textContent).toContain('PLANTA ALTA · Estructura');
    fireEvent.click(screen.getByRole('button', { name: 'Agregar predecesora' }));
    const predecesoras = [...panel.querySelectorAll('option')].map((o) => o.textContent);
    expect(predecesoras).toContain('Castillos · PLANTA BAJA · Estructura');
    expect(predecesoras).toContain('Limpieza');
  });

  it('si todas tienen frente no dice nada', () => {
    m.programa.mockReturnValue({
      data: { ...PROGRAMA, actividades: PROGRAMA.actividades.filter((a) => a.frente_id) },
    });
    abrir();
    expect(screen.queryByRole('note')).toBeNull();
  });

  it('un frente que no llegó en el catálogo se dice, sin enseñar su identificador', () => {
    const [grupo] = agruparPorFrente(construirFilas(PROGRAMA, null).slice(0, 1), []);
    expect(grupo?.titulo).toBe('Frente que no está en el catálogo');
  });
});

describe('el encabezado de cada frente', () => {
  const resumen = (
    frente_id: string | null,
    n_actividades: number,
    contratistas: string[],
    cambios: Partial<FrenteDelProgramaRespuesta> = {},
  ): FrenteDelProgramaRespuesta => ({
    frente_id,
    n_actividades,
    fecha_inicio: '2026-03-02',
    fecha_termino: '2026-04-16',
    avance_pct: '36.30',
    contratistas,
    ...cambios,
  });
  const CON_RESUMEN = {
    ...RUTA,
    frentes: [
      resumen('f-est', 5, ['Estructuras del Norte']),
      resumen('f-alb', 1, []),
      resumen('f-hid', 2, ['Hidro Uno', 'Plomería Dos']),
      resumen(null, 1, [], { fecha_inicio: null, fecha_termino: null, avance_pct: '0.00' }),
    ],
  };
  const encabezado = (nombre: RegExp) => screen.getByRole('heading', { level: 3, name: nombre });

  beforeEach(() => m.ruta.mockReturnValue({ data: CON_RESUMEN }));

  it('dice cuándo empieza y termina, cuánto lleva y quién lo hace', () => {
    abrir();
    expect(encabezado(/^EST/).textContent).toBe(
      'EST · Estructura02 mar 26 → 16 abr 26 · avance 36.3%Contratista: Estructuras del Norte5 act.',
    );
    expect(encabezado(/^HID/).textContent).toContain('Contratistas: Hidro Uno · Plomería Dos');
    // Y su barra, con el mismo avance.
    expect(
      screen.getByTitle('EST · Estructura · avance 36.3% (ponderado por importe)'),
    ).toBeInTheDocument();
  });

  it('dice cuando nadie lo lleva, pero no a lo que ni siquiera tiene frente', () => {
    abrir();
    expect(encabezado(/^ALB/).textContent).toContain('Sin contratista');
    const sinFrente = encabezado(/^Sin frente asignado/);
    expect(sinFrente.textContent).not.toContain('contratista');
    // Sin fechas no hay barra que dibujar, y se dice.
    expect(sinFrente.textContent).toContain('— → —');
    expect(sinFrente.parentElement?.textContent).toContain('sin fechas');
  });

  it('un filtro esconde renglones, no cambia el resumen del frente ni recorta su barra', () => {
    const largo = resumen('f-est', 5, [], { fecha_termino: '2026-09-30' });
    m.ruta.mockReturnValue({ data: { ...RUTA, frentes: [largo] } });
    abrir();
    fireEvent.change(screen.getByLabelText('Buscar actividad por descripción'), {
      target: { value: 'castillos' },
    });
    expect(encabezado(/^EST/).textContent).toContain('2 de 5 act.');
    expect(encabezado(/^EST/).textContent).toContain('02 mar 26 → 30 sep 26 · avance 36.3%');
    const { left, width } = screen.getByTitle(/^EST · Estructura · avance/).style;
    expect(parseFloat(left) + parseFloat(width)).toBeLessThan(100);
  });

  it('si la ruta crítica no se pudo leer, no inventa nada', () => {
    m.ruta.mockReturnValue({});
    abrir();
    expect(encabezado(/^EST/).textContent).toBe('EST · Estructura5 act.');
  });

  it('quien solo lee la ruta crítica ve las fechas capturadas, no las del motor', () => {
    const [cimbra, tuberia] = PROGRAMA.actividades.map(({ id, ...a }) => ({
      ...a,
      actividad_id: id,
      inicio_temprano: '2026-01-05',
      fin_temprano: '2026-01-07',
    }));
    m.programa.mockReturnValue({});
    m.ruta.mockReturnValue({
      data: {
        ...CON_RESUMEN,
        actividades: [cimbra, { ...tuberia, fecha_inicio: null, fecha_termino: null }],
      },
    });
    abrir('super_intendente');
    expect(screen.getByRole('button', { name: /^Cimbra/ }).textContent).toContain(
      '02 mar 26 → 04 mar 26',
    );
    // Sin capturar vale la que calculó el motor.
    expect(screen.getByRole('button', { name: /^Tubería/ }).textContent).toContain(
      '05 ene 26 → 07 ene 26',
    );
  });
});

describe('cambiar el frente de una actividad', () => {
  const fila = (cambios: Partial<FilaGantt>): FilaGantt => ({
    ...construirFilas(PROGRAMA, null)[0]!,
    ...cambios,
  });
  const alElegir = (f: FilaGantt, frenteId: string) =>
    cambiosDeProgramacion(f, { ...formularioDeFila(f), frenteId });

  it('lo primero es el de su etapa, y no ofrece los dados de baja', () => {
    const f = fila({ frenteId: 'f-est', frenteDeEtapaId: 'f-est' });
    expect(opcionesDeFrente(f, FRENTES)).toEqual([
      { valor: 'f-est', etiqueta: 'El de su etapa: EST · Estructura' },
      { valor: 'f-hid', etiqueta: 'HID · Hidráulica' },
      { valor: 'f-alb', etiqueta: 'ALB · Albañilería' },
    ]);
    // El dado de baja que ya tiene puesto sí se ve: si no, el campo saldría vacío.
    expect(opcionesDeFrente({ ...f, frenteId: 'f-old' }, FRENTES).map((o) => o.valor)).toContain('f-old');
    expect(opcionesDeFrente(fila({ frenteDeEtapaId: null }), FRENTES)[0]).toEqual({
      valor: '',
      etiqueta: 'Sin frente',
    });
    expect(opcionesDeFrente(f, [])[0]?.etiqueta).toBe('El de su etapa');
  });

  it('elegir otro lo manda, y volver al de su etapa le quita el propio', () => {
    const conElDeSuEtapa = fila({ frenteId: 'f-est', frenteDeEtapaId: 'f-est' });
    expect(alElegir(conElDeSuEtapa, 'f-hid')).toEqual({ frente_id: 'f-hid' });
    expect(alElegir(conElDeSuEtapa, 'f-est')).toEqual({});

    const conElSuyo = fila({ frenteId: 'f-hid', frenteDeEtapaId: 'f-est' });
    expect(alElegir(conElSuyo, 'f-est')).toEqual({ frente_id: null });

    // Sin frente en la etapa, «Sin frente» también se lo quita.
    const sinEtapa = fila({ frenteId: 'f-hid', frenteDeEtapaId: null });
    expect(alElegir(sinEtapa, '')).toEqual({ frente_id: null });
  });

  it('la bitácora lo dice por su nombre', () => {
    const decir = (valor: unknown) => valorDeBitacora('frente_id', valor, FRENTES);
    expect(['f-est', null, 'f-otro'].map(decir)).toEqual([
      'Estructura',
      'el de su etapa',
      'otro frente',
    ]);
    // El arranque fijo se guarda contado desde 0.
    expect(['0.0', '10.0', null].map((v) => valorDeBitacora('inicio_dias', v))).toEqual([
      'día 1 de la obra',
      'día 11 de la obra',
      'no',
    ]);
    expect([null, '2031-03-10'].map((v) => valorDeBitacora('junta_de_arranque', v))).toEqual([
      '—',
      '10 mar 31',
    ]);
  });
});
