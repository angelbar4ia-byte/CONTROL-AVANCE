/**
 * Filas del Gantt: **mapeo de presentación** de lo que devolvió la API.
 *
 * El contrato entrega el cronograma por dos puertas distintas (§11.2):
 *
 *   - `GET /obras/{id}/programa` → `ActividadProgramadaRespuesta`, con la
 *     programación capturada (`fecha_inicio`, `fecha_termino`), el frente, la
 *     etapa y el nivel. Es (C, S).
 *   - `GET /obras/{id}/ruta-critica` → `ActividadEnRutaRespuesta`, con lo que
 *     derivó el motor CPM: `inicio_temprano`/`fin_temprano`,
 *     `inicio_tardio`/`fin_tardio`, `holgura`, `desfase` y `es_critica`. Trae
 *     también las fechas capturadas y el resumen de cada frente. Es de **todos
 *     los roles**.
 *
 * Las dos traen la misma actividad vista desde distinto lado, así que el
 * Gantt trabaja contra una `FilaGantt` única y aquí se normalizan. **Nada se
 * calcula**: `es_critica`, `holgura` y `desfase` llegan resueltos del motor
 * (`domain/programacion/cpm.py`, §6) y esta capa solo los cambia de forma —
 * los decimales del contrato viajan como cadena y aquí se vuelven número
 * para poder pintarlos.
 *
 * Cuando el rol puede leer las dos, las filas se **fusionan**: la base es el
 * programa (que es quien sabe de etapa y nivel) y la ruta aporta las fechas
 * calculadas de las actividades que aún no tienen programación capturada.
 */

import type {
  ActividadEnRutaRespuesta,
  ActividadProgramadaRespuesta,
  DependenciaDTO,
  FrenteDelProgramaRespuesta,
  FrenteRespuesta,
  ProgramaObraRespuesta,
  QuitarArranquesFijosPeticion,
  RutaCriticaRespuesta,
  TramoDTO,
} from '@/api/generado/modelo';
import type { Tramo } from './tramos';

export interface FilaGantt {
  readonly actividadId: string;
  readonly descripcion: string;
  /** El suyo o, si no tiene, el de su etapa (§8.3). */
  readonly frenteId: string | null;
  /** El de su etapa: si `frenteId` es otro, la actividad trae uno propio. Solo en el programa. */
  readonly frenteDeEtapaId?: string | null;
  /** Solo lo trae el programa; la ruta crítica no expone etapa. */
  readonly etapaId: string | null;
  readonly nivelId: string | null;
  readonly nivel?: string | null;
  readonly etapa?: string | null;
  /** `YYYY-MM-DD` o `null` si la actividad todavía no tiene fechas. */
  readonly inicio: string | null;
  readonly fin: string | null;
  /** De dónde salieron las fechas de la barra. */
  readonly origenFechas: 'programa' | 'cpm' | 'sin_fecha';
  readonly duracionDias: number;
  readonly holguraDias: number | null;
  readonly desfaseDias: number | null;
  readonly esCritica: boolean;
  readonly bloqueada: boolean;
  /** 0–100 como lo guarda la BD (§7.6). */
  readonly avancePct: number;
  /** `null` cuando la fila vino solo de la ruta crítica, que no trae estatus. */
  readonly estatus: string | null;
  readonly dependencias: readonly DependenciaDTO[];
  /** Empieza en su fecha aunque sus predecesoras terminen después (§6). */
  readonly arranqueFijo?: boolean;
  /** Fechas límite del motor; solo existen si la ruta crítica alimentó la fila. */
  readonly inicioTardio: string | null;
  readonly finTardio: string | null;
  /** Interrupciones (§7.6); vacío = actividad continua. */
  readonly tramos: readonly Tramo[];
  /** Con cuántas se calculó la duración (0218). Sin dato, una. */
  readonly cuadrillas?: number;
  /** Quién la tiene asignada; `null` = nadie. Solo lo sabe la ruta: sin ella, no se dice. */
  readonly contratista?: string | null;
}

/**
 * En qué parte de la obra va: su nivel y su etapa. Un frente repite el mismo concepto en cada
 * nivel, y sin esto los castillos de planta baja y los de planta alta se leen iguales.
 */
export function lugarDe(fila: Pick<FilaGantt, 'nivel' | 'etapa'>): string {
  return [fila.nivel, fila.etapa].filter(Boolean).join(' · ');
}

