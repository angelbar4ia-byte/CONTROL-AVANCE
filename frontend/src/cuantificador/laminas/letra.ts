/** Acomodar texto sin navegador, con los anchos de la fuente de las láminas. Las medidas van en unidades de dibujo. */

import { ANCHOS } from './anchos';
import { U } from './papel';

export type Peso = 400 | 600;

/** La letra más chica de una lámina: 2 mm. */
export const LETRA_MINIMA = 2 * U;

export function anchoDe(texto: string, tam: number, peso: Peso = 400): number {
  const tabla = ANCHOS[peso];
  let suma = 0;
  for (const letra of texto) suma += tabla[letra] ?? 600;
  return (suma * tam) / 1000;
}

/** Los espacios donde se puede partir un renglón: todos menos el de no separar (U+00A0). */
const DONDE_SE_PARTE = /[^\S\u00a0]+/;

/** El texto en renglones que caben en `maximo`; una palabra que sola no cabe se parte. Lo unido con U+00A0 no se separa. */
export function partir(texto: string, tam: number, maximo: number, peso: Peso = 400): string[] {
  const renglones: string[] = [];
  let actual = '';
  for (let palabra of texto.split(DONDE_SE_PARTE).filter(Boolean)) {
    const junto = actual ? `${actual} ${palabra}` : palabra;
    if (anchoDe(junto, tam, peso) <= maximo) {
      actual = junto;
      continue;
    }
    if (actual) renglones.push(actual);
    while (anchoDe(palabra, tam, peso) > maximo && palabra.length > 1) {
      let i = palabra.length - 1;
      while (i > 1 && anchoDe(palabra.slice(0, i), tam, peso) > maximo) i -= 1;
      renglones.push(palabra.slice(0, i));
      palabra = palabra.slice(i);
    }
    actual = palabra;
  }
  if (actual) renglones.push(actual);
  // El espacio de no separar ya cumplió: se escribe como un espacio cualquiera.
  return renglones.map((r) => r.replaceAll('\u00a0', ' '));
}
