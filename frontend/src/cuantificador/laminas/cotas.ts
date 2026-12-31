/**
 * Las cadenas de cotas. Se redondea la POSICIÓN de cada punto al centímetro (los trazos se hacen a mano sobre el PDF) y cada cota es la resta de
 * dos posiciones ya redondeadas: así las parciales suman exactamente el total.
 */

export interface TramoDeCota {
  /** Posiciones en metros, ya al centímetro. */
  readonly desde: number;
  readonly hasta: number;
  readonly texto: string;
}

export interface Cadena {
  readonly tramos: readonly TramoDeCota[];
  readonly total: number;
}

const milimetros = (m: number): number => Math.round(m * 1000);

/** La posición en centímetros. Antes pasa por la décima de milímetro, para que un 3.925 no caiga distinto según el error del flotante. */
export const enCentimetros = (m: number): number => Math.round(Math.round(m * 10_000) / 100);

/** «3.00»; con milímetros (datos del artefacto, como el espesor de una cadena), «0.475». */
export function comoCota(metros: number): string {
  const mm = milimetros(metros);
  return (mm / 1000).toFixed(mm % 10 === 0 ? 2 : 3);
}

export function cadena(posiciones: readonly number[]): Cadena {
  const puntos = [...new Set(posiciones.map(enCentimetros))].sort((a, b) => a - b);
  const tramos = puntos.slice(1).map((p, i) => ({ desde: puntos[i]! / 100, hasta: p / 100, texto: comoCota((p - puntos[i]!) / 100) }));
  return { tramos, total: puntos.length > 1 ? (puntos.at(-1)! - puntos[0]!) / 100 : 0 };
}
