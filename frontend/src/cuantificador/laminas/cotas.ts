/**
 * Las cadenas de cotas. Se redondea la POSICIÓN de cada punto (al milímetro) y cada cota es la resta de dos posiciones ya redondeadas: así las
 * parciales suman exactamente el total.
 */

export interface TramoDeCota {
  /** Posiciones en metros, ya al milímetro. */
  readonly desde: number;
  readonly hasta: number;
  readonly texto: string;
}

export interface Cadena {
  readonly tramos: readonly TramoDeCota[];
  readonly total: number;
}

const milimetros = (m: number): number => Math.round(m * 1000);

/** «3.00»; con milímetros, «0.475». */
export function comoCota(metros: number): string {
  const mm = milimetros(metros);
  return (mm / 1000).toFixed(mm % 10 === 0 ? 2 : 3);
}

export function cadena(posiciones: readonly number[]): Cadena {
  const puntos = [...new Set(posiciones.map(milimetros))].sort((a, b) => a - b);
  const tramos = puntos.slice(1).map((p, i) => ({ desde: puntos[i]! / 1000, hasta: p / 1000, texto: comoCota((p - puntos[i]!) / 1000) }));
  return { tramos, total: puntos.length > 1 ? (puntos.at(-1)! - puntos[0]!) / 1000 : 0 };
}
