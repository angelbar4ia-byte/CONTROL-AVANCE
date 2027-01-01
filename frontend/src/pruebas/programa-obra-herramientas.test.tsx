/**
 * Las herramientas del programa de una obra: escala, filtros, exportar y las que llenan
 * el formulario de la actividad.
 */

import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, fireEvent } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import type {
  ActividadEnRutaRespuesta,
  ProgramaObraRespuesta,
  RutaCriticaRespuesta,
  SucesoraDeEdicionRespuesta,
} from '@/api/generado/modelo';

const m = vi.hoisted(() => ({ peticion: vi.fn() }));
vi.mock('@/app/sesion', () => ({ useSesion: () => ({ sesion: { rol: 'control_obra' } }) }));
vi.mock('@/api/cliente', async (original) => ({
  ...(await original<object>()),
  peticion: m.peticion,
}));

import { BarraHerramientasObra } from '@/programacion/BarraHerramientasObra';
import { ANCHO_SEMANA, construirEscala } from '@/programacion/escala';
import { construirFilas, soloAtrasadas, type FilaGantt } from '@/programacion/filas';
import { DependientesAfectadas } from '@/programacion/DependientesAfectadas';
import {
  avisoDelTermino,
  cambiosDeProgramacion,
  conRefuerzos,
  formularioDeFila,
  mueveDependientes,
} from '@/programacion/formulario';
import { Gantt } from '@/programacion/Gantt';
import {
  PASOS_ZOOM,
  ZOOM_AJUSTADO,
  acercar,
  alejar,
  programaACsv,
  recorrerFormulario,
  sumarDiasHabiles,
  terminoSegunDuracion,
} from '@/programacion/herramientasObra';
import { filtrarJerarquiaPorFila, type FilaJerarquia } from '@/programacion/jerarquia';
import { PanelActividad } from '@/programacion/PanelActividad';
import type { AlcanceDeEdicion } from '@/programacion/reglas';

const L_A_S = [1, 2, 3, 4, 5, 6];
const NATURAL = [1, 2, 3, 4, 5, 6, 7];

function fila(cambios: Partial<FilaGantt> = {}): FilaGantt {
  return {
    actividadId: 'a',
    descripcion: 'Muro',
    frenteId: 'f1',
    etapaId: null,
    nivelId: null,
    inicio: '2026-03-02',
    fin: '2026-03-07',
    origenFechas: 'programa',
    duracionDias: 5,
    holguraDias: 0,
    desfaseDias: 0,
    esCritica: true,
    bloqueada: false,
    avancePct: 0,
    estatus: null,
    dependencias: [],
    inicioTardio: null,
    finTardio: null,
    tramos: [],
    ...cambios,
  };
}

describe('días de trabajo', () => {
  it('salta los días que la obra no trabaja, hacia adelante y hacia atrás', () => {
    // 2026-03-07 es sábado.
    expect(sumarDiasHabiles('2026-03-07', 1, L_A_S)).toBe('2026-03-09');
    expect(sumarDiasHabiles('2026-03-09', -1, L_A_S)).toBe('2026-03-07');
    expect(sumarDiasHabiles('2026-03-07', 1, NATURAL)).toBe('2026-03-08');
    // Desde un domingo se cuenta a partir del lunes, como en el backend.
    expect(sumarDiasHabiles('2026-03-08', 1, L_A_S)).toBe('2026-03-10');
    expect(sumarDiasHabiles('no es fecha', 1, L_A_S)).toBeNull();
  });

  it('aplazar corre las dos fechas y deja vacía la que estaba vacía', () => {
    const f = formularioDeFila(fila());
    expect(recorrerFormulario(f, 2, L_A_S)).toMatchObject({
      fechaInicio: '2026-03-04',
      fechaTermino: '2026-03-10',
    });
    expect(recorrerFormulario({ ...f, fechaTermino: '' }, 2, L_A_S).fechaTermino).toBe('');
  });

  it('el término sale del inicio y la duración, con la convención del motor', () => {
    const f = { ...formularioDeFila(fila()), fechaTermino: '' };
    expect(terminoSegunDuracion(f, 5, NATURAL).fechaTermino).toBe('2026-03-07');
    expect(terminoSegunDuracion(f, 0, NATURAL)).toBe(f);
  });
});

