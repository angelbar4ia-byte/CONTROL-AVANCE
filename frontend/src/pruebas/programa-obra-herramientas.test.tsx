/**
 * Las herramientas del programa de una obra: escala, filtros, exportar y las que llenan
 * el formulario de la actividad.
 */

import { render, screen, fireEvent } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import type { ProgramaObraRespuesta, RutaCriticaRespuesta } from '@/api/generado/modelo';
import { BarraHerramientasObra } from '@/programacion/BarraHerramientasObra';
import { ANCHO_SEMANA, construirEscala } from '@/programacion/escala';
import { construirFilas, soloAtrasadas, type FilaGantt } from '@/programacion/filas';
import { DependientesAfectadas } from '@/programacion/DependientesAfectadas';
import {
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
    expect(mueveDependientes({ frente_id: 'f2' })).toBe(false);
  });

  it('al residente se le dice qué se recorre, sin ofrecerle reforzar', () => {
    render(
      <DependientesAfectadas
        afectadas={[
          {
            actividad_id: 'b',
            inicio_anterior: '2026-03-07',
            inicio_nuevo: '2026-03-10',
            termino_anterior: '2026-03-13',
            termino_nuevo: '2026-03-16',
            motivo: null,
            cuadrillas: 1,
            cuadrillas_sugeridas: 2,
          },
        ]}
        nombreDe={() => 'Plantilla'}
        puedeReforzar={false}
        ocupado={false}
        reforzadas={{}}
        onReforzar={vi.fn()}
        onConfirmar={vi.fn()}
        onCancelar={vi.fn()}
      />,
    );
    expect(screen.getByText('Plantilla')).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Reforzar' })).toBeNull();
  });
});