/** Decimal del contrato (cadena) → número; `null` si no viene o no es finito. */
function aNumero(valor: string | number | null | undefined): number | null {
  if (valor === null || valor === undefined || valor === '') return null;
  const n = typeof valor === 'string' ? Number(valor) : valor;
  return Number.isFinite(n) ? n : null;
}

function aTramos(tramos: readonly TramoDTO[] | undefined): readonly Tramo[] {
  return (tramos ?? []).map((t) => ({
    duracionDias: aNumero(t.duracion_dias) ?? 0,
    offsetDias: aNumero(t.offset_dias) ?? 0,
  }));
}

function filaDePrograma(actividad: ActividadProgramadaRespuesta): FilaGantt {
  const tieneFechas = actividad.fecha_inicio !== null && actividad.fecha_termino !== null;
  return {
    actividadId: actividad.id,
    descripcion: actividad.descripcion ?? actividad.id,
    frenteId: actividad.frente_id ?? null,
    frenteDeEtapaId: actividad.frente_de_etapa_id ?? null,
    etapaId: actividad.etapa_id ?? null,
    nivelId: actividad.nivel_id ?? null,
    nivel: actividad.nivel_descripcion ?? null,
    etapa: actividad.etapa_descripcion ?? null,
    inicio: actividad.fecha_inicio ?? null,
    fin: actividad.fecha_termino ?? null,
    origenFechas: tieneFechas ? 'programa' : 'sin_fecha',
    duracionDias: aNumero(actividad.duracion_dias) ?? 0,
    holguraDias: aNumero(actividad.holgura),
    desfaseDias: aNumero(actividad.desfase),
    esCritica: actividad.es_critica,
    bloqueada: actividad.bloqueada,
    avancePct: aNumero(actividad.avance_pct) ?? 0,
    estatus: actividad.estatus,
    dependencias: actividad.dependencias,
    arranqueFijo: aNumero(actividad.inicio_dias) !== null,
    inicioTardio: null,
    finTardio: null,
    tramos: aTramos(actividad.tramos),
  };
}

function filaDeRuta(actividad: ActividadEnRutaRespuesta): FilaGantt {
  // Las capturadas mandan, como en el programa: quien solo lee la ruta ve las mismas barras.
  const inicio = actividad.fecha_inicio ?? null;
  const fin = actividad.fecha_termino ?? null;
  return {
    actividadId: actividad.actividad_id,
    descripcion: actividad.descripcion ?? actividad.actividad_id,
    frenteId: actividad.frente_id ?? null,
    etapaId: null,
    nivelId: null,
    nivel: actividad.nivel_descripcion ?? null,
    etapa: actividad.etapa_descripcion ?? null,
    inicio: inicio ?? actividad.inicio_temprano,
    fin: fin ?? actividad.fin_temprano,
    origenFechas: inicio !== null && fin !== null ? 'programa' : 'cpm',
    duracionDias: aNumero(actividad.duracion_dias) ?? 0,
    holguraDias: actividad.holgura,
    desfaseDias: actividad.desfase,
    esCritica: actividad.es_critica,
    bloqueada: actividad.bloqueada,
    avancePct: aNumero(actividad.avance_pct) ?? 0,
    estatus: null,
    dependencias: actividad.dependencias,
    arranqueFijo: aNumero(actividad.inicio_dias) !== null,
    inicioTardio: actividad.inicio_tardio,
    finTardio: actividad.fin_tardio,
    tramos: aTramos(actividad.tramos),
    cuadrillas: actividad.cuadrillas ?? 1,
    contratista: actividad.contratista ?? null,
  };
}

/** La fila como quedó al guardar. Lo que solo sabe el programa sigue siendo lo de antes. */
export function filaGuardada(antes: FilaGantt, guardada: ActividadEnRutaRespuesta): FilaGantt {
  const { frenteDeEtapaId, etapaId, nivelId, estatus } = antes;
  return { ...filaDeRuta(guardada), frenteDeEtapaId, etapaId, nivelId, estatus };
}

/**
 * Filas del Gantt a partir de lo que el rol pudo pedir.
 *
 * - Solo ruta (Residente, Super intendente) → las fechas capturadas y, donde no
 *   hay, las tempranas del motor.
 * - Solo programa → la programación capturada.
 * - Las dos (Supervisor, Control de obra) → el programa manda, y de la ruta
 *   se toman las fechas de las actividades sin programación y siempre lo que
 *   calcula el motor: fechas tardías, holgura, desfase y criticidad.
 */
