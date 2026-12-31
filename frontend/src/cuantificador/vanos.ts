/**
 * Vanos de un muro (puertas, ventanas…). Las medidas por defecto son las del artefacto del cuantificador; el
 * descuento real lo calcula el servidor al medir: aquí solo se muestra.
 */

import type { ComoAbre } from './dibujo/vanos';
import { ALTURA_DE_HERRAMIENTA_M } from './alturaDeHerramienta';

/** Lo que se va a colocar: el tipo y sus medidas, sin la clave (esa la da el consecutivo al colocarlo). */
export interface DatosDeVano {
  readonly tipo: TipoDeVano;
  readonly ancho: number;
  readonly alto: number;
  readonly antepecho: number;
  readonly piezas: number;
}

/** Los datos de un tipo con sus medidas por defecto. El castillo sube lo alto del muro: con `alturaM` (la del muro)
 *  lo propone con ese alto; el servidor lo fija con la altura real del muro al colocarlo. */
export function vanoPorDefecto(tipo: TipoDeVano, alturaM?: number): DatosDeVano {
  const d = TIPOS_DE_VANO[tipo];
  const alto = tipo === 'castillo' && alturaM !== undefined && alturaM > 0 ? alturaM : d.alto;
  return { tipo, ancho: d.ancho, alto, antepecho: d.antepecho, piezas: 1 };
}

export type TipoDeVano = 'puerta' | 'ventana' | 'ventanal' | 'cancel' | 'cancel_acceso' | 'arco' | 'paso' | 'castillo';

/** Los tipos que llevan antepecho (parten del antepecho, no del piso): la ventana y el ventanal de fachada. */
export function llevaAntepecho(tipo: string): boolean {
  return tipo === 'ventana' || tipo === 'ventanal';
}

export interface DatosDeTipoDeVano {
  readonly nombre: string;
  readonly prefijo: string;
  readonly ancho: number;
  readonly alto: number;
  readonly antepecho: number;
  /** Si llega al piso: corta el largo del muro (una ventana no). */
  readonly llegaAlPiso: boolean;
}

export const TIPOS_DE_VANO: Readonly<Record<TipoDeVano, DatosDeTipoDeVano>> = {
  puerta: { nombre: 'Puerta', prefijo: 'P', ancho: 0.9, alto: 2.1, antepecho: 0, llegaAlPiso: true },
  ventana: { nombre: 'Ventana', prefijo: 'V', ancho: 1.2, alto: 1.2, antepecho: 0.9, llegaAlPiso: false },
  // Fase 2.6: el ventanal o cancel de fachada es un vano grande con su propio tipo; el cancel de acceso corredizo sale de piso a la cadena intermedia (2.30 m por defecto, editable).
  ventanal: { nombre: 'Ventanal', prefijo: 'VT', ancho: 2.4, alto: 1.5, antepecho: 0.9, llegaAlPiso: false },
  cancel_acceso: { nombre: 'Cancel de acceso', prefijo: 'CA', ancho: 1.8, alto: 2.3, antepecho: 0, llegaAlPiso: true },
  cancel: { nombre: 'Cancel', prefijo: 'C', ancho: 1.5, alto: 2.1, antepecho: 0, llegaAlPiso: true },
  arco: { nombre: 'Arco', prefijo: 'A', ancho: 1, alto: 2.1, antepecho: 0, llegaAlPiso: true },
  paso: { nombre: 'Paso', prefijo: 'PS', ancho: 0.9, alto: 2.1, antepecho: 0, llegaAlPiso: true },
  // En un muro «con cadena» o con una plantilla que lleve castillos ubicados: sube lo alto del muro y resta de sus m² (D-645).
  // El alto de partida es la altura de la herramienta (3.00 m); el servidor lo fija con la altura real del muro.
  castillo: { nombre: 'Castillo', prefijo: 'K', ancho: 0.15, alto: ALTURA_DE_HERRAMIENTA_M, antepecho: 0, llegaAlPiso: true },
};

/** La clave que sigue para un tipo: P-01, P-02… la primera que no usan las `existentes`. */
export function claveSiguiente(tipo: TipoDeVano, existentes: readonly string[]): string {
  const prefijo = TIPOS_DE_VANO[tipo].prefijo;
  const usadas = new Set(existentes.map((c) => c.toUpperCase()));
  let n = 1;
  while (usadas.has(`${prefijo}-${String(n).padStart(2, '0')}`)) n += 1;
  return `${prefijo}-${String(n).padStart(2, '0')}`;
}

/** m² que descuenta un vano de un muro con `caras` caras: ancho × alto × piezas × caras. */
export function descuentoDelVano(ancho: number, alto: number, piezas: number, caras: number): number {
  return ancho * alto * piezas * caras;
}

/** Las formas de abrir que admite cada tipo (las mismas que valida el servidor); los demás tipos no la piden. Solo sirve para dibujar. */
export const FORMAS_DE_ABRIR_POR_TIPO: Partial<Record<TipoDeVano, readonly ComoAbre[]>> = {
  puerta: ['una_hoja', 'dos_hojas', 'corrediza'],
  ventana: ['corrediza', 'fija', 'proyeccion', 'una_hoja', 'dos_hojas'],
  ventanal: ['corrediza', 'fija', 'una_hoja', 'dos_hojas'],
  cancel: ['corrediza', 'fija', 'una_hoja', 'dos_hojas'],
};

export const NOMBRE_DE_COMO_ABRE: Readonly<Record<ComoAbre, string>> = {
  una_hoja: 'Una hoja',
  dos_hojas: 'Dos hojas',
  corrediza: 'Corrediza',
  fija: 'Fija',
  proyeccion: 'De proyección',
};
