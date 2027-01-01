/** Las partes de cualquier lámina: el marco, el cajetín, las tablas y los textos. Puro: entran datos, salen nodos. */

import type { LaminasRespuesta } from '@/api/generado/modelo';

import { camino, circulo, g, linea, n, rect, texto, trazo, type Nodo } from '../dibujo/nodo';

import { achurado } from './achurado';
import { LETRA_MINIMA, partir, type Peso } from './letra';
import { PAPELES, U, type Papel } from './papel';

export interface OpcionesDeTexto {
  readonly peso?: Peso;
  readonly ancla?: 'start' | 'middle' | 'end';
  readonly clase?: string;
  readonly gira?: number;
}

/** Un texto; ninguno baja de 2 mm. */
export function t(x: number, y: number, contenido: string, tam: number, o: OpcionesDeTexto = {}): Nodo {
  return texto(x, y, contenido, {
    'font-size': Math.max(tam, LETRA_MINIMA),
    'font-weight': o.peso === 600 ? 'bold' : 'normal',
    ...(o.ancla ? { 'text-anchor': o.ancla } : {}),
    ...(o.clase ? { className: o.clase } : {}),
    ...(o.gira ? { transform: `rotate(${o.gira} ${n(x)} ${n(y)})` } : {}),
  });
}

export interface Caja {
  readonly x: number;
  readonly y: number;
  readonly ancho: number;
  readonly alto: number;
}

export const MARGEN = 8 * U;

export function medidasDeLaHoja(papel: Papel): { W: number; H: number; cajetin: Caja; dibujo: Caja } {
  const W = PAPELES[papel].ancho * U;
  const H = PAPELES[papel].alto * U;
  const ancho = papel === 'doble_carta' ? 580 : 760;
  const cajetin = { x: W - MARGEN - ancho, y: MARGEN, ancho, alto: H - 2 * MARGEN };
  return { W, H, cajetin, dibujo: { x: MARGEN, y: MARGEN, ancho: cajetin.x - MARGEN, alto: cajetin.alto } };
}

// ── Cajetín ────────────────────────────────────────────────────────────────────────────────────────

export interface DatosDelCajetin {
  readonly datos: LaminasRespuesta;
  readonly papel: Papel;
  /** «1:50». */
  readonly escala: string;
  readonly fecha: string;
  readonly clave: string;
  readonly titulo: string;
  readonly contenido: readonly string[];
  readonly numero: number;
  readonly total: number;
  /** El norte como se ve en la hoja (grados en el sentido del reloj desde arriba); `null`: sin capturar. */
  readonly norte: number | null;
}

function norte(x: number, y: number, r: number, grados: number | null): Nodo[] {
  if (grados === null) return [circulo(x, y, r, 'p18'), t(x, y + 8, '?', 28, { ancla: 'middle' })];
  return [
    g({ transform: `translate(${n(x)} ${n(y)}) rotate(${n(grados)})` }, [
      circulo(0, 0, r, 'p18'),
      trazo(camino([[0, -r], [r * 0.34, r * 0.72], [0, r * 0.4]], true), 'lleno'),
      trazo(camino([[0, -r], [-r * 0.34, r * 0.72], [0, r * 0.4]], true), 'p18'),
    ]),
    t(x + (r + 24) * Math.sin((grados * Math.PI) / 180), y - (r + 24) * Math.cos((grados * Math.PI) / 180) + 9, 'N', 28, { ancla: 'middle', peso: 600 }),
  ];
}