export function construirFilas(
  programa: ProgramaObraRespuesta | null | undefined,
  ruta: RutaCriticaRespuesta | null | undefined,
): readonly FilaGantt[] {
  const deRuta = new Map<string, FilaGantt>();
  for (const actividad of ruta?.actividades ?? []) {
    deRuta.set(actividad.actividad_id, filaDeRuta(actividad));
  }

  if (!programa) return [...deRuta.values()];

  const filas: FilaGantt[] = [];
  for (const actividad of programa.actividades) {
    const base = filaDePrograma(actividad);
    const calculada = deRuta.get(base.actividadId);
    deRuta.delete(base.actividadId);

    if (!calculada) {
      filas.push(base);
      continue;
    }

    filas.push({
      ...base,
      inicio: base.inicio ?? calculada.inicio,
      fin: base.fin ?? calculada.fin,
      origenFechas: base.origenFechas === 'programa' ? 'programa' : calculada.origenFechas,
      // Lo recién calculado manda: lo que trae el programa es lo **guardado** en el
      // último recálculo, y con eso el atraso se quedaba congelado en pantalla.
      holguraDias: calculada.holguraDias,
      desfaseDias: calculada.desfaseDias,
      esCritica: calculada.esCritica,
      inicioTardio: calculada.inicioTardio,
      finTardio: calculada.finTardio,
      cuadrillas: calculada.cuadrillas ?? 1,
      contratista: calculada.contratista,
    });
  }

  // Lo que el motor conoce y el programa no devolvió no se descarta: es una
  // actividad real de la obra y esconderla dejaría un Gantt incompleto.
  filas.push(...deRuta.values());
  return filas;
}

/** El encabezado de un frente, como lo resolvió el servidor (§8.3). */
export interface ResumenDeFrente {
  readonly nActividades: number;
  readonly inicio: string | null;
  readonly fin: string | null;
  /** 0–100, ponderado por importe. */
  readonly avancePct: number;
  /** Quién lo lleva, en texto. `null` en lo que no tiene frente: no hay qué contratar. */
  readonly contratista: string | null;
}

export interface GrupoGantt {
  readonly clave: string;
  readonly titulo: string;
  readonly filas: readonly FilaGantt[];
  /** Cuántas de sus filas están en la ruta crítica (§6). */
  readonly nCriticas: number;
  /** Del frente completo, aunque un filtro esconda filas. Falta si no se pudo leer la ruta. */
  readonly resumen?: ResumenDeFrente | null;
  /** A cuántas se les puede quitar el arranque fijo. También del frente completo. */
  readonly nPorSoltar?: number;
}

const SIN_FRENTE = '__sin_frente__';

/**
 * A cuántas se les puede quitar el arranque fijo de una vez. Las asignadas y las que ya
 * empezaron lo conservan, porque no se mueven solas (§6).
 */
export function cuantasPorSoltar(filas: readonly FilaGantt[]): number {
  return filas.filter((f) => f.arranqueFijo && f.contratista === null && f.avancePct === 0).length;
}

/** El grupo como lo pide el servidor. */
export function alcanceDeGrupo(grupo: GrupoGantt): QuitarArranquesFijosPeticion {
  return grupo.clave === SIN_FRENTE ? { sin_frente: true } : { frente_id: grupo.clave };
}

/**
 * Agrupa por **frente**, y dentro del título se antepone la **etapa** que el
 * catálogo de frentes ya trae (`FrenteRespuesta.etapa`, §8.3).
 *
 * Se agrupa por frente porque así se contrata la obra (0045, 0046). La etapa y
 * el nivel de cada actividad son los encabezados que pone el Gantt adentro.
 *
 * El orden de los grupos es el del catálogo —`orden` y, si se repite, la clave,
 * como en «Frentes de obra»—; las filas dentro de cada grupo conservan el orden
 * en que llegaron del servidor, que es el del árbol de la obra (§7.4).
 *
 * `todas` son las de la obra cuando `filas` llega filtrada.
 */
