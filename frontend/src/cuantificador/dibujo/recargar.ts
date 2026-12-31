/** Dónde se dibuja un mueble o una salida de muro: contra la cara del muro más cercano. El punto que cuenta no se mueve, solo el dibujo. */

import type { Punto } from './nodo';

/** Un tramo recto de muro (su eje de cuerpo, en metros) con su grosor. */
export interface Muro {
  readonly a: Punto;
  readonly b: Punto;
  readonly e: number;
}

export interface Recargado {
  /** El centro de la espalda de la pieza, sobre la cara del muro. */
  readonly p: Punto;
  /** El giro para que `+y` mire hacia el cuarto, en grados. */
  readonly g: number;
  /** La normal de la cara, hacia el cuarto. */
  readonly n: Punto;
}

/**
 * `ancho` y `fondo`: lo que ocupa la pieza; `alcance`: hasta dónde busca un muro, desde su cara. Un muro que cierra el rincón la empuja a lo largo del suyo.
 * `null` si no hay muro cerca: se dibuja centrada en su punto.
 */
export function recargar(p: Punto, muros: readonly Muro[], ancho: number, fondo: number, alcance: number): Recargado | null {
  let mejor: { distancia: number; m: Muro; u: Punto; s: number; lado: 1 | -1 } | null = null;
  for (const m of muros) {
    const dx = m.b[0] - m.a[0];
    const dy = m.b[1] - m.a[1];
    const l = Math.hypot(dx, dy);
    if (l < 1e-6) continue;
    const u: Punto = [dx / l, dy / l];
    const s = (p[0] - m.a[0]) * u[0] + (p[1] - m.a[1]) * u[1];
    const q = -(p[0] - m.a[0]) * u[1] + (p[1] - m.a[1]) * u[0];
    if (s < 0 || s > l) continue;
    const distancia = Math.abs(q) - m.e / 2;
    if (distancia < alcance && (mejor === null || distancia < mejor.distancia)) mejor = { distancia, m, u, s, lado: q >= 0 ? 1 : -1 };
  }
  if (mejor === null) return null;
  const { m, u, s, lado } = mejor;
  const nn: Punto = [-u[1] * lado, u[0] * lado];
  let x = m.a[0] + u[0] * s + nn[0] * (m.e / 2);
  let y = m.a[1] + u[1] * s + nn[1] * (m.e / 2);
  for (const o of muros) {
    if (o === m) continue;
    const ou: Punto = [o.b[0] - o.a[0], o.b[1] - o.a[1]];
    const ol = Math.hypot(ou[0], ou[1]);
    if (ol < 1e-6 || Math.abs(ou[0] * u[0] + ou[1] * u[1]) / ol > 0.1) continue;
    const alto = [o.a, o.b].map((q) => (q[0] - x) * nn[0] + (q[1] - y) * nn[1]);
    if (Math.max(...alto) < 0.05 || Math.min(...alto) > fondo - 0.05) continue;
    const t = (o.a[0] - x) * u[0] + (o.a[1] - y) * u[1];
    const falta = ancho / 2 - (Math.abs(t) - o.e / 2);
    if (falta > 0 && Math.abs(t) < ancho / 2 + o.e / 2) {
      x -= Math.sign(t) * falta * u[0];
      y -= Math.sign(t) * falta * u[1];
    }
  }
  return { p: [x, y], g: (Math.atan2(nn[1], nn[0]) * 180) / Math.PI - 90, n: nn };
}
