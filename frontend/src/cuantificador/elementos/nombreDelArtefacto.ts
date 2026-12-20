/**
 * El nombre con que se identifica un artefacto (una plantilla de muro) en todo el Cuantificador: «Muro confinado tipo I · v2 · validada».
 *
 * Funciones puras. El nombre propio es el que le dio quien capturó la plantilla; aquí solo se le agrega lo que la distingue de sus
 * versiones (la versión y si está validada) y, aparte, su descriptor (tipo de muro y material). No se inventa nada: sale de la plantilla.
 */

export interface DatosDeArtefacto {
  /** La clave del artefacto en el catálogo (P3); sin ella el rótulo sigue siendo el de siempre. */
  readonly clave?: string | null;
  readonly nombre: string;
  readonly version: number;
  readonly validacion: string;
  readonly tipo?: string | null;
  readonly material?: string | null;
}

const TIPO: Readonly<Record<string, string>> = { confinado: 'Muro confinado', con_cadena: 'Muro con cadena', tabique: 'Muro de tabique' };

export function estadoDelArtefacto(a: Pick<DatosDeArtefacto, 'validacion'>): 'validada' | 'por validar' {
  return a.validacion === 'validada' ? 'validada' : 'por validar';
}

/** «Muro confinado tipo I · v2 · validada». */
export function nombreCompletoDelArtefacto(a: DatosDeArtefacto): string {
  return `${a.nombre} · v${a.version} · ${estadoDelArtefacto(a)}`;
}

/** «Muro confinado · Tabique rojo»: el tipo de muro y el material (si se conoce su nombre). */
export function descriptorDelArtefacto(a: Pick<DatosDeArtefacto, 'tipo' | 'material'>, nombreDelMaterial?: (clave: string) => string | undefined): string {
  const partes = [
    a.tipo ? (TIPO[a.tipo] ?? a.tipo) : null,
    a.material ? (nombreDelMaterial?.(a.material) ?? a.material.replace(/_/g, ' ')) : null,
  ].filter((x): x is string => Boolean(x));
  return partes.join(' · ');
}

/**
 * El rótulo de la paleta Construir al trazar: «Trazando con: MURO-CONF-01 · Muro confinado tipo I · v2 · validada · Planta baja · Obra gris».
 * La clave va primero (identifica al artefacto en el catálogo); un artefacto aún sin clave no la lleva. El nivel es el del muro o, si no, el de la hoja.
 */
export function rotuloDeTrazo(a: DatosDeArtefacto | null, nivel: string | null, etapa: string | null): string {
  if (a === null) return 'Trazando con: Sin plantilla';
  return `Trazando con: ${[a.clave?.trim() || null, nombreCompletoDelArtefacto(a), nivel ?? 'sin nivel', etapa ?? 'sin etapa'].filter((x): x is string => x !== null).join(' · ')}`;
}
