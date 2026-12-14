/**
 * Las pestañas del panel lateral del Cuantificador, como datos.
 *
 * Antes eran nueve `<button>` (hoy diez, en el orden del modelo: Planos, Árbol, Presupuesto, Trazos, Mediciones, Espacios, Elementos, Artefacto, Paramétrico y Trabajos) escritos a mano dentro de `Cuantificador.tsx`; ahora una tabla dice cuáles hay,
 * en qué orden, con qué etiqueta, quién las ve y qué contador llevan. Los ids (`pestana-*`, `panel-*`), los
 * roles y los textos no cambian: los E2E buscan las pestañas por nombre y por esos ids.
 */

export type Pestana =
  | 'presupuesto'
  | 'planos'
  | 'mediciones'
  | 'trazos'
  | 'espacios'
  | 'elementos'
  | 'trabajos'
  | 'arbol'
  | 'artefacto'
  | 'parametrico'
  | 'solicitud';

/** La matriz interna de un concepto que se está midiendo (nervaduras, trabes…). */
export interface MatrizActiva {
  readonly id: string;
  readonly clave: string;
  readonly unidad: string | null;
}

/** Lo que decide qué pestañas se ofrecen. */
export interface PermisosDePestanas {
  /** Trabajos: el costo de una cuadrilla es del catálogo de costos (Control de obra, Super intendente y Costos). */
  readonly puedeVerTrabajos: boolean;
  /** Árbol: el peso de un elemento cambia cantidades de presupuesto (Control de obra y Costos). */
  readonly puedePonerPeso: boolean;
  /** Solicitud: el residente marca sobre el plano lo que cambia o crece (D-660, S2). Solo él solicita. */
  readonly puedeSolicitar?: boolean;
}

/** Los números que acompañan a algunas etiquetas. */
export interface ContadoresDePestanas {
  readonly planos: number;
  readonly mediciones: number;
  readonly trazos: number;
  readonly trabajos: number;
}

export interface DefinicionDePestana {
  readonly clave: Pestana;
  readonly etiqueta: string;
  readonly visible: (permisos: PermisosDePestanas) => boolean;
  readonly contador?: (contadores: ContadoresDePestanas) => number;
}

/** En el orden en que se muestran. */
export const PESTANAS: readonly DefinicionDePestana[] = [
  { clave: 'planos', etiqueta: 'Planos', visible: () => true, contador: (c) => c.planos },
  { clave: 'arbol', etiqueta: 'Árbol', visible: (p) => p.puedePonerPeso },
  { clave: 'presupuesto', etiqueta: 'Presupuesto', visible: () => true },
  { clave: 'trazos', etiqueta: 'Trazos', visible: () => true, contador: (c) => c.trazos },
  { clave: 'mediciones', etiqueta: 'Mediciones', visible: () => true, contador: (c) => c.mediciones },
  { clave: 'espacios', etiqueta: 'Espacios', visible: () => true },
  { clave: 'elementos', etiqueta: 'Elementos', visible: () => true },
  { clave: 'artefacto', etiqueta: 'Artefacto', visible: () => true },
  { clave: 'parametrico', etiqueta: 'Paramétrico', visible: () => true },
  { clave: 'trabajos', etiqueta: 'Trabajos', visible: (p) => p.puedeVerTrabajos, contador: (c) => c.trabajos },
  { clave: 'solicitud', etiqueta: 'Solicitud', visible: (p) => p.puedeSolicitar === true },
];

/** Las pestañas que ve quien tiene estos permisos, en orden. */
export function pestanasVisibles(permisos: PermisosDePestanas): readonly DefinicionDePestana[] {
  return PESTANAS.filter((p) => p.visible(permisos));
}

/**
 * La pestaña cuyo cuerpo se muestra. Una pestaña recordada que este rol no ve (la memoria es por obra, no por
 * persona) cae en Presupuesto, igual que antes de convertirlas en tabla.
 */
export function pestanaEfectiva(pestana: Pestana, permisos: PermisosDePestanas): Pestana {
  const def = PESTANAS.find((p) => p.clave === pestana);
  return def && def.visible(permisos) ? pestana : 'presupuesto';
}