export function cajetin(d: DatosDelCajetin): Nodo[] {
  const { W, H, cajetin: c } = medidasDeLaHoja(d.papel);
  const k = d.datos.cajetin;
  const x = c.x + 40;
  const util = c.ancho - 80;
  const s: Nodo[] = [rect(MARGEN, MARGEN, W - 2 * MARGEN, H - 2 * MARGEN, 'p50'), linea(c.x, c.y, c.x, c.y + c.alto, 'p35')];
  let y = c.y;
  const raya = (en: number) => s.push(linea(c.x, en, c.x + c.ancho, en, 'p25'));
  const parrafo = (contenido: string, tam: number, peso: Peso = 400, maximo = 2) => {
    for (const r of partir(contenido, tam, util, peso).slice(0, maximo)) {
      y += tam * 1.15;
      s.push(t(x, y, r, tam, { peso }));
    }
  };

  y += 30;
  parrafo(k.organizacion, 42, 600, 3);
  y += 36;
  raya(y);
  for (const [rotulo, valor] of [['Proyecto', k.proyecto], ['Obra', k.obra], ['Prototipo', k.prototipo], ['Nivel', k.nivel]] as const) {
    y += 34;
    s.push(t(x, y, rotulo, 20, { clase: 'gris-t' }));
    parrafo(valor ?? 'Sin capturar', 26, 600);
  }
  y += 30;
  raya(y);

  s.push(...norte(x + 75, y + 135, 62, d.norte));
  if (d.norte === null) s.push(t(x + 75, y + 235, 'Sin norte', 20, { ancla: 'middle', clase: 'gris-t' }));
  const celdas = [['Escala', d.escala], ['Cotas', 'metros'], ['Papel', PAPELES[d.papel].nombre], ['Fecha', d.fecha]] as const;
  celdas.forEach(([rotulo, valor], i) => {
    const cx = x + 180 + (i % 2) * ((util - 180) / 2);
    const cy = y + 70 + Math.floor(i / 2) * 95;
    s.push(t(cx, cy, rotulo, 20, { clase: 'gris-t' }), t(cx, cy + 34, valor, 26, { peso: 600 }));
  });
  y += 260;
  raya(y);

  y += 48;
  s.push(t(x, y, 'Revisiones', 28, { peso: 600 }));
  y += 40;
  s.push(t(x, y, 'Fecha', 20, { clase: 'gris-t' }), t(x + 170, y, 'Qué es', 20, { clase: 'gris-t' }));
  y += 14;
  s.push(linea(x, y, x + util, y, 'fino'));
  y += 30;
  s.push(t(x, y, d.fecha, 22), t(x + 170, y, 'Borrador', 22, { peso: 600 }));
  if (k.generado_por) {
    for (const r of partir(`Generó ${k.generado_por}`, 20, util - 170).slice(0, 2)) {
      y += 26;
      s.push(t(x + 170, y, r, 20));
    }
  }
  y += 30;
  raya(y);
  for (const rotulo of ['Elaboró', 'Revisó', 'Autorizó']) {
    y += 62;
    s.push(t(x, y, rotulo, 20, { clase: 'gris-t' }), linea(x + 110, y + 4, x + util, y + 4, 'fino'));
  }
  y += 40;
  raya(y);

  // De abajo hacia arriba: el sello, la clave y el contenido.
  const pie = c.y + c.alto;
  const sello = 150;
  s.push(rect(c.x, pie - sello, c.ancho, sello, 'lleno'));
  s.push(t(c.x + c.ancho / 2, pie - sello + 70, 'BORRADOR', 46, { peso: 600, ancla: 'middle', clase: 'blanco-t' }));
  s.push(t(c.x + c.ancho / 2, pie - sello + 115, 'No construir con esta lámina', 24, { ancla: 'middle', clase: 'blanco-t' }));
  const claveY = pie - sello - 80;
  s.push(t(x, claveY, d.clave, 130, { peso: 600 }), t(x, claveY + 50, `${d.numero} de ${d.total}`, 26));
  raya(claveY - 150);
  s.push(t(x, claveY - 120, 'Lámina', 20, { clase: 'gris-t' }));

  y += 34;
  s.push(t(x, y, 'Contenido', 20, { clase: 'gris-t' }));
  parrafo(d.titulo, 36, 600);
  y += 8;
  for (const punto of d.contenido) {
    if (y + 30 > claveY - 160) break;
    y += 30;
    s.push(circulo(x + 6, y - 8, 4, 'lleno'), t(x + 22, y, punto, 22));
  }
  return s;
}

// ── Tablas ─────────────────────────────────────────────────────────────────────────────────────────

export interface Columna {
  readonly titulo: string;
  /** Unidades; las que no lo dicen se reparten lo que sobra. */
  readonly ancho?: number;
  readonly derecha?: boolean;
}

export type Celda =
  | string
  | { readonly muestra: 'castillo' | 'tabique' | 'cantera' | 'sillar' | 'block' | 'concreto' | null }
  /** Una figura o un símbolo; `(x, y)` es la esquina de arriba a la izquierda de la celda. */
  | { readonly dibujo: (x: number, y: number) => readonly Nodo[]; readonly alto?: number };

export interface Tabla {
  readonly titulo: string;
  readonly columnas: readonly Columna[];
  readonly filas: readonly (readonly Celda[])[];
  /** Si no hay filas. */
  readonly vacia: string;
}

const TAM = 22;
const RENGLON = 28;

/** Una columna de letra después de una de cifras (alineada a la derecha) se separa: si no, casi se tocan. */
const sangriaDe = (tabla: Tabla, i: number): number => (!tabla.columnas[i]!.derecha && tabla.columnas[i - 1]?.derecha ? 24 : 0);

function altosDeFila(tabla: Tabla, anchos: readonly number[]): { alto: number; renglones: string[][] }[] {
  return tabla.filas.map((fila) => {
    const renglones = fila.map((celda, i) => (typeof celda === 'string' ? partir(celda, TAM, anchos[i]! - 16 - sangriaDe(tabla, i)) : []));
    const dibujos = fila.map((c) => (typeof c !== 'string' && 'dibujo' in c ? (c.alto ?? 0) : 0));
    return { alto: Math.max(Math.max(1, ...renglones.map((r) => r.length)) * RENGLON + 12, ...dibujos), renglones };
  });
}