export function agruparPorFrente(
  filas: readonly FilaGantt[],
  frentes: readonly FrenteRespuesta[],
  resumenes: readonly FrenteDelProgramaRespuesta[] = [],
  todas: readonly FilaGantt[] = filas,
): readonly GrupoGantt[] {
  const porId = new Map(frentes.map((frente) => [frente.id, frente]));
  const resumenDe = new Map(resumenes.map((r) => [r.frente_id ?? SIN_FRENTE, r]));
  const completos = porFrente(todas);

  const grupos: GrupoGantt[] = [];
  for (const [clave, delGrupo] of porFrente(filas)) {
    grupos.push({
      clave,
      titulo: tituloDeGrupo(clave, porId.get(clave)),
      filas: delGrupo,
      nCriticas: delGrupo.filter((fila) => fila.esCritica).length,
      resumen: aResumen(resumenDe.get(clave)),
      nPorSoltar: cuantasPorSoltar(completos.get(clave) ?? []),
    });
  }

  grupos.sort(
    (a, b) =>
      ordenDe(a.clave, porId) - ordenDe(b.clave, porId) ||
      (porId.get(a.clave)?.clave ?? '').localeCompare(porId.get(b.clave)?.clave ?? ''),
  );
  return grupos;
}

function porFrente(filas: readonly FilaGantt[]): ReadonlyMap<string, FilaGantt[]> {
  const agrupadas = new Map<string, FilaGantt[]>();
  for (const fila of filas) {
    const clave = fila.frenteId ?? SIN_FRENTE;
    const lista = agrupadas.get(clave);
    if (lista) lista.push(fila);
    else agrupadas.set(clave, [fila]);
  }
  return agrupadas;
}

function aResumen(frente: FrenteDelProgramaRespuesta | undefined): ResumenDeFrente | null {
  if (!frente) return null;
  return {
    nActividades: frente.n_actividades,
    inicio: frente.fecha_inicio,
    fin: frente.fecha_termino,
    avancePct: aNumero(frente.avance_pct) ?? 0,
    contratista: frente.frente_id === null ? null : quienLoLleva(frente.contratistas),
  };
}

function quienLoLleva(contratistas: readonly string[]): string {
  if (contratistas.length === 0) return 'Sin contratista';
  return `Contratista${contratistas.length === 1 ? '' : 's'}: ${contratistas.join(' · ')}`;
}

function tituloDeGrupo(clave: string, frente: FrenteRespuesta | undefined): string {
  if (clave === SIN_FRENTE) return 'Sin frente asignado';
  if (!frente) return 'Frente que no está en el catálogo';
  const etapa = frente.etapa ?? null;
  const titulo =
    etapa === null ? `${frente.clave} · ${frente.nombre}` : `${etapa} · ${frente.nombre}`;
  return frente.estatus === 'inactivo' ? `${titulo} (dado de baja)` : titulo;
}

/** Frentes desconocidos y el cajón "sin frente" van al final, en ese orden. */
function ordenDe(clave: string, porId: ReadonlyMap<string, FrenteRespuesta>): number {
  if (clave === SIN_FRENTE) return Number.MAX_SAFE_INTEGER;
  const frente = porId.get(clave);
  if (!frente) return Number.MAX_SAFE_INTEGER - 1;
  return frente.orden ?? 0;
}

/** Filtro de UI por texto sobre la descripción, sobre lo que ya llegó. */
export function filtrarPorTexto(
  filas: readonly FilaGantt[],
  texto: string,
): readonly FilaGantt[] {
  const aguja = texto.trim().toLowerCase();
  if (aguja === '') return filas;
  return filas.filter((fila) => fila.descripcion.toLowerCase().includes(aguja));
}

/** Solo las actividades que el motor marcó como críticas (§6). */
export function soloCriticas(filas: readonly FilaGantt[]): readonly FilaGantt[] {
  return filas.filter((fila) => fila.esCritica);
}

/** Solo las que el motor midió con atraso (§6). */
export function soloAtrasadas(filas: readonly FilaGantt[]): readonly FilaGantt[] {
  return filas.filter((fila) => fila.desfaseDias !== null && fila.desfaseDias > 0);
}

export interface ResumenPrograma {
  readonly nActividades: number;
  readonly nCriticas: number;
  readonly nConDesfase: number;
  readonly nSinFecha: number;
}

/**
 * Conteos para el encabezado. Son cuentas de lo ya recibido, no métricas
 * derivadas: el spec no define un agregado de obra sobre la ruta crítica y
 * aquí no se inventa uno.
 */
export function resumirPrograma(filas: readonly FilaGantt[]): ResumenPrograma {
  let nCriticas = 0;
  let nConDesfase = 0;
  let nSinFecha = 0;

  for (const fila of filas) {
    if (fila.esCritica) nCriticas += 1;
    if (fila.desfaseDias !== null && fila.desfaseDias > 0) nConDesfase += 1;
    if (fila.inicio === null || fila.fin === null) nSinFecha += 1;
  }

  return { nActividades: filas.length, nCriticas, nConDesfase, nSinFecha };
}
