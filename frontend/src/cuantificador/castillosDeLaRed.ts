/**
 * Geometría de los clics sobre la red de muros para los castillos y para partir un tramo (fase 2.2).
 *
 * Los nodos y los tramos vienen del servidor (`GET /planos/{id}/red-de-muros`): un tramo va de su nodo inicial al final y su largo de nodo a nodo está en metros.
 * Aquí solo se traduce un clic (en unidades de plano) a «qué tramo y a cuántos metros de su nodo inicial»; el servidor valida (largo mínimo, vanos, revestimientos).
 */

export interface NodoDeClic {
  readonly id: string;
  readonly x: number;
  readonly y: number;
}

export interface TramoDeClic {
  readonly trazo_id: string;
  readonly nodo_ini_id: string;
  readonly nodo_fin_id: string;
  /** De nodo a nodo, en metros. */
  readonly largo_m: number;
}

export interface ClicSobreTramo {
  readonly trazoId: string;
  /** Metros desde el nodo inicial del tramo (a 3 decimales). */
  readonly distanciaM: number;
  readonly largoM: number;
  /** La proyección del clic sobre el tramo, en unidades de plano. */
  readonly punto: readonly [number, number];
}

/** El tramo más cercano al clic `p` dentro de `tolerancia` (unidades de plano) y a cuántos metros de su nodo inicial cae la proyección; `null` si ninguno está tan cerca. */
export function tramoBajoElClic(
  nodos: readonly NodoDeClic[],
  tramos: readonly TramoDeClic[],
  p: readonly [number, number],
  tolerancia: number,
): ClicSobreTramo | null {
  const porId = new Map(nodos.map((n) => [n.id, n]));
  let mejor: ClicSobreTramo | null = null;
  let distancia = Math.max(tolerancia, 0);
  for (const t of tramos) {
    const a = porId.get(t.nodo_ini_id);
    const b = porId.get(t.nodo_fin_id);
    if (!a || !b) continue;
    const dx = b.x - a.x;
    const dy = b.y - a.y;
    const largo2 = dx * dx + dy * dy;
    if (largo2 === 0) continue;
    const k = Math.min(Math.max(((p[0] - a.x) * dx + (p[1] - a.y) * dy) / largo2, 0), 1);
    const qx = a.x + dx * k;
    const qy = a.y + dy * k;
    const d = Math.hypot(p[0] - qx, p[1] - qy);
    if (d <= distancia) {
      distancia = d;
      mejor = { trazoId: t.trazo_id, distanciaM: Math.round(k * t.largo_m * 1000) / 1000, largoM: t.largo_m, punto: [qx, qy] };
    }
  }
  return mejor;
}

/** Lo que de un castillo importa para decir de dónde viene y dibujarlo (lo demás del servidor no hace falta aquí). */
export interface CastilloParaMostrar {
  readonly id: string;
  readonly elemento_ref: string;
  readonly origen: string;
  readonly suprimido: boolean;
  readonly movido: boolean;
  readonly tipo_a_mano?: boolean | null;
  readonly fuente?: string | null;
  readonly x?: number | null;
  readonly y?: number | null;
  readonly cargo_tramo_id?: string | null;
  readonly tramo_id?: string | null;
}

/**
 * De dónde viene un castillo, en palabras de obra: «Del artefacto», «De la hoja», «A mano», «Movido» o «Tipo cambiado» (los dos últimos juntos si se hicieron los dos). Nunca el
 * código interno de la regla que lo puso.
 */
export function origenDelCastillo(c: CastilloParaMostrar): string {
  if (c.origen === 'manual') return 'A mano';
  const cambios = [c.movido ? 'Movido' : null, c.tipo_a_mano ? 'Tipo cambiado' : null].filter((x): x is string => x !== null);
  if (cambios.length > 0) return cambios.join(' · ');
  return c.fuente === 'artefacto' ? 'Del artefacto' : 'De la hoja';
}

const ES_CAMBIADO = (c: CastilloParaMostrar) => c.origen !== 'manual' && (c.movido || c.tipo_a_mano === true);

/** «4 castillos: 3 del artefacto, 1 cambiado» (los quitados no cuentan como castillos; se dicen aparte). */
export function resumenDeCastillos(castillos: readonly CastilloParaMostrar[]): string {
  const vivos = castillos.filter((c) => !c.suprimido);
  const quitados = castillos.length - vivos.length;
  const cambiados = vivos.filter(ES_CAMBIADO).length;
  const resto = vivos.filter((c) => !ES_CAMBIADO(c));
  const partes = [
    [resto.filter((c) => c.origen !== 'manual' && c.fuente === 'artefacto').length, 'del artefacto', 'del artefacto'],
    [resto.filter((c) => c.origen !== 'manual' && c.fuente !== 'artefacto').length, 'de la hoja', 'de la hoja'],
    [resto.filter((c) => c.origen === 'manual').length, 'a mano', 'a mano'],
    [cambiados, 'cambiado', 'cambiados'],
    [quitados, 'quitado', 'quitados'],
  ] as const;
  const dichas = partes.filter(([n]) => n > 0).map(([n, uno, varios]) => `${n} ${n === 1 ? uno : varios}`);
  const total = `${vivos.length} ${vivos.length === 1 ? 'castillo' : 'castillos'}`;
  return dichas.length === 0 ? total : `${total}: ${dichas.join(', ')}`;
}

/** Los castillos que carga un muro (el tramo al que se les resta el ancho). */
export function castillosDelMuro<T extends CastilloParaMostrar>(castillos: readonly T[], trazoId: string): T[] {
  return castillos.filter((c) => (c.cargo_tramo_id ?? c.tramo_id) === trazoId);
}

/** El tipo de cada castillo, legible en la planta sin abrir nada («K-2»); el elegido va entre corchetes. */
export function etiquetasDeCastillos(
  castillos: readonly CastilloParaMostrar[],
  elegido: string | null,
): { readonly tipo: 'longitud'; readonly punto: readonly [number, number]; readonly texto: string }[] {
  return castillos
    .filter((c) => !c.suprimido && c.x != null && c.y != null)
    .map((c) => ({ tipo: 'longitud' as const, punto: [c.x as number, c.y as number] as const, texto: c.id === elegido ? `[${c.elemento_ref}]` : c.elemento_ref }));
}

/** El castillo más cercano al clic dentro de `tolerancia` (unidades de plano); `null` si ninguno está tan cerca. Los quitados no se eligen en la planta. */
export function castilloBajoElClic<T extends CastilloParaMostrar>(castillos: readonly T[], p: readonly [number, number], tolerancia: number): T | null {
  let mejor: T | null = null;
  let distancia = Math.max(tolerancia, 0);
  for (const c of castillos) {
    if (c.suprimido || c.x == null || c.y == null) continue;
    const d = Math.hypot(p[0] - c.x, p[1] - c.y);
    if (d <= distancia) {
      distancia = d;
      mejor = c;
    }
  }
  return mejor;
}
