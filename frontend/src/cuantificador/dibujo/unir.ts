/** Los tramos encimados de un mismo servicio se dibujan como una sola línea (el ducto y su cableado van por el mismo camino). */

import type { Punto } from './nodo';

/** `caminos` en metros. Devuelve segmentos sueltos: los colineales que se tocan o se enciman, fundidos en uno. */
export function unir(caminos: readonly (readonly Punto[])[]): [Punto, Punto][] {
  const rectas = new Map<string, { u: Punto; q: number; t: [number, number][] }>();
  for (const c of caminos) {
    for (let i = 1; i < c.length; i += 1) {
      let a = c[i - 1] as Punto;
      let b = c[i] as Punto;
      // Siempre en el mismo sentido, para que dos tramos trazados al revés caigan en la misma recta.
      if (a[0] > b[0] + 1e-6 || (Math.abs(a[0] - b[0]) < 1e-6 && a[1] > b[1])) [a, b] = [b, a];
      const l = Math.hypot(b[0] - a[0], b[1] - a[1]);
      if (l < 1e-3) continue;
      const u: Punto = [(b[0] - a[0]) / l, (b[1] - a[1]) / l];
      const q = a[0] * -u[1] + a[1] * u[0];
      const clave = `${Math.round(u[0] * 500)},${Math.round(u[1] * 500)},${Math.round(q * 100)}`;
      const recta = rectas.get(clave) ?? { u, q, t: [] };
      rectas.set(clave, recta);
      const s = a[0] * u[0] + a[1] * u[1];
      recta.t.push([s, s + l]);
    }
  }
  const salida: [Punto, Punto][] = [];
  for (const { u, q, t } of rectas.values()) {
    t.sort((x, y) => x[0] - y[0]);
    let [inicio, fin] = t[0] as [number, number];
    const meter = () => salida.push([[u[0] * inicio - u[1] * q, u[1] * inicio + u[0] * q], [u[0] * fin - u[1] * q, u[1] * fin + u[0] * q]]);
    for (const [a, b] of t.slice(1)) {
      if (a <= fin + 0.02) fin = Math.max(fin, b);
      else {
        meter();
        [inicio, fin] = [a, b];
      }
    }
    meter();
  }
  return salida;
}
