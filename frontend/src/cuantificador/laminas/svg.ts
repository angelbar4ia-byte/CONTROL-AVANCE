/** Una lámina (nodos, ver `../dibujo/nodo`) convertida en el texto de un documento SVG: el mismo para la vista previa y para el PDF. */

import type { Nodo } from '../dibujo/nodo';

import { ESTILO } from './estilo';
import { PAPELES, U, type Papel } from './papel';

const escapar = (t: string): string => t.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

export function comoTexto(nodo: Nodo): string {
  const atributos = Object.entries(nodo.a)
    .map(([k, v]) => ` ${k === 'className' ? 'class' : k}="${escapar(String(v))}"`)
    .join('');
  const dentro = (nodo.texto === undefined ? '' : escapar(nodo.texto)) + (nodo.h ?? []).map(comoTexto).join('');
  return `<${nodo.e}${atributos}>${dentro}</${nodo.e}>`;
}

/** `fuentes`: las reglas `@font-face` que necesita quien no tiene la letra registrada (la vista previa). */
export function documentoSvg(nodos: readonly Nodo[], papel: Papel, fuentes = ''): string {
  const { ancho, alto } = PAPELES[papel];
  return (
    `<svg xmlns="http://www.w3.org/2000/svg" class="lamina" width="${ancho}mm" height="${alto}mm" viewBox="0 0 ${ancho * U} ${alto * U}">` +
    `<style>${fuentes}${ESTILO}</style>` +
    nodos.map(comoTexto).join('') +
    '</svg>'
  );
}
