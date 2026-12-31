/**
 * El papel y la escala de una lámina. Una lámina se dibuja en décimas de milímetro (`U` por milímetro): así una medida de obra cae en el papel
 * exactamente donde dice su escala.
 */

export const U = 10;

export type Papel = 'doble_carta' | 'noventa_por_sesenta';

export const PAPELES: Readonly<Record<Papel, { readonly nombre: string; readonly ancho: number; readonly alto: number }>> = {
  doble_carta: { nombre: 'doble carta', ancho: 431.8, alto: 279.4 },
  noventa_por_sesenta: { nombre: '90 × 60 cm', ancho: 900, alto: 600 },
};

/** Las que se eligen a mano. */
export const ESCALAS = [25, 50, 75, 100] as const;
/** La automática puede ir más allá si la casa no cabe a 1:100. */
export const ESCALAS_NORMALES = [25, 50, 75, 100, 125, 150, 200, 250, 500] as const;

/** Unidades de dibujo que mide un metro de obra a `1:escala`. */
export const unidadesPorMetroEn = (escala: number): number => (1000 * U) / escala;

/** La escala normal más grande en que caben `ancho × alto` metros en un área de `w × h` unidades; `null`: en ninguna. */
export function escalaQueCabe(ancho: number, alto: number, w: number, h: number): number | null {
  return ESCALAS_NORMALES.find((e) => ancho * unidadesPorMetroEn(e) <= w + 1e-6 && alto * unidadesPorMetroEn(e) <= h + 1e-6) ?? null;
}
