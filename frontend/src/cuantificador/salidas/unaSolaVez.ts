/**
 * Cada salida cuenta una sola vez (D1): lo que se dice cuando un punto o una línea deja de contar en la partida donde se guardó, y la pregunta antes de enlazar a una
 * partida algo que ya cuenta como salida. Qué deja de contar lo decide el servidor.
 */

import type { CuentaQueSeQuito, TrazoQueEsSalida } from '@/api/generado/modelo';
import { salidasDelPlanoApiV1PlanosPlanoIdSalidasGet } from '@/api/generado/salidas-en-otra-partida/salidas-en-otra-partida';

/** El catálogo trae descripciones de varios renglones: en un aviso basta el principio. */
export function conceptoCorto(concepto: string, largo = 60): string {
  return concepto.length <= largo ? concepto : `${concepto.slice(0, largo - 1).trimEnd()}…`;
}

/** « El punto dejó de contar en CAN-01 · Ventana (CANCELERÍA PB).», o vacío si no dejó de contar en ningún lado. */
export function avisoDeLoQueDejo(dejo: readonly CuentaQueSeQuito[] | null | undefined, sujeto: 'El punto' | 'La línea'): string {
  if (!dejo || dejo.length === 0) return '';
  return ` ${sujeto} dejó de contar en ${dejo.map((d) => `${conceptoCorto(d.concepto)} (${d.partida})`).join(' y en ')}.`;
}

export function preguntaDeSalidas(salidas: readonly Pick<TrazoQueEsSalida, 'que'>[]): string | null {
  const primera = salidas[0];
  if (!primera) return null;
  if (salidas.length > 1) return `${salidas.length} trazos de aquí ya cuentan como salida o recorrido. Si los enlazas, cuentan también aquí.`;
  const que = primera.que.charAt(0).toLowerCase() + primera.que.slice(1);
  return primera.que.startsWith('Recorrido')
    ? `Esta línea ya cuenta como ${que}. Si la enlazas, cuenta también aquí.`
    : `Este punto ya cuenta como ${que}. Si lo enlazas, cuenta también aquí.`;
}

/** Los puntos de la hoja que son salida. Si no se puede preguntar al servidor, ninguno: borrar no depende de saberlo. */
export async function puntosDeSalida(planoId: string): Promise<string[]> {
  try {
    const salidas = await salidasDelPlanoApiV1PlanosPlanoIdSalidasGet(planoId);
    return salidas.filter((s) => !s.que.startsWith('Recorrido')).map((s) => s.trazo_id);
  } catch {
    return [];
  }
}

/**
 * `true` si se puede enlazar: ninguno de esos trazos es salida o la persona lo confirmó. Si no se puede preguntar al servidor se sigue: lo que cuente dos veces aparece
 * después en la lista de la pestaña «Presupuesto».
 */
export async function confirmarSiYaEsSalida(planoId: string, esDeAqui: (s: TrazoQueEsSalida) => boolean): Promise<boolean> {
  let salidas: readonly TrazoQueEsSalida[];
  try {
    salidas = (await salidasDelPlanoApiV1PlanosPlanoIdSalidasGet(planoId)).filter(esDeAqui);
  } catch {
    return true;
  }
  const pregunta = preguntaDeSalidas(salidas);
  return pregunta === null || window.confirm(pregunta);
}
