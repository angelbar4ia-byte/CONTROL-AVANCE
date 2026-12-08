/**
 * Qué herramienta va en cada paleta flotante (fase 3.1 del reordenamiento; MODELO-DEL-CUANTIFICADOR §13).
 *
 * Son dos columnas, **Medir** (a la izquierda) y **Construir** (a la derecha):
 *
 *  - **Medir** es el trazo simple: área, lineal, conteo, hueco, nota y enlace. Arriba lleva las herramientas comunes
 *    (seleccionar, mano, zoom, mover y borrar), que no miden ni construyen.
 *  - **Construir** son los elementos y artefactos con su concepto: trazar muro, vano, cancel de baño y domo, y los
 *    elementos de la biblioteca (castillo, zapata, trabe o cadena, losa). Se **filtra por el nivel de la hoja**
 *    (cimentación, planta o azotea) y por el **tipo activo** (el tipo de medición del concepto o la medición activa).
 *
 * Esto es lógica pura: no sabe nada de React. Una hoja sin nivel asignado no filtra nada (se ve todo), para no
 * esconder herramientas a quien aún no la ha asignado.
 */

import type { Herramienta } from './geometria';

/** Todas las herramientas del cuantificador (la nota se suma aparte, según quien la use). */
export const HERRAMIENTAS: readonly Herramienta[] = [
  'seleccionar', 'mano', 'zoom', 'linea', 'polilinea', 'muro', 'arco', 'poligono', 'rectangulo', 'circulo', 'elipse', 'contorno',
  'rectangulo_l', 'circulo_l', 'elipse_l', 'punto', 'copiar', 'mover', 'vano', 'cancel_bano', 'domo', 'hueco', 'borrar', 'escala',
  'enlace', 'conteo_auto',
];

/** El tipo del nivel de la hoja; `null` si la hoja no tiene nivel (o aún no carga). */
export type TipoDeNivel = 'cimentacion' | 'planta' | 'azotea';

/** Las herramientas que no miden ni construyen: moverse por el plano, mover y borrar. Van arriba de la paleta Medir. */
export const HERRAMIENTAS_COMUNES: readonly Herramienta[] = ['seleccionar', 'mano', 'zoom', 'mover', 'borrar'];

/** El trazo simple: lo que mide área, largo o conteo, más la nota y el enlace a otra hoja. */
export const HERRAMIENTAS_DE_MEDIR: readonly Herramienta[] = [
  'poligono',
  'rectangulo',
  'circulo',
  'elipse',
  'contorno',
  'hueco',
  'linea',
  'polilinea',
  'arco',
  'rectangulo_l',
  'circulo_l',
  'elipse_l',
  'punto',
  'copiar',
  'conteo_auto',
  'nota',
  'enlace',
];

/** Lo que se construye con herramienta propia: el muro y lo que se coloca sobre un muro o una losa. */
export const HERRAMIENTAS_DE_CONSTRUIR: readonly Herramienta[] = ['muro', 'vano', 'cancel_bano', 'domo'];

/** Qué herramientas de Construir tiene cada nivel: la cimentación solo traza su red; la planta y la azotea, todo (el cancel de baño y el domo también se colocan en una hoja de azotea). */
const CONSTRUIR_POR_NIVEL: Readonly<Record<TipoDeNivel, readonly Herramienta[]>> = {
  cimentacion: ['muro'],
  planta: ['muro', 'vano', 'cancel_bano', 'domo'],
  azotea: ['muro', 'vano', 'cancel_bano', 'domo'],
};

/** Las herramientas de Construir que se ven en el nivel; sin nivel, todas. */
export function herramientasDeConstruir(nivel: TipoDeNivel | null): readonly Herramienta[] {
  return nivel === null ? HERRAMIENTAS_DE_CONSTRUIR : CONSTRUIR_POR_NIVEL[nivel];
}

/** Lo que se puede usar en el nivel: lo de Medir y lo comunes siempre, y lo de Construir según el nivel. */
export function herramientasDelNivel(todas: readonly Herramienta[], nivel: TipoDeNivel | null): readonly Herramienta[] {
  const permitidas = new Set<Herramienta>([...HERRAMIENTAS_COMUNES, ...HERRAMIENTAS_DE_MEDIR, ...herramientasDeConstruir(nivel), 'escala']);
  return todas.filter((h) => permitidas.has(h) || !HERRAMIENTAS_DE_CONSTRUIR.includes(h));
}

/** Los tipos de elemento de la biblioteca que se pueden colocar (los de `TipoParametrico`). */
export type TipoDeElemento = 'castillo' | 'lineal' | 'zapata' | 'losa';

/** En qué niveles tiene sentido colocar cada tipo de elemento. La losa de cimentación va con su red, no como elemento suelto. */
const NIVELES_DEL_ELEMENTO: Readonly<Record<TipoDeElemento, readonly TipoDeNivel[]>> = {
  zapata: ['cimentacion'],
  castillo: ['planta'],
  lineal: ['cimentacion', 'planta', 'azotea'],
  losa: ['planta', 'azotea'],
};

/** El bloque de medición (el «tipo activo») con que se traza cada tipo de elemento: pieza, largo o área. */
export const BLOQUE_DEL_ELEMENTO: Readonly<Record<TipoDeElemento, 'conteo' | 'lineal' | 'area'>> = {
  castillo: 'conteo',
  zapata: 'conteo',
  lineal: 'lineal',
  losa: 'area',
};

export interface ElementoColocable {
  readonly id: string;
  readonly clave: string;
  readonly nombre: string;
  readonly tipo: string;
}

function esTipoDeElemento(tipo: string): tipo is TipoDeElemento {
  return tipo in NIVELES_DEL_ELEMENTO;
}

/**
 * Los elementos de la biblioteca que Construir ofrece: los del nivel de la hoja y, si hay un tipo activo (área, lineal
 * o conteo), solo los que se trazan con ese tipo. El que ya se está colocando se queda siempre, para poder soltarlo.
 */
export function elementosDeConstruir<T extends ElementoColocable>(
  elementos: readonly T[],
  nivel: TipoDeNivel | null,
  tipoActivo: 'area' | 'lineal' | 'conteo' | null,
  colocandoId: string | null = null,
): readonly T[] {
  return elementos.filter((e) => {
    if (e.id === colocandoId) return true;
    if (!esTipoDeElemento(e.tipo)) return false;
    if (nivel !== null && !NIVELES_DEL_ELEMENTO[e.tipo].includes(nivel)) return false;
    if (tipoActivo !== null && BLOQUE_DEL_ELEMENTO[e.tipo] !== tipoActivo) return false;
    return true;
  });
}

/** Cómo se llama cada nivel en la paleta. */
export const NOMBRE_DEL_NIVEL: Readonly<Record<TipoDeNivel, string>> = {
  cimentacion: 'Cimentación',
  planta: 'Planta',
  azotea: 'Azotea',
};
