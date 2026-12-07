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
