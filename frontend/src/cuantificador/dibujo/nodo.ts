/**
 * El dibujo del plano como datos: cada figura es un elemento de SVG con sus atributos. Los módulos de esta carpeta son puros y devuelven estos nodos;
 * `CapaDeDibujo.tsx` los convierte en elementos de React. Las medidas llegan en metros y salen en píxeles de pantalla.
 */

export interface Nodo {
  readonly e: 'circle' | 'ellipse' | 'g' | 'path' | 'pattern' | 'rect' | 'text';
  readonly a: Readonly<Record<string, string | number>>;
  readonly h?: readonly Nodo[];
  readonly texto?: string;
}

export type Punto = readonly [number, number];

/** A una décima de píxel: menos texto en el SVG y el mismo dibujo. */
export const n = (v: number): number => Math.round(v * 10) / 10;

export const g = (a: Nodo['a'], h: readonly Nodo[]): Nodo => ({ e: 'g', a, h });
export const rect = (x: number, y: number, ancho: number, alto: number, clase: string, radio = 0): Nodo => ({
  e: 'rect',
  a: { className: clase, x: n(x), y: n(y), width: n(ancho), height: n(alto), ...(radio ? { rx: n(radio) } : {}) },
});
export const circulo = (x: number, y: number, r: number, clase: string): Nodo => ({ e: 'circle', a: { className: clase, cx: n(x), cy: n(y), r: n(r) } });
export const trazo = (d: string, clase: string): Nodo => ({ e: 'path', a: { className: clase, d } });
export const linea = (x1: number, y1: number, x2: number, y2: number, clase: string): Nodo => trazo(`M${n(x1)} ${n(y1)}L${n(x2)} ${n(y2)}`, clase);
export const texto = (x: number, y: number, t: string, a: Nodo['a'] = {}): Nodo => ({ e: 'text', a: { x: n(x), y: n(y), ...a }, texto: t });

/** El camino de una lista de puntos (ya en píxeles); `cerrado` lo cierra. */
export function camino(puntos: readonly Punto[], cerrado = false): string {
  return puntos.map((p, i) => `${i ? 'L' : 'M'}${n(p[0])} ${n(p[1])}`).join('') + (cerrado ? 'Z' : '');
}

/** Figuras en una escala: `k` son los píxeles por unidad (metros en un mueble, radios en una salida). */
export interface Lapiz {
  readonly R: (x: number, y: number, w: number, h: number, c?: string, r?: number) => Nodo;
  readonly C: (x: number, y: number, r: number, c?: string) => Nodo;
  readonly E: (x: number, y: number, a: number, b: number, c?: string) => Nodo;
  /** Línea por los puntos. */
  readonly L: (puntos: readonly Punto[], c?: string) => Nodo;
  /** Media luna: arco de (x-r, y) a (x+r, y) hacia +y. */
  readonly A: (x: number, y: number, r: number, c?: string) => Nodo;
}

export function lapiz(k: number): Lapiz {
  return {
    R: (x, y, w, h, c = 's-c', r = 0) => rect(x * k, y * k, w * k, h * k, c, r * k),
    C: (x, y, r, c = 's-c') => circulo(x * k, y * k, r * k, c),
    E: (x, y, a, b, c = 's-c') => ({ e: 'ellipse', a: { className: c, cx: n(x * k), cy: n(y * k), rx: n(a * k), ry: n(b * k) } }),
    L: (puntos, c = 's-l') => trazo(camino(puntos.map((p) => [p[0] * k, p[1] * k] as const)), c),
    A: (x, y, r, c = 's-c') => trazo(`M${n((x - r) * k)} ${n(y * k)}A${n(r * k)} ${n(r * k)} 0 0 0 ${n((x + r) * k)} ${n(y * k)}Z`, c),
  };
}