describe('interrupciones en el formulario', () => {
  const tramos = [
    { duracionDias: 2, offsetDias: 0 },
    { duracionDias: 4, offsetDias: 5 },
  ];

  it('partir manda los tramos con la duración que suman', () => {
    const base = fila();
    const f = { ...formularioDeFila(base), tramos };
    expect(cambiosDeProgramacion(base, f)).toEqual({
      tramos: [
        { duracion_dias: 2, offset_dias: 0 },
        { duracion_dias: 4, offset_dias: 5 },
      ],
      duracion_dias: 6,
    });
  });

  it('lo que no se tocó no se manda, y quitar la interrupción manda la lista vacía', () => {
    const base = fila({ tramos, duracionDias: 6 });
    expect(cambiosDeProgramacion(base, formularioDeFila(base))).toEqual({});
    expect(cambiosDeProgramacion(base, { ...formularioDeFila(base), tramos: [] })).toEqual({
      tramos: [],
    });
  });

  it('el Gantt dibuja la pausa', () => {
    const f = fila({ tramos, duracionDias: 6 });
    render(
      <Gantt
        grupos={[{ clave: 'g', titulo: 'G', filas: [f], nCriticas: 1 }]}
        escala={construirEscala([f])!}
        fechaCorte={null}
        seleccionada={null}
        onSeleccionar={() => undefined}
      />,
    );
    const pausa = screen.getByTitle(/Interrupción/);
    // Del día 2 al 5 de 9.
    expect(parseFloat(pausa.style.left)).toBeCloseTo((2 / 9) * 100);
    expect(parseFloat(pausa.style.width)).toBeCloseTo((3 / 9) * 100);
  });
});

describe('lo que calcula el motor manda sobre lo guardado', () => {
  it('el atraso, la holgura y la criticidad salen de la ruta recién calculada', () => {
    const programa = {
      actividades: [
        {
          id: 'a', descripcion: 'Muro', duracion_dias: '5', dependencias: [], tramos: [],
          fecha_inicio: '2026-03-02', fecha_termino: '2026-03-07', avance_pct: '0',
          estatus: 'pendiente', bloqueada: false, es_critica: false, holgura: '9', desfase: '1',
        },
      ],
    } as unknown as ProgramaObraRespuesta;
    const ruta = {
      actividades: [
        {
          actividad_id: 'a', descripcion: 'Muro', duracion_dias: '5', dependencias: [], tramos: [],
          inicio_temprano: '2026-03-02', fin_temprano: '2026-03-07', inicio_tardio: '2026-03-02',
          fin_tardio: '2026-03-07', holgura: 0, desfase: 12, es_critica: true, bloqueada: false,
          avance_pct: '0',
        },
      ],
    } as unknown as RutaCriticaRespuesta;
    const [unica] = construirFilas(programa, ruta);
    expect(unica).toMatchObject({ desfaseDias: 12, holguraDias: 0, esCritica: true });
    expect(soloAtrasadas([unica!, fila()])).toHaveLength(1);
  });
});

describe('escala', () => {
  it('recorre los pasos y no se sale de los extremos', () => {
    expect(acercar(ANCHO_SEMANA)).toBe(112);
    expect(alejar(ANCHO_SEMANA)).toBe(28);
    expect(alejar(PASOS_ZOOM[0]!)).toBe(PASOS_ZOOM[0]);
    expect(acercar(ZOOM_AJUSTADO)).toBe(PASOS_ZOOM[0]);
    const cerca = construirEscala([fila()], null, 112)!;
    const normal = construirEscala([fila()], null)!;
    expect(cerca.anchoMinimo).toBeGreaterThan(normal.anchoMinimo);
  });
});

describe('filtro en el árbol', () => {
  it('conserva los padres de lo que cumple y quita las ramas vacías', () => {
    const nodo = (nodoId: string, parentId: string | null, f: FilaGantt | null) =>
      ({ nodoId, parentId, fila: f }) as unknown as FilaJerarquia;
    const arbol = [
      nodo('n1', null, null),
      nodo('e1', 'n1', null),
      nodo('c1', 'e1', fila({ esCritica: true })),
      nodo('c2', 'e1', fila({ esCritica: false })),
      nodo('e2', 'n1', null),
      nodo('c3', 'e2', fila({ esCritica: false })),
    ];
    expect(filtrarJerarquiaPorFila(arbol, (f) => f.esCritica).map((n) => n.nodoId)).toEqual([
      'n1',
      'e1',
      'c1',
    ]);
  });
});

