/** Lo que la pantalla dice del artefacto general y cómo arma lo que manda. Las reglas de verdad están en el servidor (dominio): aquí solo se nombran. */

import type { Artefacto, ArtefactoPeticion, ElementoCosteado } from '@/api/generado/modelo';

import type { Herramienta } from '../geometria';

export type Forma = 'punto' | 'linea' | 'area' | 'vano';
export type Regla = 'por_pieza' | 'por_metro' | 'por_m2' | 'por_metro_de_perimetro' | 'por_metro_de_ancho' | 'uno_cada';

export const GENERAL = 'general:';
export const GENERAL_NUEVO = `${GENERAL}nuevo`;

export const esGeneral = (id: string | null): boolean => id?.startsWith(GENERAL) ?? false;
export const idDelGeneral = (id: string): string => id.slice(GENERAL.length);

export const NOMBRE_DE_LA_FORMA: Readonly<Record<Forma, string>> = { punto: 'Punto', linea: 'Línea', area: 'Área', vano: 'Puerta o ventana' };
export const NOMBRE_DE_LA_REGLA: Readonly<Record<Regla, string>> = {
  por_pieza: 'por pieza',
  por_metro: 'por metro',
  por_m2: 'por m²',
  por_metro_de_perimetro: 'por metro de perímetro',
  por_metro_de_ancho: 'por metro de ancho',
  uno_cada: 'uno cada tantos metros',
};
export const REGLAS_DE_LA_FORMA: Readonly<Record<Forma, readonly Regla[]>> = {
  punto: ['por_pieza'],
  linea: ['por_pieza', 'por_metro', 'uno_cada'],
  area: ['por_pieza', 'por_m2', 'por_metro_de_perimetro', 'uno_cada'],
  vano: ['por_pieza', 'por_metro_de_perimetro', 'por_metro_de_ancho', 'por_m2'],
};

export interface ConceptoDelBorrador {
  readonly concepto_id: string;
  readonly clave: string;
  readonly descripcion: string;
  readonly unidad: string;
  readonly etiqueta: string | null;
}

export interface ElementoDelBorrador {
  /** Vacío en un elemento nuevo; el servidor le pone el suyo y lo conserva entre versiones. */
  readonly uid: string;
  /** Con qué se distingue en pantalla mientras no tiene `uid`. */
  readonly llave: string;
  readonly nombre: string;
  readonly regla: Regla;
  readonly cantidad: string;
  readonly cada_m: string;
  readonly con_extremos: boolean;
  readonly lugar: 'su_nivel' | 'donde_arranca';
  readonly va: boolean;
  readonly tipos: readonly string[] | null;
  readonly servicio: 'electrica' | 'hidraulica' | 'sanitaria' | 'gas' | null;
  readonly lados: 3 | 4 | null;
  readonly conceptos: readonly ConceptoDelBorrador[];
}

export interface Borrador {
  readonly nombre: string;
  readonly forma: Forma;
  readonly rama: string;
  readonly simbolo: string;
  readonly clave: string;
  readonly clave_propuesta: string;
  readonly unidad_id: string;
  readonly familia_id: string;
  readonly tipos: readonly { readonly clave: string; readonly nombre: string }[];
  readonly elementos: readonly ElementoDelBorrador[];
}

export const BORRADOR_VACIO: Borrador = {
  nombre: '',
  forma: 'punto',
  rama: '',
  simbolo: '',
  clave: '',
  clave_propuesta: '',
  unidad_id: '',
  familia_id: '',
  tipos: [],
  elementos: [],
};

/** `2.000000` → `2`; `9.4200` → `9.42`. */
export const sinCeros = (v: string | number | null | undefined): string => (v === null || v === undefined || v === '' ? '' : String(Number(v)));

export function borradorDe(a: Artefacto): Borrador {
  return {
    nombre: a.nombre,
    forma: a.forma,
    rama: a.rama ?? '',
    simbolo: a.simbolo ?? '',
    clave: a.clave ?? '',
    clave_propuesta: a.clave_propuesta ?? '',
    unidad_id: a.unidad_id ?? '',
    familia_id: a.familia_id ?? '',
    tipos: a.tipos.map((t) => ({ clave: t.clave, nombre: t.nombre })),
    elementos: a.elementos.map((e) => ({
      uid: e.uid,
      llave: e.uid,
      nombre: e.nombre,
      regla: e.regla,
      cantidad: sinCeros(e.cantidad),
      cada_m: sinCeros(e.cada_m),
      con_extremos: e.con_extremos,
      lugar: e.lugar,
      va: e.va,
      tipos: e.tipos ?? null,
      servicio: e.servicio ?? null,
      lados: e.lados === 3 || e.lados === 4 ? e.lados : null,
      conceptos: e.conceptos.map((c) => ({
        concepto_id: c.concepto_id,
        clave: c.clave,
        descripcion: c.descripcion,
        unidad: c.unidad ?? '',
        etiqueta: c.etiqueta,
      })),
    })),
  };
}

