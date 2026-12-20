/**
 * Manera 3 de medir «por elemento» (Presupuesto como catálogo guía, fase P2).
 *
 * En la pestaña Elementos se elige el elemento a trazar; en Presupuesto se elige el concepto (o su matriz) y se traza en el plano. El trazo
 * queda ligado al elemento, a la partida y al concepto. El **concepto** es la descripción y utilización del elemento en el presupuesto; solo
 * se puede trazar con un concepto que tome del elemento (relacionar uno nuevo es otra cosa). Funciones puras: lo que la pantalla decide.
 */

export interface ElementoATrazar {
  readonly id: string;
  readonly clave: string;
  readonly nombre?: string;
  readonly tipo: string;
}

/** Los conceptos que toman del elemento (`GET /elementos-parametricos/{id}/conceptos`): lo mínimo. */
export interface ConceptoDelElemento {
  readonly concepto_id: string;
  readonly clave: string;
  readonly descripcion: string;
}

/** Lo que está elegido en Presupuesto: la partida y, si se midió una matriz suya, la matriz. */
export interface ConceptoElegido {
  readonly actividadId: string;
  readonly conceptoId: string | null;
  readonly matrizId: string | null;
}

export type EstadoDelTrazoPorElemento =
  | { readonly tipo: 'sin_concepto' }
  | { readonly tipo: 'ajeno'; readonly clave: string }
  | { readonly tipo: 'listo'; readonly conceptoId: string; readonly clave: string; readonly descripcion: string; readonly actividadId: string; readonly enMatriz: boolean };

/**
 * Qué falta (o qué hay) para trazar el elemento con lo que se eligió en Presupuesto. La matriz manda sobre el concepto de la partida cuando es
 * del elemento; si no lo es pero el concepto sí, se traza con el concepto. Sin conceptos que tomen del elemento, ninguno es válido.
 */
export function estadoDelTrazoPorElemento(
  conceptosDelElemento: readonly ConceptoDelElemento[],
  elegido: ConceptoElegido | null,
  claveDelElegido: string | null = null,
): EstadoDelTrazoPorElemento {
  if (elegido === null) return { tipo: 'sin_concepto' };
  const porId = new Map(conceptosDelElemento.map((c) => [c.concepto_id, c]));
  const matriz = elegido.matrizId !== null ? porId.get(elegido.matrizId) : undefined;
  if (matriz) return { tipo: 'listo', conceptoId: matriz.concepto_id, clave: matriz.clave, descripcion: matriz.descripcion, actividadId: elegido.actividadId, enMatriz: true };
  const concepto = elegido.conceptoId !== null ? porId.get(elegido.conceptoId) : undefined;
  if (concepto) return { tipo: 'listo', conceptoId: concepto.concepto_id, clave: concepto.clave, descripcion: concepto.descripcion, actividadId: elegido.actividadId, enMatriz: false };
  return { tipo: 'ajeno', clave: claveDelElegido ?? '' };
}

export type TonoDelRotulo = 'listo' | 'falta' | 'ajeno';

/** El rótulo de la paleta Construir: qué elemento y qué concepto se está trazando. */
export function rotuloDeElemento(
  elemento: Pick<ElementoATrazar, 'clave' | 'nombre'>,
  estado: EstadoDelTrazoPorElemento,
  version: number | null,
): { readonly texto: string; readonly tono: TonoDelRotulo } {
  const elem = `Elemento ${elemento.clave}${elemento.nombre ? ` · ${elemento.nombre}` : ''}`;
  if (estado.tipo === 'sin_concepto') return { texto: `Trazando: ${elem} · falta elegir el concepto en Presupuesto`, tono: 'falta' };
  if (estado.tipo === 'ajeno') {
    return { texto: `Trazando: ${elem} · el concepto ${estado.clave || 'elegido'} no toma de este elemento`, tono: 'ajeno' };
  }
  return { texto: `Trazando: ${elem} · Concepto ${estado.clave}${version !== null ? ` · v${version}` : ''}`, tono: 'listo' };
}

/** Lo que se avisa al intentar trazar sin que haya un concepto válido; `null` si se puede trazar. */
export function avisoDeTrazoPorElemento(elemento: Pick<ElementoATrazar, 'clave'>, estado: EstadoDelTrazoPorElemento): string | null {
  if (estado.tipo === 'listo') return null;
  if (estado.tipo === 'sin_concepto') {
    return `Antes de trazar ${elemento.clave}, elige en Presupuesto el concepto que mide (los marcados con la raya verde son los suyos).`;
  }
  return `El concepto ${estado.clave || 'elegido'} no toma nada de ${elemento.clave}: elige uno de los marcados con la raya verde. Relacionar un concepto nuevo con el elemento es otra cosa.`;
}

/** Los ids de los conceptos que toman del elemento, para marcar sus filas en la tabla. */
export function idsDeConceptosDelElemento(conceptos: readonly ConceptoDelElemento[]): ReadonlySet<string> {
  return new Set(conceptos.map((c) => c.concepto_id));
}