describe('exportar CSV', () => {
  it('dice en qué parte de la obra va, nombra predecesoras, escapa y neutraliza fórmulas', () => {
    const previa = fila({ actividadId: 'p', descripcion: 'Trazo, nivel' });
    const f = fila({
      descripcion: '=SUMA(A1)',
      nivel: 'PLANTA BAJA',
      etapa: 'Estructura PB',
      dependencias: [{ ref: 'p', tipo: 'FS', lag_dias: 2 }],
    });
    const lineas = programaACsv([f], [previa, f], () => 'Cimentación').split('\r\n');
    expect(lineas[0]).toMatch(/^\uFEFFActividad,Frente,Nivel,Etapa,Inicio/);
    expect(lineas[1]).toBe(
      `'=SUMA(A1),Cimentación,PLANTA BAJA,Estructura PB,2026-03-02,2026-03-07,5,0,0,0,Sí,No,"Trazo, nivel (FS +2 d)"`,
    );
  });
});

describe('la barra', () => {
  it('cada botón hace lo suyo y los extremos se deshabilitan', () => {
    const onZoom = vi.fn();
    const onExportar = vi.fn();
    const onSoloAtrasadas = vi.fn();
    const onColapsar = vi.fn();
    const props = {
      onZoom,
      onIrAlCorte: vi.fn(),
      arbol: { onExpandir: vi.fn(), onColapsar },
      soloCriticas: false,
      onSoloCriticas: vi.fn(),
      soloAtrasadas: false,
      onSoloAtrasadas,
      onExportar,
      nVisibles: 1,
    };
    const { rerender } = render(<BarraHerramientasObra {...props} zoom={ANCHO_SEMANA} />);
    fireEvent.click(screen.getByLabelText('Acercar'));
    expect(onZoom).toHaveBeenLastCalledWith(112);
    fireEvent.click(screen.getByText(/Ajustar/));
    expect(onZoom).toHaveBeenLastCalledWith(ZOOM_AJUSTADO);
    fireEvent.click(screen.getByText('Solo con atraso'));
    expect(onSoloAtrasadas).toHaveBeenCalledWith(true);
    fireEvent.click(screen.getByText(/Colapsar todo/));
    expect(onColapsar).toHaveBeenCalled();
    fireEvent.click(screen.getByText(/Exportar CSV/));
    expect(onExportar).toHaveBeenCalled();
    rerender(<BarraHerramientasObra {...props} nVisibles={0} zoom={ZOOM_AJUSTADO} />);
    expect(screen.getByLabelText<HTMLButtonElement>('Alejar').disabled).toBe(true);
    expect(screen.getByText<HTMLButtonElement>(/Exportar CSV/).disabled).toBe(true);
  });
});