/** Lo que falta para poder guardar, o `null`. Lo demás lo dice el servidor. */
export function faltaParaGuardar(b: Borrador): string | null {
  if (b.nombre.trim() === '') return 'Ponle un nombre.';
  const sinCantidad = b.elementos.find((e) => !(Number(e.cantidad) > 0));
  if (sinCantidad) return `Falta la cantidad de «${sinCantidad.nombre}».`;
  const sinCada = b.elementos.find((e) => e.regla === 'uno_cada' && !(Number(e.cada_m) > 0));
  if (sinCada) return `Falta cada cuántos metros va «${sinCada.nombre}».`;
  return null;
}

export function peticionDe(b: Borrador): ArtefactoPeticion {
  return {
    nombre: b.nombre.trim(),
    forma: b.forma,
    rama: b.rama.trim() || null,
    simbolo: b.simbolo.trim() || null,
    clave: b.clave.trim() || null,
    clave_propuesta: b.clave_propuesta.trim() || null,
    unidad_id: b.unidad_id || null,
    familia_id: b.familia_id || null,
    tipos: b.tipos.map((t) => ({ clave: t.clave, nombre: t.nombre })),
    elementos: b.elementos.map((e) => ({
      uid: e.uid || null,
      nombre: e.nombre.trim() || null,
      regla: e.regla,
      cantidad: e.cantidad,
      cada_m: e.regla === 'uno_cada' ? e.cada_m : null,
      con_extremos: e.regla === 'uno_cada' && b.forma === 'linea' && e.con_extremos,
      lugar: e.lugar,
      va: e.va,
      tipos: e.tipos === null || b.tipos.length === 0 ? null : [...e.tipos],
      servicio: e.servicio,
      lados: e.lados,
      conceptos: e.conceptos.map((c) => ({ concepto_id: c.concepto_id, etiqueta: c.etiqueta })),
    })),
  };
}

/** Al cambiar la forma, las reglas que ya no caben pasan a «por pieza». */
export function conForma(b: Borrador, forma: Forma): Borrador {
  return { ...b, forma, elementos: b.elementos.map((e) => (REGLAS_DE_LA_FORMA[forma].includes(e.regla) ? e : { ...e, regla: 'por_pieza' })) };
}

export const claveDeTipo = (nombre: string): string =>
  nombre
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-|-$/g, '')
    .slice(0, 40);

/** La geometría que guarda cada forma (una puerta o ventana ya está dibujada). */
export const GEOMETRIA_DE_LA_FORMA: Readonly<Record<Forma, 'punto' | 'linea' | 'poligono' | null>> = { punto: 'punto', linea: 'linea', area: 'poligono', vano: null };
export const HERRAMIENTA_DE_LA_FORMA: Readonly<Record<Forma, Herramienta>> = { punto: 'punto', linea: 'linea', area: 'poligono', vano: 'seleccionar' };
const HERRAMIENTAS_DE_LA_FORMA: Readonly<Record<Forma, readonly Herramienta[]>> = {
  punto: ['punto'],
  linea: ['linea', 'polilinea', 'arco'],
  area: ['poligono', 'rectangulo', 'circulo', 'elipse', 'contorno', 'rectangulo_l', 'circulo_l', 'elipse_l'],
  vano: ['seleccionar'],
};
/** ¿Con esa herramienta se sigue trazando el artefacto? Moverse y acercar no lo sueltan. */
export const herramientaDeArtefacto = (forma: Forma, herramienta: Herramienta): boolean =>
  herramienta === 'mano' || herramienta === 'zoom' || HERRAMIENTAS_DE_LA_FORMA[forma].includes(herramienta);

/** El precio y el importe por unidad de un elemento, como los dio el último cálculo guardado. */
export const costoDelElemento = (costos: readonly ElementoCosteado[], uid: string): ElementoCosteado | undefined =>
  uid === '' ? undefined : costos.find((c) => c.uid === uid);

/** El nombre corto con que se ve en el plano: su símbolo o las primeras letras. */
export const rotuloEnElPlano = (nombre: string, simbolo: string | null | undefined): string =>
  simbolo?.trim() || (nombre.length > 10 ? `${nombre.slice(0, 9).trim()}…` : nombre);
