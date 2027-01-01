/** El rótulo de la planta en un renglón, el que va debajo de ella: nombre, escala, barra y, si toca, «Ejes propuestos». */

import { rect, type Nodo } from '../dibujo/nodo';

import type { EntradaDeLamina } from './alb';
import { t } from './hoja';
import { anchoDe } from './letra';
import type { CajaDeRotulo } from './lugares';
import { unidadesPorMetroEn } from './papel';

const ROTULO = { alto: 40, barra: 240, aire: 30 } as const;

/** `(x, base)`: donde empieza el renglón y su línea base. La caja es lo que ocupa. */
export function rotuloEnRenglon(x: number, base: number, e: EntradaDeLamina, escala: number): { nodos: Nodo[]; caja: CajaDeRotulo } {
  const k = unidadesPorMetroEn(escala);
  const largo = [2, 1, 0.5, 0.2].find((m) => m * k <= ROTULO.barra) ?? 0.2;
  const nivel = e.datos.cajetin.nivel?.split(' · ')[0] ?? '';
  const nombre = (/^planta\b/i.test(nivel) ? nivel : `Planta ${nivel}`).trim().toUpperCase();
  const s: Nodo[] = [t(x, base, nombre, 30, { peso: 600 })];
  let cx = x + anchoDe(nombre, 30, 600) + ROTULO.aire;
  const escrito = `Escala 1:${escala}`;
  s.push(t(cx, base, escrito, 22), t((cx += anchoDe(escrito, 22) + ROTULO.aire), base, '0', 20));
  cx += anchoDe('0', 20) + 8;
  s.push(rect(cx, base - 12, (largo * k) / 2, 10, 'lleno'), rect(cx, base - 12, largo * k, 10, 'p18'));
  const metros = `${largo} m`;
  s.push(t((cx += largo * k + 8), base, metros, 20));
  cx += anchoDe(metros, 20);
  if (e.datos.ejes_propuestos) {
    s.push(t(cx + ROTULO.aire, base, 'Ejes propuestos', 22, { peso: 600 }));
    cx += ROTULO.aire + anchoDe('Ejes propuestos', 22, 600);
  }
  return { nodos: s, caja: { x1: x, y1: base - ROTULO.alto + 10, x2: cx, y2: base + 10 } };
}
