/**
 * Traducción entre el formulario de programación (todo `string`) y el DTO del
 * contrato (§11.2 `PATCH /actividades/{id}/programacion`; "DTOs en el borde"
 * — AGENTS.md).
 *
 * Puro y sin reglas: no valida que el fin sea posterior al inicio ni que las
 * dependencias no formen un ciclo. Eso lo decide el dominio y el endpoint
 * responde 422 sin escribir nada ("El cronograma tiene dependencias
 * circulares o la programación es inválida; nada se escribió", §6, §7.5).
 *
 * El contrato es explícito sobre el PATCH: *"Solo se cambia lo que llega. Una
 * lista vacía de `dependencias` **sí** es un cambio: deja la actividad sin
 * predecesoras"*. Por eso se manda un **diff** y no el objeto completo:
 * mandarlo entero borraría la diferencia entre "no lo toques" (`undefined`) y
 * "límpialo" (`null` / `[]`).
 */

import type {
  DependenciaDTO,
  FrenteRespuesta,
  ProgramacionActividadPeticion,
} from '@/api/generado/modelo';
import type { FilaGantt } from './filas';
import { trabajoDe, type Tramo } from './tramos';

export interface FormularioDependencia {
  readonly ref: string;
  readonly tipo: string;
  readonly lagDias: string;
}

export interface FormularioProgramacion {
  readonly fechaInicio: string;
  readonly fechaTermino: string;
  readonly duracionDias: string;
  readonly frenteId: string;
  readonly dependencias: readonly FormularioDependencia[];
  /** Interrupciones; vacío = continua (§7.6). */
  readonly tramos: readonly Tramo[];
  readonly cuadrillas?: string;
  /** Solo se puede quitar: lo pone el servidor cuando alguien mueve una fecha (§6). */
  readonly arranqueFijo?: boolean;
}

/** Vuelca la fila del Gantt a los campos del formulario. */
export function formularioDeFila(fila: FilaGantt): FormularioProgramacion {
  return {
    fechaInicio: fila.inicio ?? '',
    fechaTermino: fila.fin ?? '',
    duracionDias: String(fila.duracionDias),
    frenteId: fila.frenteId ?? '',
    dependencias: fila.dependencias.map((dependencia) => ({
      ref: dependencia.ref,
      tipo: dependencia.tipo ?? 'FS',
      lagDias: String(dependencia.lag_dias ?? 0),
    })),
    tramos: fila.tramos,
    cuadrillas: String(fila.cuadrillas ?? 1),
    arranqueFijo: fila.arranqueFijo,
  };
}

/** Lo que se puede elegir como frente: primero el de su etapa —o ninguno— y luego los demás. */
export function opcionesDeFrente(
  fila: FilaGantt,
  frentes: readonly FrenteRespuesta[],
): readonly { readonly valor: string; readonly etiqueta: string }[] {
  const rotulo = (frente: FrenteRespuesta) => `${frente.clave} · ${frente.nombre}`;
  const deEtapaId = fila.frenteDeEtapaId ?? '';
  const deEtapa = frentes.find((frente) => frente.id === deEtapaId);
  return [
    {
      valor: deEtapaId,
      etiqueta:
        deEtapaId === ''
          ? 'Sin frente'
          : `El de su etapa${deEtapa ? `: ${rotulo(deEtapa)}` : ''}`,
    },
    // Uno dado de baja ya no se elige; si es el que tiene puesto, sí se ve.
    ...frentes
      .filter(
        (frente) =>
          frente.id !== deEtapaId &&
          (frente.estatus !== 'inactivo' || frente.id === fila.frenteId),
      )
      .map((frente) => ({ valor: frente.id, etiqueta: rotulo(frente) })),
  ];
}

function textoOpcional(valor: string): string | null {
  const limpio = valor.trim();
  return limpio === '' ? null : limpio;
}

function numeroOpcional(valor: string): number | null {
  const limpio = valor.trim();
  if (limpio === '') return null;
  const n = Number(limpio);
  return Number.isFinite(n) ? n : null;
}

/**
 * Dependencias del formulario en el shape del contrato. Los renglones sin
 * `ref` se descartan: son los que el usuario agregó y todavía no llenó.
 */
