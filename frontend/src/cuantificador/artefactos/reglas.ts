/** Lo que la pantalla dice del artefacto general y cómo arma lo que manda. Las reglas de verdad están en el servidor (dominio): aquí solo se nombran. */

import type { Artefacto, ArtefactoPeticion, ElementoCosteado } from '@/api/generado/modelo';

import type { Herramienta } from '../geometria';

export type Forma = 'punto' | 'linea' | 'area' | 'vano';
export type Regla = 'por_pieza' | 'por_metro' | 'por_m2' | 'por_metro_de_perimetro' | 'por_metro_de_ancho' | 'uno_cada' | 'por_largo';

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
  por_largo: 'una, la que cubra el largo',
};
export const REGLAS_DE_LA_FORMA: Readonly<Record<Forma, readonly Regla[]>> = {
  punto: ['por_pieza'],
  linea: ['por_pieza', 'por_metro', 'uno_cada', 'por_largo'],
  area: ['por_pieza', 'por_m2', 'por_metro_de_perimetro', 'uno_cada'],
  vano: ['por_pieza', 'por_metro_de_perimetro', 'por_metro_de_ancho', 'por_m2'],
};

export interface ConceptoDelBorrador {
  readonly concepto_id: string;
  readonly clave: string;
  readonly descripcion: string;
  readonly unidad: string;
  readonly etiqueta: string | null;
  /** Metros que cubre: solo en «la que cubra el largo». */
  readonly cubre_m?: string;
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
  /** Solo puertas y ventanas: cuenta si el vano da a esa cara. Sin ella, siempre. */
  readonly cara?: 'interior' | 'fachada' | null;
  /** Los recorridos de las salidas llegan a esta línea. */
  readonly recibe_recorridos?: boolean;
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
      cara: e.cara ?? null,
      ...(e.regla === 'por_largo' ? { recibe_recorridos: e.recibe_recorridos === true } : {}),
      conceptos: e.conceptos.map((c) => ({
        concepto_id: c.concepto_id,
        clave: c.clave,
        descripcion: c.descripcion,
        unidad: c.unidad ?? '',
        etiqueta: c.etiqueta,
        ...(e.regla === 'por_largo' ? { cubre_m: sinCeros(c.cubre_m) } : {}),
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
  for (const e of b.elementos.filter((x) => x.regla === 'por_largo')) {
    const sinMetros = e.conceptos.find((c) => !(Number(c.cubre_m) > 0));
    if (sinMetros) return `Falta cuántos metros cubre ${sinMetros.clave} en «${e.nombre}».`;
  }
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
      cara: b.forma === 'vano' ? (e.cara ?? null) : null,
      ...(e.regla === 'por_largo' ? { recibe_recorridos: e.recibe_recorridos === true } : {}),
      conceptos: e.conceptos.map((c) => ({ concepto_id: c.concepto_id, etiqueta: c.etiqueta, ...(e.regla === 'por_largo' ? { cubre_m: c.cubre_m } : {}) })),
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
/** El artefacto es una línea que cuenta una, la que cubra el largo (las líneas principales). */
export const esPorLargo = (a: Pick<Artefacto, 'forma' | 'elementos'>): boolean => a.forma === 'linea' && a.elementos.some((e) => e.regla === 'por_largo');

/** Un largo en metros, con un decimal: «41.3». */
export const metros = (m: number): string => m.toFixed(1);
/** Los metros que cubre un concepto, sin decimales de relleno: «48», «27.5». */
export const metrosQueCubre = (m: number | string): string => String(Number(Number(m).toFixed(2)));

/** ¿Con esa herramienta se sigue trazando el artefacto? Moverse y acercar no lo sueltan. */
export const herramientaDeArtefacto = (forma: Forma, herramienta: Herramienta): boolean =>
  herramienta === 'mano' || herramienta === 'zoom' || HERRAMIENTAS_DE_LA_FORMA[forma].includes(herramienta);

/** El precio y el importe por unidad de un elemento, como los dio el último cálculo guardado. */
export const costoDelElemento = (costos: readonly ElementoCosteado[], uid: string): ElementoCosteado | undefined =>
  uid === '' ? undefined : costos.find((c) => c.uid === uid);

/** El nombre corto con que se ve en el plano: su símbolo o las primeras letras. */
export const rotuloEnElPlano = (nombre: string, simbolo: string | null | undefined): string =>
  simbolo?.trim() || (nombre.length > 10 ? `${nombre.slice(0, 9).trim()}…` : nombre);

/**
 * Lo que da una unidad del artefacto contra lo que el presupuesto trae en esas mismas partidas. `diferencia` en pesos (positivo: el artefacto da más);
 * solo es `igual` si todo lo que lleva tiene partida e importe y la suma es la misma al centavo.
 */
export function contraElPresupuesto(elementos: readonly ElementoCosteado[]): { readonly presupuesto: number; readonly diferencia: number; readonly igual: boolean } | null {
  const puestos = elementos.filter((e) => e.va);
  const partidas = new Map<string, number>();
  for (const e of puestos) if (e.partida_id && e.presupuestado != null) partidas.set(`${e.clave}|${e.partida_id}`, Number(e.presupuestado));
  if (partidas.size === 0) return null;
  const presupuesto = [...partidas.values()].reduce((s, n) => s + n, 0);
  const suma = puestos.reduce((s, e) => s + (e.partida_id ? Number(e.importe ?? 0) : 0), 0);
  const completos = puestos.every((e) => e.partida_id && e.presupuestado != null && e.importe != null);
  const diferencia = Math.round((suma - presupuesto) * 100) / 100;
  return { presupuesto, diferencia, igual: completos && diferencia === 0 };
}

/** «Cada una» para lo que va por pieza; en lo demás, la unidad en que se cuesta. */
export const cadaQue = (por: string): string => (por === 'por pieza' ? 'Cada una' : `${por.charAt(0).toUpperCase()}${por.slice(1)}`);

/** Nombres de tipos en una frase: entre comillas, porque traen palabras como «solo en» o «Sin» que se confunden con ella. */
function entreComillas(nombres: readonly string[]): string {
  const citados = nombres.map((n) => `«${n}»`);
  return citados.length < 2 ? (citados[0] ?? '') : `${citados.slice(0, -1).join(', ')} y ${citados[citados.length - 1]}`;
}

/** Lo que de un elemento no es lo normal: se ve sin abrir «Más». */
export function loQueNoEsNormal(e: ElementoDelBorrador, tipos: Borrador['tipos']): string[] {
  const salida: string[] = [];
  if (!e.va) salida.push('no viene puesto');
  if (e.lugar === 'donde_arranca') salida.push('en la losa donde se para');
  if (e.cara) salida.push(e.cara === 'interior' ? 'cara interior' : 'cara de fachada');
  if (e.lados !== null) salida.push(`${e.lados} lados`);
  if (e.tipos !== null && tipos.length > 0) salida.push(`solo en ${entreComillas(tipos.filter((t) => e.tipos?.includes(t.clave)).map((t) => t.nombre)) || 'ningún tipo'}`);
  if (e.conceptos.length > 1) salida.push(e.conceptos.length === 2 ? '1 equivalente' : `${e.conceptos.length - 1} equivalentes`);
  if (e.regla === 'uno_cada' && e.con_extremos) salida.push('con los extremos');
  return salida;
}

/** El nombre de un elemento sacado de una descripción: lo que no cabe en `tope` letras se corta en una palabra completa y termina con «…». Como el servidor. */
export function nombreDeElemento(descripcion: string, tope = 80): string {
  const nombre = descripcion.trim().split(/\s+/).join(' ');
  if (nombre.length <= tope) return nombre;
  const cabe = nombre.slice(0, tope);
  const corte = cabe.lastIndexOf(' ');
  return `${(corte > 0 ? cabe.slice(0, corte) : cabe.slice(0, -1)).replace(/[ ,;:.]+$/, '')}…`;
}
