/**
 * Espacios por prototipo (0149): helpers puros de la pantalla. El servidor decide y propaga; aquí solo se nombran los estados, se arma el texto de lo que se
 * pierde al confirmar y se valida la captura del espacio base.
 */

export type EstadoDeHerencia = 'hereda' | 'desvinculado' | 'omitido' | 'sin_heredar';
export type HerenciaDelEspacio = 'propio' | 'hereda' | 'desvinculado';

export const NOMBRE_DE_LA_HERENCIA: Record<HerenciaDelEspacio, string> = {
  propio: 'Propio de la obra',
  hereda: 'Hereda del prototipo',
  desvinculado: 'Copia propia (desvinculada)',
};

export const NOMBRE_DEL_ESTADO: Record<EstadoDeHerencia, string> = {
  hereda: 'Hereda del prototipo',
  desvinculado: 'Propio (desvinculado)',
  omitido: 'Esta casa no lo hereda',
  sin_heredar: 'Aún sin heredar',
};

export const AYUDA_DEL_ESTADO: Record<EstadoDeHerencia, string> = {
  hereda: 'Sigue a la versión del prototipo que tomó: se actualiza (y avisa) solo cuando Control de obra actualiza la casa a una versión nueva.',
  desvinculado: 'Copia propia: se ajusta aquí y ya no sigue al prototipo.',
  omitido: 'Esta casa usa otro espacio propio; el prototipo no se lo vuelve a crear.',
  sin_heredar: 'El prototipo lo tiene y esta casa todavía no.',
};

/** Una herencia desconocida (datos viejos o pruebas) se lee como espacio propio: así se comportaba todo antes de 0149. */
export function herenciaDe(valor: string | null | undefined): HerenciaDelEspacio {
  return valor === 'hereda' || valor === 'desvinculado' ? valor : 'propio';
}

/** El texto de la advertencia antes de una acción destructiva: lo que se pierde y lo que se conserva. */
export function textoDeLaConfirmacion(pierde: readonly string[], conserva: readonly string[]): string {
  const partes: string[] = [];
  if (pierde.length > 0) partes.push(`Se pierde: ${pierde.join('; ')}.`);
  if (conserva.length > 0) partes.push(`Se conserva: ${conserva.join('; ')}.`);
  return partes.length > 0 ? partes.join(' ') : 'No se pierde nada de lo capturado en esta obra.';
}

/** Los m² tecleados del espacio base: vacío = sin dato; si no, un número de más de 0 hasta 100000 (o `undefined` si no vale). */
export function areaTecleada(texto: string): string | null | undefined {
  const t = texto.trim().replace(',', '.');
  if (t === '') return null;
  const n = Number(t);
  return Number.isFinite(n) && n > 0 && n <= 100000 ? String(n) : undefined;
}

export function resumenDeCasas(b: { readonly hereda: number; readonly desvinculadas: number; readonly omitidas: number }): string {
  const casas = (n: number, uno: string, varios: string) => `${n} ${n === 1 ? uno : varios}`;
  return [casas(b.hereda, 'casa lo hereda', 'casas lo heredan'), casas(b.desvinculadas, 'desvinculada', 'desvinculadas'), casas(b.omitidas, 'no lo quiere', 'no lo quieren')].join(' · ');
}