describe('cuadrillas y las que dependen (0218)', () => {
  it('cambiar las cuadrillas viaja como refuerzo de la propia actividad', () => {
    const f = fila({ cuadrillas: 1 });
    const cambios = cambiosDeProgramacion(f, { ...formularioDeFila(f), cuadrillas: '2' });
    expect(cambios).toEqual({ refuerzos: [{ actividad_id: 'a', cuadrillas: 2 }] });
    expect(mueveDependientes(cambios)).toBe(true);
    expect(cambiosDeProgramacion(f, formularioDeFila(f))).toEqual({});
  });

  it('se juntan con las de las dependientes, y sin ninguna no se manda nada', () => {
    const cambios = { fecha_inicio: '2026-03-05' };
    expect(conRefuerzos(cambios, {})).toBe(cambios);
    expect(conRefuerzos(cambios, { b: 3 })).toEqual({
      fecha_inicio: '2026-03-05',
      refuerzos: [{ actividad_id: 'b', cuadrillas: 3 }],
    });
    // Al confirmar se cambió de idea sobre las que ya traía el formulario.
    const conDos = { refuerzos: [{ actividad_id: 'a', cuadrillas: 2 }] };
    expect(conRefuerzos(conDos, { a: 3 }).refuerzos).toEqual([{ actividad_id: 'a', cuadrillas: 3 }]);
    expect(conRefuerzos(conDos, { b: 4 }).refuerzos).toHaveLength(2);
    expect(mueveDependientes({ frente_id: 'f2' })).toBe(false);
  });

  const plantilla: SucesoraDeEdicionRespuesta = {
    actividad_id: 'b',
    inicio_anterior: '2026-03-07',
    inicio_nuevo: '2026-03-10',
    termino_anterior: '2026-03-13',
    termino_nuevo: '2026-03-16',
    motivo: null,
    cuadrillas: 1,
    cuadrillas_sugeridas: 2,
  };
  const dependientes = (afectadas: SucesoraDeEdicionRespuesta[], puedeReforzar: boolean) => (
    <DependientesAfectadas
      afectadas={afectadas}
      editadaId="a"
      nombreDe={() => 'Plantilla'}
      puedeReforzar={puedeReforzar}
      ocupado={false}
      reforzadas={{}}
      onReforzar={vi.fn()}
      onConfirmar={vi.fn()}
      onCancelar={vi.fn()}
    />
  );

  it('al residente se le dice qué se recorre, sin ofrecerle reforzar', () => {
    render(dependientes([plantilla], false));
    expect(screen.getByText('Plantilla')).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Reforzar' })).toBeNull();
  });

  it('dice si se atrasa o podría adelantarse, y cuando ninguna se mueve', () => {
    const adelanta = {
      ...plantilla,
      inicio_nuevo: '2026-03-05',
      termino_nuevo: '2026-03-11',
      cuadrillas_sugeridas: null,
    };
    const { container, rerender } = render(dependientes([adelanta], true));
    expect(container.textContent).toContain('mueve 1 actividad(es)');
    // No hay atraso que absorber.
    expect(container.textContent).not.toContain('no alcanza');
    rerender(dependientes([{ ...adelanta, motivo: 'asignada' }], true));
    expect(container.textContent).toContain('Este cambio no mueve a las que dependen');
    expect(container.textContent).toContain('ahora podría empezar el 05 mar 26');
    rerender(dependientes([{ ...plantilla, motivo: 'asignada' }], true));
    expect(container.textContent).toContain('el cambio la empujaría al 10 mar 26');
    expect(container.textContent).not.toContain('captura su fecha');
  });

  it('a la que se edita la llama «Esta actividad» y la refuerza solo si le sirve', () => {
    const esta = { ...plantilla, actividad_id: 'a' };
    const { container, rerender } = render(dependientes([esta, plantilla], true));
    const entradas = screen.getAllByTestId('dependiente').map((e) => e.textContent ?? '');
    expect(entradas[0]).toContain('Esta actividad');
    expect(entradas[0]).toContain('con 2 termina en su fecha');
    expect(entradas[1]).toContain('Plantilla');
    // Ni con más gente llega a su fecha: sus cuadrillas ya están en el formulario.
    rerender(dependientes([{ ...esta, cuadrillas_sugeridas: null }], true));
    expect(screen.queryByRole('button', { name: 'Reforzar' })).toBeNull();
    rerender(dependientes([{ ...esta, motivo: 'arranque_fijo' }], true));
    expect(container.textContent).toContain('Este cambio no mueve ninguna actividad');
    expect(container.textContent).toContain('tiene arranque fijo; el cambio la empujaría al 10 mar');
    expect(container.textContent).toContain('Si debe moverse, vuelve y quítale el arranque fijo.');
    // Quitárselo no la adelanta: para eso se captura la fecha.
    const podria = { ...esta, motivo: 'arranque_fijo', inicio_nuevo: '2026-03-05' };
    rerender(dependientes([podria], true));
    expect(container.textContent).toContain('ahora podría empezar el 05 mar 26');
    expect(container.textContent).toContain('Si debe moverse, vuelve y captura su fecha.');
  });

  it('dice dónde quitar el arranque fijo de las que siguen, a quien puede', () => {
    const detenida = { ...plantilla, motivo: 'arranque_fijo' };
    const { container, rerender } = render(dependientes([detenida], true));
    expect(container.textContent).toContain('si se lo quitas desde su panel');
    rerender(dependientes([detenida], false));
    expect(container.textContent).not.toContain('si se lo quitas');
    rerender(dependientes([{ ...detenida, motivo: 'asignada' }], true));
    expect(container.textContent).not.toContain('si se lo quitas');
  });
});