export function dependenciasDelFormulario(
  dependencias: readonly FormularioDependencia[],
): readonly DependenciaDTO[] {
  const limpias: DependenciaDTO[] = [];
  for (const dependencia of dependencias) {
    const ref = dependencia.ref.trim();
    if (ref === '') continue;
    limpias.push({
      ref,
      tipo: dependencia.tipo.trim() === '' ? 'FS' : dependencia.tipo.trim(),
      lag_dias: numeroOpcional(dependencia.lagDias) ?? 0,
    });
  }
  return limpias;
}

function mismasDependencias(
  actuales: readonly DependenciaDTO[],
  nuevas: readonly DependenciaDTO[],
): boolean {
  if (actuales.length !== nuevas.length) return false;
  return actuales.every((actual, indice) => {
    const nueva = nuevas[indice];
    if (!nueva) return false;
    return (
      actual.ref === nueva.ref &&
      (actual.tipo ?? 'FS') === (nueva.tipo ?? 'FS') &&
      (actual.lag_dias ?? 0) === (nueva.lag_dias ?? 0)
    );
  });
}

function mismosTramos(actuales: readonly Tramo[], nuevos: readonly Tramo[]): boolean {
  return (
    actuales.length === nuevos.length &&
    actuales.every(
      (tramo, indice) =>
        tramo.duracionDias === nuevos[indice]?.duracionDias &&
        tramo.offsetDias === nuevos[indice]?.offsetDias,
    )
  );
}

/** Solo los campos que cambiaron respecto a la actividad actual. */
export function cambiosDeProgramacion(
  fila: FilaGantt,
  formulario: FormularioProgramacion,
): ProgramacionActividadPeticion {
  const cambios: {
    -readonly [K in keyof ProgramacionActividadPeticion]: ProgramacionActividadPeticion[K];
  } = {};

  const fechaInicio = textoOpcional(formulario.fechaInicio);
  if (fechaInicio !== fila.inicio) cambios.fecha_inicio = fechaInicio;

  const fechaTermino = textoOpcional(formulario.fechaTermino);
  if (fechaTermino !== fila.fin) cambios.fecha_termino = fechaTermino;

  const duracion = numeroOpcional(formulario.duracionDias);
  if (duracion !== null && duracion !== fila.duracionDias) cambios.duracion_dias = duracion;

  const frenteId = textoOpcional(formulario.frenteId);
  // Volver al de su etapa es quitarle el propio, no copiárselo: si lo copiara, dejaría
  // de seguir a su etapa cuando esta cambie de frente.
  if (frenteId !== fila.frenteId)
    cambios.frente_id = frenteId === (fila.frenteDeEtapaId ?? null) ? null : frenteId;

  const dependencias = dependenciasDelFormulario(formulario.dependencias);
  if (!mismasDependencias(fila.dependencias, dependencias)) {
    cambios.dependencias = [...dependencias];
  }

  if (!mismosTramos(fila.tramos, formulario.tramos)) {
    cambios.tramos = formulario.tramos.map((t) => ({
      duracion_dias: t.duracionDias,
      offset_dias: t.offsetDias,
    }));
  }
  // Con tramos, la duración es su suma (§7.6): lo que diga el campo no se manda para
  // no contradecirlos.
  if (formulario.tramos.length > 0) {
    const trabajo = trabajoDe(0, formulario.tramos);
    if (trabajo === fila.duracionDias) delete cambios.duracion_dias;
    else cambios.duracion_dias = trabajo;
  }

  const cuadrillas = numeroOpcional(formulario.cuadrillas ?? '');
  if (cuadrillas !== null && cuadrillas >= 1 && cuadrillas !== (fila.cuadrillas ?? 1)) {
    cambios.refuerzos = [
      { actividad_id: fila.actividadId, cuadrillas: Math.trunc(cuadrillas) },
    ];
  }

  if (fila.arranqueFijo && formulario.arranqueFijo === false) cambios.inicio_dias = null;

  return cambios;
}

/**
 * Los cambios con lo que se reforzó al confirmar, además de lo que traía el formulario.
 */
export function conRefuerzos(
  cambios: ProgramacionActividadPeticion,
  reforzadas: Readonly<Record<string, number>>,
): ProgramacionActividadPeticion {
  const nuevos = Object.entries(reforzadas).map(([actividad_id, cuadrillas]) => ({
    actividad_id,
    cuadrillas,
  }));
  return nuevos.length === 0
    ? cambios
    : {
        ...cambios,
        refuerzos: [
          ...(cambios.refuerzos ?? []).filter((r) => !(r.actividad_id in reforzadas)),
          ...nuevos,
        ],
      };
}

