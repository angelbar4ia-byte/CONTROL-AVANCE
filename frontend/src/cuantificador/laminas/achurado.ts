/**
 * El achurado de un muro por su material, en líneas de verdad recortadas a la figura (un `<pattern>` de SVG no llega igual al PDF). Las líneas salen
 * de una rejilla común a toda la lámina: donde dos muros se enciman, coinciden.
 */

import { camino, trazo, type Nodo, type Punto } from '../dibujo/nodo';
import type { Material } from '../dibujo/tramas';

/** Recorta la recta `punto + t·dir` a un polígono convexo. */
function recortar(anillo: readonly Punto[], p: Punto, d: Punto): [Punto, Punto] | null {
  let desde = -Infinity;
  let hasta = Infinity;
  const area = anillo.reduce((s, a, i) => s + a[0] * anillo[(i + 1) % anillo.length]![1] - anillo[(i + 1) % anillo.length]![0] * a[1], 0);
  const signo = area >= 0 ? 1 : -1;
  for (let i = 0; i < anillo.length; i += 1) {
    const a = anillo[i]!;
    const b = anillo[(i + 1) % anillo.length]!;
    // Normal hacia adentro del lado.
    const nx = -(b[1] - a[1]) * signo;
    const ny = (b[0] - a[0]) * signo;
    const num = nx * (p[0] - a[0]) + ny * (p[1] - a[1]);
    const den = nx * d[0] + ny * d[1];
    if (Math.abs(den) < 1e-9) {
      if (num < 0) return null;
    } else if (den > 0) desde = Math.max(desde, -num / den);
    else hasta = Math.min(hasta, -num / den);
  }
  if (!(hasta - desde > 1e-6)) return null;
  return [[p[0] + d[0] * desde, p[1] + d[1] * desde], [p[0] + d[0] * hasta, p[1] + d[1] * hasta]];
}

/** Las rectas a `grados` separadas `paso` que cruzan el polígono. */
function rectas(anillo: readonly Punto[], grados: number, paso: number): [Punto, Punto][] {
  const r = (grados * Math.PI) / 180;
  const d: Punto = [Math.cos(r), Math.sin(r)];
  const normal: Punto = [-d[1], d[0]];
  const q = anillo.map((p) => p[0] * normal[0] + p[1] * normal[1]);
  const salida: [Punto, Punto][] = [];
  for (let c = Math.ceil(Math.min(...q) / paso) * paso; c <= Math.max(...q); c += paso) {
    const t = recortar(anillo, [normal[0] * c, normal[1] * c], d);
    if (t) salida.push(t);
  }
  return salida;
}

const DIBUJO: Readonly<Record<Material, readonly { readonly grados: number; readonly paso: number }[]>> = {
  tabique: [{ grados: 45, paso: 12 }],
  cantera: [{ grados: 45, paso: 11 }, { grados: -45, paso: 11 }],
  sillar: [{ grados: 0, paso: 8 }, { grados: 90, paso: 22 }],
  block: [{ grados: 90, paso: 14 }],
  concreto: [{ grados: -45, paso: 24 }, { grados: -45, paso: 8.5 }],
};

export function achurado(anillo: readonly Punto[], material: Material): Nodo[] {
  const d = DIBUJO[material].flatMap((x) => rectas(anillo, x.grados, x.paso)).map((s) => camino(s)).join('');
  return d ? [trazo(d, `h-${material}`)] : [];
}
