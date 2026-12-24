/**
 * La fila de «Trazar muro»: la cadena avanza con cada clic y los tramos se guardan uno detrás de otro, en orden.
 *
 * Un clic no espera a que se guarde el anterior: su punto es de inmediato el arranque del siguiente muro. Cada vértice recuerda el nodo que le tocó al
 * guardarse, así que el tramo que sigue (o el que cierra la figura) sale de ese nodo y no de unas coordenadas. No sabe de React ni de la API: quien
 * la usa le da, con cada clic, cómo guardar ese tramo con lo que había elegido en ese momento.
 */

import type { Punto } from './geometria';

/** Un punto clicado o un nodo de la red; `nodoId` se llena al guardarse el tramo que lo crea. */
export interface Vertice {
  readonly punto: Punto;
  nodoId: string | null;
}

/** Un extremo como lo pide el servidor: el nodo, si ya lo hay; si no, sus coordenadas. */
export type Extremo = { nodo_id: string } | { x: number; y: number };

export interface TramoGuardado {
  readonly nodoIniId: string;
  readonly nodoFinId: string;
}

export interface FalloDeLaCola {
  readonly causa: unknown;
  /** El que falló y los que ya no se mandaron. */
  readonly sinGuardar: number;
}

export interface ClicDeMuro {
  /** La hoja donde se clica: solo se engancha a lo de la misma. */
  readonly hoja: string;
  readonly punto: Punto;
  /** A cuánto se engancha, en unidades de plano. */
  readonly tolerancia: number;
  /** El nodo de la red que quedó a esa distancia, si hay alguno. */
  readonly nodo: { readonly id: string; readonly punto: Punto } | null;
  /** Manda el tramo. `sigueEnLaCadena` dice si al guardarse todavía se está trazando esa cadena. */
  readonly guardar: (desde: Extremo, hasta: Extremo, sigueEnLaCadena: () => boolean) => Promise<TramoGuardado>;
  readonly alFallar: (fallo: FalloDeLaCola) => void;
}

export interface EstadoDeLaCola {
  /** Todos los puntos de la cadena en curso, guardados o no; vacío si no hay cadena. */
  readonly cadena: readonly Punto[];
  /** Lo que todavía no está guardado, para verlo: desde el arranque del primer tramo sin guardar hasta el último clic. */
  readonly sinGuardar: readonly Punto[];
  /** Cuántos tramos faltan por guardar, de esta cadena o de las anteriores. */
  readonly pendientes: number;
}

interface Tramo {
  readonly cadena: number;
  readonly hoja: string;
  /** Posición de `desde` en su cadena. */
  readonly indice: number;
  readonly desde: Vertice;
  readonly hasta: Vertice;
  readonly guardar: ClicDeMuro['guardar'];
  readonly alFallar: ClicDeMuro['alFallar'];
}

const distancia = (a: Punto, b: Punto) => Math.hypot(a[0] - b[0], a[1] - b[1]);
const extremoDe = (v: Vertice): Extremo => (v.nodoId !== null ? { nodo_id: v.nodoId } : { x: v.punto[0], y: v.punto[1] });

export function crearColaDeTramos() {
  let cadena: Vertice[] = [];
  let numero = 0;
  let fila: Tramo[] = [];
  let enviando = false;
  const oyentes = new Set<() => void>();

  function fotografia(): EstadoDeLaCola {
    const primero = fila.filter((t) => t.cadena === numero).reduce((min, t) => Math.min(min, t.indice), cadena.length - 1);
    return { cadena: cadena.map((v) => v.punto), sinGuardar: cadena.slice(Math.max(primero, 0)).map((v) => v.punto), pendientes: fila.length };
  }
  let estado = fotografia();

  function avisar() {
    estado = fotografia();
    for (const oyente of oyentes) oyente();
  }

  /** El vértice (de la cadena o de lo que falta por guardar) más cercano al clic, o el nodo de la red si está más cerca. */
  function engancharA({ hoja, punto, tolerancia, nodo }: ClicDeMuro): Vertice {
    let mejor: Vertice | null = null;
    let menor = Math.max(tolerancia, 0);
    for (const v of [...cadena, ...fila.filter((t) => t.hoja === hoja).flatMap((t) => [t.desde, t.hasta])]) {
      const d = distancia(v.punto, punto);
      if (d <= menor) {
        mejor = v;
        menor = d;
      }
    }
    if (nodo && (mejor === null || (mejor.nodoId !== nodo.id && distancia(nodo.punto, punto) < menor))) return { punto: nodo.punto, nodoId: nodo.id };
    return mejor ?? { punto, nodoId: null };
  }

  async function enviar() {
    if (enviando) return;
    enviando = true;
    for (let tramo = fila[0]; tramo !== undefined; tramo = fila[0]) {
      const actual = tramo;
      try {
        const r = await actual.guardar(extremoDe(actual.desde), extremoDe(actual.hasta), () => actual.cadena === numero && cadena.length > 0);
        actual.desde.nodoId = r.nodoIniId;
        actual.hasta.nodoId = r.nodoFinId;
        fila = fila.slice(1);
        avisar();
      } catch (causa) {
        const sinGuardar = fila.length;
        // La cadena en curso vuelve al arranque de su primer tramo que no se guardó; una ya terminada no se reabre.
        const primero = fila.find((t) => t.cadena === numero);
        if (primero && cadena.length > 0) cadena = cadena.slice(0, primero.indice + 1);
        fila = [];
        avisar();
        actual.alFallar({ causa, sinGuardar });
      }
    }
    enviando = false;
  }

  return {
    estado: () => estado,
    suscribir(oyente: () => void) {
      oyentes.add(oyente);
      return () => void oyentes.delete(oyente);
    },
    /** Un clic: empieza la cadena o le agrega un tramo. Sobre el mismo arranque (doble clic) no hace nada. */
    clic(c: ClicDeMuro): void {
      const vertice = engancharA(c);
      const desde = cadena[cadena.length - 1];
      if (desde === undefined) {
        numero += 1;
        cadena = [vertice];
        avisar();
        return;
      }
      if (vertice === desde || (vertice.nodoId !== null && vertice.nodoId === desde.nodoId)) return;
      fila = [...fila, { cadena: numero, hoja: c.hoja, indice: cadena.length - 1, desde, hasta: vertice, guardar: c.guardar, alFallar: c.alFallar }];
      cadena = [...cadena, vertice];
      avisar();
      void enviar();
    },
    /** Esc, otra herramienta u otra hoja: lo clicado se sigue guardando y ya no se continúa. */
    cortar(): void {
      if (cadena.length === 0) return;
      cadena = [];
      avisar();
    },
    /** Retroceso: quita el primer punto de una cadena que aún no tiene tramos. Un tramo ya clicado no se quita así. */
    retroceder(): void {
      if (cadena.length === 1) this.cortar();
    },
  };
}