/**
 * ¿Este cambio puede mover a las que dependen, o a ella misma si cambian sus vínculos o se
 * le quita el arranque fijo? Entonces se pregunta antes de guardar.
 */
export function mueveDependientes(cambios: ProgramacionActividadPeticion): boolean {
  return (
    cambios.inicio_dias === null ||
    Boolean(
      cambios.fecha_inicio ??
        cambios.fecha_termino ??
        cambios.duracion_dias ??
        cambios.dependencias ??
        cambios.tramos ??
        cambios.refuerzos,
    )
  );
}

/**
 * Qué hará el servidor con el término si se guarda otra duración sin tocarlo (§6).
 * `null` = nada que decir, o no se sabe si está asignada.
 */
export function avisoDelTermino(
  fila: FilaGantt,
  cambios: ProgramacionActividadPeticion,
): string | null {
  const duraDistinto = cambios.duracion_dias !== undefined || cambios.tramos !== undefined;
  if (!duraDistinto || cambios.fecha_termino !== undefined) return null;
  if (fila.contratista === null) return 'Al guardar, el término se ajusta a la duración.';
  return fila.contratista !== undefined && fila.origenFechas === 'programa'
    ? `Asignada a ${fila.contratista}: su término no cambia con la duración; para moverlo hace falta una reprogramación.`
    : null;
}

/** Qué hace su arranque fijo, qué pasa si se le quita o por qué no se puede (§6). */
export function ayudaDelArranqueFijo(
  fila: FilaGantt,
  formulario: FormularioProgramacion,
): { readonly texto: string; readonly seQuita: boolean } {
  if (fila.contratista)
    return {
      texto: `Asignada a ${fila.contratista}: no se mueve sola; para moverla hace falta una reprogramación.`,
      seQuita: false,
    };
  if (fila.avancePct > 0)
    return { texto: 'Ya empezó: no se mueve con sus predecesoras.', seQuita: false };
  return {
    texto: formulario.arranqueFijo
      ? 'Empieza en su fecha aunque sus predecesoras terminen después.'
      : 'Al guardar vuelve a moverse con sus predecesoras. Si eso cambia alguna fecha, se enseña antes.',
    seQuita: true,
  };
}

/**
 * Lo que un rol de alcance `fechas` puede mandar: solo las fechas. El backend
 * rechaza con 403 una petición que traiga algo más, así que no se manda ni por
 * descuido (un campo que el formulario no mostró pero que difiere de la fila).
 */
export function soloFechas(
  cambios: ProgramacionActividadPeticion,
): ProgramacionActividadPeticion {
  const fechas: {
    -readonly [K in keyof ProgramacionActividadPeticion]: ProgramacionActividadPeticion[K];
  } = {};
  if ('fecha_inicio' in cambios) fechas.fecha_inicio = cambios.fecha_inicio;
  if ('fecha_termino' in cambios) fechas.fecha_termino = cambios.fecha_termino;
  return fechas;
}

export function hayCambios(cambios: ProgramacionActividadPeticion): boolean {
  return Object.keys(cambios).length > 0;
}

/**
 * Refs que no corresponden a ninguna actividad de la obra. El motor las
 * ignora al recalcular (§6, `refs_no_resueltas` en `POST
 * /obras/{id}/programa`), así que conviene avisar antes de guardar.
 */
export function refsDesconocidas(
  dependencias: readonly FormularioDependencia[],
  actividadesConocidas: ReadonlySet<string>,
): readonly string[] {
  const sueltas: string[] = [];
  for (const dependencia of dependencias) {
    const ref = dependencia.ref.trim();
    if (ref === '' || actividadesConocidas.has(ref) || sueltas.includes(ref)) continue;
    sueltas.push(ref);
  }
  return sueltas;
}

/**
 * Una actividad no puede depender de sí misma: sería un ciclo de largo 1 y el
 * backend responde 422 sin escribir (§6). Se detecta en el formulario para no
 * gastar el viaje.
 */
export function dependeDeSiMisma(
  actividadId: string,
  dependencias: readonly FormularioDependencia[],
): boolean {
  return dependencias.some((dependencia) => dependencia.ref.trim() === actividadId);
}