describe('cambiar lo que dura o de quién depende', () => {
  const guardada = {
    actividad_id: 'a',
    descripcion: 'Muro',
    frente_id: 'f1',
    fecha_inicio: '2026-03-02',
    fecha_termino: '2026-03-10',
    duracion_dias: '8.00',
    dependencias: [],
    tramos: [],
    contratista: null,
  } as unknown as ActividadEnRutaRespuesta;
  const panel = (f: FilaGantt, alcance: AlcanceDeEdicion = 'completo') => (
    <QueryClientProvider client={new QueryClient()}>
      <PanelActividad
        fila={f}
        actividades={[f, fila({ actividadId: 'b', descripcion: 'Losa' })]}
        frentes={[]}
        alcance={alcance}
        onCerrar={vi.fn()}
        onAjustada={vi.fn()}
      />
    </QueryClientProvider>
  );
  const campo = (nombre: string) => screen.getByLabelText<HTMLInputElement>(nombre);
  const durar = (value: string) =>
    fireEvent.change(campo('Duración (días)'), { target: { value } });
  const guardar = () =>
    screen.getByRole<HTMLButtonElement>('button', { name: 'Guardar y recalcular' });
  const enviado = (metodo: string) =>
    m.peticion.mock.calls.map(([p]) => p).find((p) => p.method === metodo)?.data;

  let dependientes: Partial<SucesoraDeEdicionRespuesta>[] = [];

  beforeEach(() => {
    dependientes = [];
    m.peticion
      .mockReset()
      .mockImplementation(({ method }: { method: string }) =>
        Promise.resolve(method === 'POST' ? dependientes : guardada),
      );
  });

  it('mueve a las que dependen: con otra duración, otras pausas o sin ninguna', () => {
    expect(mueveDependientes({ duracion_dias: 8 })).toBe(true);
    expect(mueveDependientes({ tramos: [] })).toBe(true);
    expect(mueveDependientes({ dependencias: [] })).toBe(true);
  });

  it('otros vínculos también preguntan, y se puede reforzar a la misma actividad', async () => {
    dependientes = [
      {
        actividad_id: 'a',
        inicio_anterior: '2026-03-02',
        inicio_nuevo: '2026-03-05',
        cuadrillas: 1,
        cuadrillas_sugeridas: 2,
      },
    ];
    render(panel(fila({ contratista: null })));
    fireEvent.click(screen.getByRole('button', { name: 'Agregar predecesora' }));
    fireEvent.change(campo('Predecesora'), { target: { value: 'b' } });
    fireEvent.click(guardar());
    fireEvent.click(await screen.findByRole('button', { name: 'Reforzar' }));
    await screen.findByText('Reforzada a 2 cuadrillas.');
    fireEvent.click(screen.getByRole('button', { name: 'Confirmar y guardar' }));
    await screen.findByText(/Programación ajustada/);
    expect(enviado('PATCH')).toEqual({
      dependencias: [{ ref: 'b', tipo: 'FS', lag_dias: 0 }],
      refuerzos: [{ actividad_id: 'a', cuadrillas: 2 }],
    });
  });

  it('avisa qué hará el término, y calla si no sabe quién la tiene', () => {
    const dura = { duracion_dias: 8 };
    expect(avisoDelTermino(fila({ contratista: null }), dura)).toContain('se ajusta');
    const asignada = fila({ contratista: 'Muros del Norte' });
    expect(avisoDelTermino(asignada, dura)).toContain('Asignada a Muros del Norte: su término no');
    expect(avisoDelTermino(fila(), dura)).toBeNull();
    // Si también manda un término, vale ese.
    const conTermino = { ...dura, fecha_termino: '2026-03-20' };
    expect(avisoDelTermino(fila({ contratista: null }), conTermino)).toBeNull();
    expect(avisoDelTermino(fila({ contratista: null }), { frente_id: 'f2' })).toBeNull();
  });

  it('pregunta antes de guardar y después enseña lo que quedó', async () => {
    dependientes = [
      { actividad_id: 'b', inicio_anterior: '2026-03-07', inicio_nuevo: '2026-03-10', cuadrillas: 1 },
    ];
    render(panel(fila({ contratista: null })));
    durar('8');
    expect(screen.getByText('Al guardar, el término se ajusta a la duración.')).toBeTruthy();
    fireEvent.click(guardar());
    fireEvent.click(await screen.findByRole('button', { name: 'Confirmar y guardar' }));
    await screen.findByText(/Programación ajustada/);
    expect(enviado('PATCH')).toEqual({ duracion_dias: 8 });
    // El término viejo no se queda como un cambio que otro «Guardar» mandaría de regreso.
    expect(campo('Término').value).toBe('2026-03-10');
    expect(guardar().disabled).toBe(true);
    // Mientras se decide otro cambio, el letrero del anterior ya no está.
    durar('6');
    fireEvent.click(guardar());
    await screen.findByRole('button', { name: 'Confirmar y guardar' });
    expect(screen.queryByText(/Programación ajustada/)).toBeNull();
  });

  it('lo que alguien más cambió mientras tanto no se manda de regreso', async () => {
    const { rerender } = render(panel(fila()));
    durar('8');
    rerender(panel(fila({ fin: '2026-03-12' })));
    fireEvent.click(guardar());
    await screen.findByText(/Programación ajustada/);
    expect(enviado('PATCH')).toEqual({ duracion_dias: 8 });
    fireEvent.click(screen.getByRole('button', { name: 'Restablecer' }));
    expect(campo('Término').value).toBe('2026-03-12');
  });

  describe('quitar el arranque fijo', () => {
    const fija = fila({ contratista: null, arranqueFijo: true });
    const casilla = () => screen.queryByRole<HTMLInputElement>('checkbox', { name: 'Arranque fijo' });

    it('lo traen el programa y la ruta', () => {
      const actividad = (inicio_dias: string | null) => ({ ...guardada, id: 'a', inicio_dias });
      const delPrograma = (inicio_dias: string | null) =>
        construirFilas(
          { actividades: [actividad(inicio_dias)] } as unknown as ProgramaObraRespuesta,
          null,
        )[0]?.arranqueFijo;
      const deLaRuta = (inicio_dias: string | null) =>
        construirFilas(null, {
          actividades: [actividad(inicio_dias)],
        } as unknown as RutaCriticaRespuesta)[0]?.arranqueFijo;
      // El día 1 de la obra también es un arranque fijo.
      expect(['0.0', '4.0', null].map(delPrograma)).toEqual([true, true, false]);
      expect(['0.0', '4.0', null].map(deLaRuta)).toEqual([true, true, false]);
    });

    it('pregunta antes de guardar y, ya quitado, la casilla se va', async () => {
      dependientes = [
        { actividad_id: 'a', inicio_anterior: '2026-03-02', inicio_nuevo: '2026-03-05', cuadrillas: 1 },
      ];
      render(panel(fija));
      expect(screen.getByText(/aunque sus predecesoras terminen después/)).toBeTruthy();
      expect(guardar().disabled).toBe(true);
      fireEvent.click(casilla()!);
      expect(screen.getByText(/vuelve a moverse con sus predecesoras/)).toBeTruthy();
      fireEvent.click(screen.getByRole('button', { name: 'Restablecer' }));
      expect(casilla()!.checked).toBe(true);
      fireEvent.click(casilla()!);
      fireEvent.click(guardar());
      fireEvent.click(await screen.findByRole('button', { name: 'Confirmar y guardar' }));
      await screen.findByText(/Programación ajustada/);
      expect(enviado('POST')).toEqual({ inicio_dias: null });
      expect(enviado('PATCH')).toEqual({ inicio_dias: null });
      expect(casilla()).toBeNull();
    });

    it('no se ofrece a la que no lo tiene ni a quien solo edita fechas', () => {
      const { container, rerender } = render(panel(fila()));
      expect(casilla()).toBeNull();
      expect(container.textContent).toContain('Arranque fijoNo');
      for (const alcance of ['fechas', 'lectura'] as const) {
        rerender(panel(fija, alcance));
        expect(casilla()).toBeNull();
        expect(container.textContent).toContain('Arranque fijoSí');
      }
    });

    it.each([
      [{ contratista: 'Muros del Norte' }, /Asignada a Muros del Norte: no se mueve sola/],
      [{ avancePct: 40 }, /Ya empezó: no se mueve con sus predecesoras/],
    ])('no se le quita, y dice por qué: %o', (cambios, porQue) => {
      render(panel({ ...fija, ...cambios }));
      expect(casilla()!.disabled).toBe(true);
      expect(screen.getByText(porQue)).toBeTruthy();
    });
  });
});