export function anchosDe(tabla: Tabla, ancho: number): number[] {
  const fijo = tabla.columnas.reduce((s, c) => s + (c.ancho ?? 0), 0);
  const libres = tabla.columnas.filter((c) => c.ancho === undefined).length || 1;
  return tabla.columnas.map((c) => c.ancho ?? (ancho - fijo) / libres);
}

/** La tabla desde `y`, hasta donde quepa antes de `hasta`: lo que no cupo regresa en `resto`. */
export function dibujaTabla(tabla: Tabla, x: number, y: number, ancho: number, hasta: number): { nodos: Nodo[]; yFin: number; resto: Tabla | null } {
  const anchos = anchosDe(tabla, ancho);
  const filas = altosDeFila(tabla, anchos);
  // Los títulos de columna que no caben en un renglón se parten hacia arriba.
  const titulos = tabla.columnas.map((c, i) => partir(c.titulo, 20, anchos[i]! - 8 - sangriaDe(tabla, i)));
  const deMas = (Math.max(1, ...titulos.map((r) => r.length)) - 1) * 24;
  const cabeza = 44 + 40 + deMas;
  const primera = filas[0]?.alto ?? RENGLON + 12;
  if (y + cabeza + primera > hasta) return { nodos: [], yFin: y, resto: tabla };
  const s: Nodo[] = [t(x, y + 30, tabla.titulo, 30, { peso: 600 })];
  let yy = y + 70 + deMas;
  let cx = x;
  tabla.columnas.forEach((c, i) => {
    titulos[i]!.forEach((r, k) => {
      const ay = yy - (titulos[i]!.length - 1 - k) * 24;
      s.push(t(c.derecha ? cx + anchos[i]! - 8 : cx + 4 + sangriaDe(tabla, i), ay, r, 20, { clase: 'gris-t', ...(c.derecha ? { ancla: 'end' as const } : {}) }));
    });
    cx += anchos[i]!;
  });
  yy += 12;
  s.push(linea(x, yy, x + ancho, yy, 'p25'));
  if (tabla.filas.length === 0) {
    s.push(t(x + 4, yy + 32, tabla.vacia, TAM, { clase: 'gris-t' }));
    return { nodos: s, yFin: yy + 48, resto: null };
  }
  let i = 0;
  for (; i < filas.length; i += 1) {
    const { alto, renglones } = filas[i]!;
    if (yy + alto > hasta) break;
    cx = x;
    tabla.filas[i]!.forEach((celda, j) => {
      const columna = tabla.columnas[j]!;
      if (typeof celda === 'string') {
        renglones[j]!.forEach((r, k) => {
          const ax = columna.derecha ? cx + anchos[j]! - 8 : cx + 4 + sangriaDe(tabla, j);
          s.push(t(ax, yy + 30 + k * RENGLON, r, TAM, { ...(columna.derecha ? { ancla: 'end' as const } : {}), ...(j === 0 ? { peso: 600 as const } : {}) }));
        });
      } else if ('dibujo' in celda) s.push(...celda.dibujo(cx, yy));
      else if (celda.muestra === 'castillo') s.push(rect(cx + 14, yy + 10, 24, 24, 'k-pieza'));
      else {
        const cuadro: [number, number][] = [[cx + 4, yy + 9], [cx + 58, yy + 9], [cx + 58, yy + 34], [cx + 4, yy + 34]];
        if (celda.muestra) s.push(...achurado(cuadro, celda.muestra));
        s.push(trazo(camino(cuadro, true), 'p18'));
      }
      cx += anchos[j]!;
    });
    yy += alto;
    s.push(linea(x, yy, x + ancho, yy, 'tenue'));
  }
  return { nodos: s, yFin: yy + 10, resto: i < filas.length ? { ...tabla, titulo: tabla.titulo.replace(/( \(sigue\))?$/, ' (sigue)'), filas: tabla.filas.slice(i) } : null };
}

/** Las notas numeradas; regresa dónde terminan. */
export function dibujaNotas(notas: readonly string[], x: number, y: number, ancho: number): { nodos: Nodo[]; yFin: number } {
  const s: Nodo[] = [t(x, y + 30, 'Notas', 30, { peso: 600 }), linea(x, y + 44, x + ancho, y + 44, 'p25')];
  let yy = y + 48;
  notas.forEach((nota, i) => {
    const renglones = partir(nota, TAM, ancho - 40);
    s.push(t(x, yy + 30, `${i + 1}.`, TAM));
    renglones.forEach((r, k) => s.push(t(x + 40, yy + 30 + k * RENGLON, r, TAM)));
    yy += renglones.length * RENGLON + 10;
  });
  return { nodos: s, yFin: yy };
}

export function altoDeNotas(notas: readonly string[], ancho: number): number {
  return 48 + notas.reduce((s, nota) => s + partir(nota, TAM, ancho - 40).length * RENGLON + 10, 0);
}

