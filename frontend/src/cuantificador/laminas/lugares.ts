/**
 * Dónde poner cada rótulo de la planta sin que toque una línea ni otro rótulo: se prueban lugares en orden y se toma el primero libre. Las líneas
 * de cotas y ejes van derechas, así que basta comparar cajas.
 */

export interface CajaDeRotulo {
  readonly x1: number;
  readonly y1: number;
  readonly x2: number;
  readonly y2: number;
}

export const cajaDeSegmento = (a: readonly [number, number], b: readonly [number, number]): CajaDeRotulo => ({
  x1: Math.min(a[0], b[0]), y1: Math.min(a[1], b[1]), x2: Math.max(a[0], b[0]), y2: Math.max(a[1], b[1]),
});

export const seTocan = (a: CajaDeRotulo, b: CajaDeRotulo): boolean => a.x1 < b.x2 && b.x1 < a.x2 && a.y1 < b.y2 && b.y1 < a.y2;

export function ocupacion() {
  const ocupado: CajaDeRotulo[] = [];
  return {
    ocupar: (...cajas: CajaDeRotulo[]) => void ocupado.push(...cajas),
    libre: (c: CajaDeRotulo) => !ocupado.some((o) => seTocan(o, c)),
  };
}
