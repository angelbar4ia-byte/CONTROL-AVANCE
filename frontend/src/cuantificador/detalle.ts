/**
 * Qué parte de la hoja de un PDF se vuelve a dibujar para verla nítida, y a qué escala; y qué tamaño
 * lleva la imagen base. Funciones puras: ni DOM ni pdf.js.
 *
 * Todo en unidades de plano: las del PDF a `ESCALA_PDF`. La «escala» de aquí es píxeles por unidad de plano.
 */

import type { Caja, Punto, Vista } from './geometria';
import type { Transformacion } from './vista';

/** Cuánto espera sin que la vista cambie antes de dibujar el detalle. */
export const ESPERA_DEL_DETALLE_MS = 180;
/** Margen de cada lado de lo visible, como parte de su ancho o alto. */
export const MARGEN_DEL_DETALLE = 0.25;
export const TOPE_DE_PIXELES = 12_000_000;
/** En pantallas táctiles la memoria de más sí cierra la pestaña: el detalle es la mitad. */
export const TOPE_DE_PIXELES_TACTIL = 6_000_000;
/** Lo más grande que pinta un iPhone o iPad con iOS 17 o anterior. */
export const LIMITE_DE_LIENZO = 16_777_216;

export interface Tamano {
  readonly ancho: number;
  readonly alto: number;
}

export interface Pedazo {
  /** Dónde va, en unidades de plano. */
  readonly x: number;
  readonly y: number;
  readonly ancho: number;
  readonly alto: number;
  /** Píxeles por unidad de plano. */
  readonly escala: number;
  /** El lienzo en que se dibuja. */
  readonly pxAncho: number;
  readonly pxAlto: number;
}

/** El tope de píxeles del detalle según el aparato: `tactil` es «el puntero principal es grueso». */
export function topeDelDetalle(tactil: boolean): number {
  return tactil ? TOPE_DE_PIXELES_TACTIL : TOPE_DE_PIXELES;
}

/** Píxeles de CSS por unidad de vista, como reparte `preserveAspectRatio="xMidYMid meet"`. */
function pixelesPorUnidad(vista: Vista, pantalla: Tamano): number {
  return Math.min(pantalla.ancho / vista.ancho, pantalla.alto / vista.alto);
}

/** Lo que cubre la pantalla, en el plano: la vista con sus franjas sobrantes, deshecho el giro y el espejo. */
export function cajaVisible(vista: Vista, pantalla: Tamano, T: Pick<Transformacion, 'invertir'>): Caja {
  const s = pixelesPorUnidad(vista, pantalla);
  const [cx, cy] = [vista.x + vista.ancho / 2, vista.y + vista.alto / 2];
  const [mx, my] = [pantalla.ancho / s / 2, pantalla.alto / s / 2];
  const esquinas = (
    [
      [cx - mx, cy - my],
      [cx + mx, cy - my],
      [cx + mx, cy + my],
      [cx - mx, cy + my],
    ] as Punto[]
  ).map((p) => T.invertir(p));
  const xs = esquinas.map((p) => p[0]);
  const ys = esquinas.map((p) => p[1]);
  return { minX: Math.min(...xs), minY: Math.min(...ys), maxX: Math.max(...xs), maxY: Math.max(...ys) };
}

function recortar(caja: Caja, margen: number, hoja: Tamano): Caja {
  const [mx, my] = [(caja.maxX - caja.minX) * margen, (caja.maxY - caja.minY) * margen];
  return {
    minX: Math.max(0, caja.minX - mx),
    minY: Math.max(0, caja.minY - my),
    maxX: Math.min(hoja.ancho, caja.maxX + mx),
    maxY: Math.min(hoja.alto, caja.maxY + my),
  };
}

/**
 * La fracción de píxel de pantalla que le falta a cada eje del plano para caer en la rejilla, sabiendo
 * dónde cae su (0, 0). Girado de 90 en 90 o en espejo, cada eje del plano sigue a uno de la pantalla, al
 * derecho o al revés.
 */
function faseDe(origen: Punto, T: Pick<Transformacion, 'aplicar'>): Punto {
  const fase = (eje: Punto): number => {
    const [dx, dy] = T.aplicar(eje);
    const f = dx !== 0 ? Math.sign(dx) * origen[0] : Math.sign(dy) * origen[1];
    return f - Math.floor(f);
  };
  return [fase([1, 0]), fase([0, 1])];
}

/**
 * La caja ajustada a píxeles enteros del lienzo, que además caen en píxeles enteros de la pantalla: con
 * medio píxel de corrimiento el navegador remuestrea la imagen y las líneas finas salen grises.
 */
