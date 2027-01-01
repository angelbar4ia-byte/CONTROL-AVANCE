/**
 * Los rótulos por importancia: cada uno prueba sus lugares y el que no cabe no sale (de cerca hay más sitio y salen más). Las cajas van como se ven en
 * pantalla, derechas. Orden: líneas principales, vanos, muebles, losa, salidas, castillos; el de lo elegido sale siempre.
 */

export interface Caja {
  readonly x1: number;
  readonly y1: number;
  readonly x2: number;
  readonly y2: number;
}

/** Un obstáculo; `puerta`: el giro de una puerta, que un rótulo de vano puede rozar. */
export interface Ocupado extends Caja {
  readonly puerta?: boolean;
}

/** Un lugar posible: el ancla y de qué lado de ella queda el texto (`1` a la derecha, `-1` a la izquierda, `0` centrado). */
export interface Lugar {
  readonly x: number;
  readonly y: number;
  readonly lado: -1 | 0 | 1;
}

export const PRIORIDAD = { elegido: -1, linea: 0, vano: 1, mueble: 2, losa: 3, salida: 4, castillo: 5, circuito: 6 } as const;

export interface Peticion {
  readonly id: string;
  readonly texto: string;
  readonly clase: string;
  readonly prioridad: number;
  readonly letra: number;
  readonly caja?: boolean;
  readonly lugares: readonly Lugar[];
}

export interface Rotulo extends Peticion {
  readonly caben: Caja;
}

export function cajaDelRotulo(p: Peticion, l: Lugar): Caja {
  // La tipografía del plano es de ancho fijo: cada letra mide 0.6 de su alto.
  const ancho = p.texto.length * p.letra * 0.605 + (p.caja ? 9 : 2);
  const alto = p.letra + (p.caja ? 6 : 2);
  const x1 = l.lado === 0 ? l.x - ancho / 2 : l.lado > 0 ? l.x : l.x - ancho;
  return { x1, y1: l.y - alto / 2, x2: x1 + ancho, y2: l.y + alto / 2 };
}

const choca = (a: Caja, b: Caja, holgura: number) => a.x1 < b.x2 + holgura && a.x2 > b.x1 - holgura && a.y1 < b.y2 + holgura && a.y2 > b.y1 - holgura;

/** Cuántos pixeles tiene cada celda del índice: comparar solo con lo cercano mantiene ágil una hoja con cientos de piezas. */
const CELDA = 96;

class Indice<T extends Caja> {
  private readonly celdas = new Map<string, T[]>();

  private recorre(c: Caja, holgura: number, hacer: (clave: string) => boolean): boolean {
    for (let i = Math.floor((c.x1 - holgura) / CELDA); i <= Math.floor((c.x2 + holgura) / CELDA); i += 1) {
      for (let j = Math.floor((c.y1 - holgura) / CELDA); j <= Math.floor((c.y2 + holgura) / CELDA); j += 1) {
        if (hacer(`${i},${j}`)) return true;
      }
    }
    return false;
  }

  meter(c: T): void {
    this.recorre(c, 0, (k) => {
      const lista = this.celdas.get(k);
      if (lista) lista.push(c);
      else this.celdas.set(k, [c]);
      return false;
    });
  }

  alguno(c: Caja, holgura: number, cumple: (otro: T) => boolean): boolean {
    return this.recorre(c, holgura, (k) => this.celdas.get(k)?.some(cumple) ?? false);
  }
}

/**
 * `ocupado`: piezas que un rótulo no tapa; `paredes`: los muros. Los de mayor importancia (hasta vano) tienen una segunda vuelta en la que solo se evitan
 * entre ellos, para que no se pierdan.
 */
export function colocarRotulos(peticiones: readonly Peticion[], ocupado: readonly Ocupado[], paredes: readonly Caja[]): Rotulo[] {
  const piezas = new Indice<Ocupado>();
  ocupado.forEach((o) => piezas.meter(o));
  const muros = new Indice<Caja>();
  paredes.forEach((p) => muros.meter(p));
  const puestos = new Indice<Caja>();
  const salida: Rotulo[] = [];
  for (const p of [...peticiones].sort((a, b) => a.prioridad - b.prioridad)) {
    const cabe = (l: Lugar, estricto: boolean): Caja | null => {
      const c = cajaDelRotulo(p, l);
      if (puestos.alguno(c, 2, (o) => choca(c, o, 2))) return null;
      if (!estricto) return c;
      if (piezas.alguno(c, 2, (o) => choca(c, o, p.prioridad === PRIORIDAD.vano && o.puerta ? -2 : 1))) return null;
      return muros.alguno(c, 0, (o) => choca(c, o, 0)) ? null : c;
    };
    let caben: Caja | null = null;
    for (const estricto of p.prioridad > PRIORIDAD.vano ? [true] : [true, false]) {
      for (const l of p.lugares) if ((caben = cabe(l, estricto))) break;
      if (caben) break;
    }
    if (!caben && p.prioridad === PRIORIDAD.elegido && p.lugares[0]) caben = cajaDelRotulo(p, p.lugares[0]);
    if (!caben) continue;
    puestos.meter(caben);
    salida.push({ ...p, caben });
  }
  return salida;
}
