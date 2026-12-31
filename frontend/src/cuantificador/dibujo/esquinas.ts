/**
 * En qué esquina de su losa va la píldora con su nombre: la primera de las cuatro que no se encime con piezas ni líneas (pegada a la esquina o un poco
 * más adentro, por lo que corre junto a los muros); si ninguna está libre, no hay lugar (`null`) (abajo a la derecha). Todo en la vista, como se ve: con el plano girado o en espejo, «abajo» sigue siendo abajo en la pantalla.
 */

import type { Punto } from './nodo';
import type { Caja } from './rotulos';

/** Hacia dónde queda la esquina: (x, y) con 1 = derecha o abajo, -1 = izquierda o arriba. */
export type Esquina = readonly [1 | -1, 1 | -1];

/** La de siempre va primera. */
export const ESQUINAS: readonly Esquina[] = [[1, 1], [-1, 1], [1, -1], [-1, -1]];

/** Píxeles entre la píldora de una losa y la esquina de su contorno: por dentro del muro. */
export const MARGEN_DE_ESQUINA = 18;

/** Más adentro: libra un castillo de la esquina o lo que corre pegado a los muros. */
const MARGENES = [MARGEN_DE_ESQUINA, 28, 40] as const;

/** Dónde quedó una píldora: su esquina y cuántos píxeles hacia adentro. */
export interface LugarDePildora {
  readonly esquina: Esquina;
  readonly margen: number;
}

export const LUGAR_DE_SIEMPRE: LugarDePildora = { esquina: ESQUINAS[0]!, margen: MARGEN_DE_ESQUINA };

/** La caja de la píldora en esa esquina: el vértice más salido hacia ella, metido `margen` hacia adentro. */
export function pildoraEnEsquina(anillo: readonly Punto[], [sx, sy]: Esquina, ancho: number, alto: number, margen: number): Caja {
  const peso = (p: Punto) => sx * p[0] + sy * p[1];
  const [x, y] = anillo.reduce((mejor, p) => (peso(p) > peso(mejor) ? p : mejor), anillo[0] as Punto);
  const x1 = sx === 1 ? x - margen - ancho : x + margen;
  const y1 = sy === 1 ? y - margen - alto : y + margen;
  return { x1, y1, x2: x1 + ancho, y2: y1 + alto };
}

/** ¿El tramo de `a` a `b` pasa por la caja? (Recorte de Liang y Barsky.) */
export function cruza(a: Punto, b: Punto, c: Caja): boolean {
  let desde = 0;
  let hasta = 1;
  const dx = b[0] - a[0];
  const dy = b[1] - a[1];
  for (const [p, q] of [[-dx, a[0] - c.x1], [dx, c.x2 - a[0]], [-dy, a[1] - c.y1], [dy, c.y2 - a[1]]] as const) {
    if (p === 0) {
      if (q < 0) return false;
    } else if (p < 0) desde = Math.max(desde, q / p);
    else hasta = Math.min(hasta, q / p);
  }
  return desde <= hasta;
}

export function esquinaLibre(
  anillo: readonly Punto[],
  ancho: number,
  alto: number,
  cajas: readonly Caja[],
  tramos: readonly (readonly [Punto, Punto])[],
): (LugarDePildora & { readonly caja: Caja }) | null {
  const en = ({ esquina, margen }: LugarDePildora) => ({ esquina, margen, caja: pildoraEnEsquina(anillo, esquina, ancho, alto, margen) });
  const libre = ESQUINAS.flatMap((esquina) => MARGENES.map((margen) => en({ esquina, margen }))).find(
    ({ caja }) => !cajas.some((c) => caja.x1 < c.x2 && caja.x2 > c.x1 && caja.y1 < c.y2 && caja.y2 > c.y1) && !tramos.some(([a, b]) => cruza(a, b, caja)),
  );
  return libre ?? null;
}