function enPixeles(caja: Caja, escala: number, [fx, fy]: Punto): Pedazo {
  const [px, py] = [Math.floor(caja.minX * escala + fx), Math.floor(caja.minY * escala + fy)];
  const pxAncho = Math.max(1, Math.ceil(caja.maxX * escala + fx) - px);
  const pxAlto = Math.max(1, Math.ceil(caja.maxY * escala + fy) - py);
  return { x: (px - fx) / escala, y: (py - fy) / escala, ancho: pxAncho / escala, alto: pxAlto / escala, escala, pxAncho, pxAlto };
}

/**
 * El pedazo que hay que dibujar, o `null` si con la base basta: en la hoja completa (ahí pdf.js
 * engordaría las líneas finas), cuando la pantalla no pide más de un píxel por píxel de la base, o
 * cuando no se ve nada de la hoja. Si con margen no cabe en el tope, primero se quita margen y luego
 * se baja la escala.
 */
export function pedazoDeDetalle(datos: {
  readonly vista: Vista;
  readonly pantalla: Tamano;
  readonly T: Pick<Transformacion, 'aplicar' | 'invertir'>;
  readonly hoja: Tamano;
  /** Píxeles de la imagen base por unidad de plano. */
  readonly escalaBase: number;
  readonly dpr: number;
  /** Lo más que puede medir el lienzo del detalle, en píxeles. */
  readonly tope: number;
  /** Dónde cae el (0, 0) del plano, en píxeles del aparato. */
  readonly origen?: Punto;
}): Pedazo | null {
  const { vista, pantalla, T, hoja, escalaBase, dpr, tope, origen = [0, 0] } = datos;
  const fase = faseDe(origen, T);
  if (!(pantalla.ancho > 0 && pantalla.alto > 0 && vista.ancho > 0 && vista.alto > 0)) return null;
  const suficiente = escalaBase * 1.001;
  const porUnidad = pixelesPorUnidad(vista, pantalla);
  let escala = porUnidad * dpr;
  if (escala <= suficiente) return null;

  const visible = cajaVisible(vista, pantalla, T);
  const holgura = 1 / porUnidad; // un píxel de pantalla
  if (visible.minX <= holgura && visible.minY <= holgura && visible.maxX >= hoja.ancho - holgura && visible.maxY >= hoja.alto - holgura) return null;
  const justo = recortar(visible, 0, hoja);
  if (justo.maxX <= justo.minX || justo.maxY <= justo.minY) return null;

  const cabe = (p: Pedazo) => p.pxAncho * p.pxAlto <= tope;
  let pedazo = enPixeles(recortar(visible, MARGEN_DEL_DETALLE, hoja), escala, fase);
  if (cabe(pedazo)) return pedazo;

  pedazo = enPixeles(justo, escala, fase);
  if (cabe(pedazo)) {
    // El mayor margen que todavía cabe.
    let [menor, mayor] = [0, MARGEN_DEL_DETALLE];
    for (let i = 0; i < 12; i++) {
      const medio = (menor + mayor) / 2;
      const prueba = enPixeles(recortar(visible, medio, hoja), escala, fase);
      if (cabe(prueba)) [menor, pedazo] = [medio, prueba];
      else mayor = medio;
    }
    return pedazo;
  }

  escala = Math.sqrt(tope / ((justo.maxX - justo.minX) * (justo.maxY - justo.minY)));
  pedazo = enPixeles(justo, escala, fase);
  while (!cabe(pedazo)) {
    escala *= 0.999;
    pedazo = enPixeles(justo, escala, fase);
  }
  return escala > suficiente ? pedazo : null;
}

/**
 * El tamaño en píxeles de la imagen base: el de la hoja en unidades de plano si el aparato lo pinta; si
 * no, el mayor más chico que sí. `pinta` lo comprueba en el propio aparato. `null` si no pinta ninguno.
 */
export function tamanoDeLaBase(hoja: Tamano, pinta: (ancho: number, alto: number) => boolean): Tamano | null {
  if (pinta(hoja.ancho, hoja.alto)) return hoja;
  // Primero el mayor que cabe bajo el límite conocido; si la hoja ya cabía en él, el aparato pinta menos todavía.
  const alLimite = Math.sqrt(LIMITE_DE_LIENZO / (hoja.ancho * hoja.alto));
  let factor = alLimite < 1 ? alLimite : 0.8;
  for (; factor > 0.05; factor *= 0.8) {
    const ancho = Math.max(1, Math.floor(hoja.ancho * factor));
    const alto = Math.max(1, Math.floor(hoja.alto * factor));
    if (pinta(ancho, alto)) return { ancho, alto };
  }
  return null;
}
