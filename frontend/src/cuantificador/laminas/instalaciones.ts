/**
 * Las láminas de agua (HID) y de drenaje (SAN): sobre la planta tenue, los muebles y salidas del servicio, sus tubos con su diámetro, las líneas con sus
 * letras y de dónde parten; a un lado la tubería y los muebles. Qué se dibuja, los diámetros y los metros llegan hechos del servidor. No dice por dónde va
 * cada tubo (muro, piso o losa): dibuja el recorrido guardado.
 */

import type { InstalacionDeLamina, MuebleDeInstalacion, PiezaDeInstalacion, TramoDeInstalacion, TuboDeInstalacion } from '@/api/generado/modelo';
import { fmtNum } from '@/lib/formato';

import { MUEBLES } from '../dibujo/muebles';
import { circulo, g, lapiz, linea, n, rect, type Nodo, type Punto } from '../dibujo/nodo';
import { recargar, type Muro } from '../dibujo/recargar';
import { claveDeSalida, SALIDAS } from '../dibujo/salidas';

import type { EntradaDeLamina, ResultadoDeLamina } from './alb';
import { cajasDeLinea, componerConFondo, nombresDeCuartos, type Lienzo } from './fondo';
import { t, type Celda, type Tabla } from './hoja';
import { anchoDe } from './letra';
import { seTocan, type CajaDeRotulo } from './lugares';
import { unidadesPorMetroEn } from './papel';

export type Servicio = 'hidraulica' | 'sanitaria';

/** Lo que separa los ejes de dos tubos distintos por el mismo lugar: 1.2 mm, para que dos líneas principales (0.7 mm de grueso) no se confundan. */
const CARRIL = 12;
/** El radio con que se dibuja una salida (coladera, registro, llave). */
const RADIO = 16;
const PASTILLA = 28;
/** El aire mínimo entre dos pastillas: 0.6 mm. */
const AIRE = 6;

/** El símbolo de una salida suelta, que no trae el de un artefacto. */
const DE_APARATO: Readonly<Record<string, string>> = {
  wc: 'WC', lavamanos: 'LAV', regadera: 'REG', tarja: 'TAR', tarja_asador: 'TAS', refrigerador: 'REF', lavadora: 'LVD', lavavajillas: 'LVJ',
  lavadero: 'LDO', vertedero: 'VER', boiler: 'BOI', hidroneumatico: 'HID', mini_split: 'MS', llave_nariz: 'LLN', coladera: 'COL', coladera_jardin: 'COLJ',
  ban: 'BAN', bap: 'BAP',
};

/** La llave del dibujo de una pieza, en `MUEBLES` o en `SALIDAS`; `null` si no tiene. */
export function figuraDe(p: Pick<PiezaDeInstalacion, 'simbolo' | 'aparato' | 'tipo'>): { mueble: string } | { salida: string } | null {
  const simbolo = p.simbolo ?? (p.aparato ? DE_APARATO[p.aparato] : undefined);
  if (!simbolo) return null;
  if (MUEBLES[simbolo]) return { mueble: simbolo };
  const salida = claveDeSalida(simbolo, p.tipo);
  return SALIDAS[salida] ? { salida } : null;
}

/** Las clases de los símbolos de la pantalla (`s-c`, `s-l`…), en la tinta de la lámina. */
const entintado = (nodo: Nodo, tinta: string): Nodo => {
  const clase = nodo.a.className;
  return { ...nodo, ...(clase ? { a: { ...nodo.a, className: String(clase).replace(/^s-(c|l|f|t)$/, `s-${tinta}-$1`) } } : {}), ...(nodo.h ? { h: nodo.h.map((h) => entintado(h, tinta)) } : {}) };
};

/** Las clases de cada tubo: continuo o cortado y su grueso, para que se distingan también en blanco y negro. */
export function claseDeTubo(servicio: Servicio, tubo: Pick<TuboDeInstalacion, 'clase' | 'principal' | 'estilo'>): string {
  const base = `i-${tubo.clase}${tubo.principal ? '-grueso' : ''}`;
  if (tubo.principal) return tubo.clase === 'ac' ? `${base} i-corte` : base;
  if (servicio === 'hidraulica') return tubo.clase === 'ac' ? `${base} i-corte` : base;
  const deDrenaje = ['i-medio i-corte', 'i-corto', 'i-punto', 'i-raya-punto'];
  return `${base} ${deDrenaje[tubo.estilo % deDrenaje.length]}`;
}

type Segmento = readonly [Punto, Punto];

const resta = (a: Punto, b: Punto): Punto => [a[0] - b[0], a[1] - b[1]];
const suma = (a: Punto, b: Punto): Punto => [a[0] + b[0], a[1] + b[1]];
const cruz = (a: Punto, b: Punto): number => a[0] * b[1] - a[1] * b[0];
const distancia = (a: Punto, b: Punto): number => Math.hypot(a[0] - b[0], a[1] - b[1]);
const unitario = (v: Punto): Punto => {
  const largo = Math.hypot(v[0], v[1]) || 1;
  return [v[0] / largo, v[1] / largo];
};
const distanciaATramo = (p: Punto, [a, b]: Segmento): number => {
  const v = resta(b, a);
  const f = Math.max(0, Math.min(1, ((p[0] - a[0]) * v[0] + (p[1] - a[1]) * v[1]) / (v[0] * v[0] + v[1] * v[1] || 1)));
  return distancia(p, [a[0] + v[0] * f, a[1] + v[1] * f]);
};

/** Hasta dónde se consideran el mismo punto o la misma recta, en unidades de la hoja. */
const JUNTOS = 3;
/** Lo más que un cruce puede alejar el extremo de un tramo de donde está trazado. */
const ALCANCE = 60;

/**
 * Los extremos de todos los tramos en la hoja, cada uno corrido a su carril. Una recta entera se corre hacia un mismo lado; al doblar, las líneas
 * principales se quedan del mismo lado del recorrido, y cada extremo llega hasta la línea de su servicio, aunque tenga que cruzar otra.
 */
function acomodar(l: Pick<Lienzo, 'H'>, tramos: readonly TramoDeInstalacion[]): Segmento[] {
  interface Recta { readonly o: Punto; readonly u: Punto; signo: 1 | -1; readonly suyos: number[] }
  const puestos = tramos.map((x): Segmento => [l.H([x.x1, x.y1]), l.H([x.x2, x.y2])]);
  const deMayorAMenor = puestos.map((_, i) => i).sort((i, j) => distancia(...puestos[j]!) - distancia(...puestos[i]!));
  const rectas: Recta[] = [];
  const rectaDe: Recta[] = [];
  for (const i of deMayorAMenor) {
    const [a, b] = puestos[i]!;
    let u = unitario(resta(b, a));
    // La recta siempre hacia el mismo lado: el carril no cambia con el sentido en que se trazó.
    if (u[0] < -1e-6 || (Math.abs(u[0]) <= 1e-6 && u[1] < 0)) u = [-u[0], -u[1]];
    let recta = rectas.find((r) => [a, b].every((p) => Math.abs(cruz(resta(p, r.o), r.u)) < JUNTOS));
    if (!recta) rectas.push((recta = { o: a, u, signo: 1, suyos: [] }));
    recta.suyos.push(i);
    rectaDe[i] = recta;
  }
  const corrimiento = (i: number): Punto => {
    const { u, signo } = rectaDe[i]!;
    const d = tramos[i]!.carril * CARRIL * signo;
    return [-u[1] * d, u[0] * d];
  };
  const paralelos = (i: number, j: number) => Math.abs(cruz(rectaDe[i]!.u, rectaDe[j]!.u)) < 0.05;

  // Al doblar, del mismo lado: se decide desde la recta con la línea principal más larga hacia las que tocan sus esquinas.
  const dobla = deMayorAMenor.filter((i) => tramos[i]!.principal && tramos[i]!.carril !== 0);
  const decididas = new Set<Recta>();
  for (const primero of dobla) {
    if (decididas.has(rectaDe[primero]!)) continue;
    const cola = [rectaDe[primero]!];
    decididas.add(cola[0]!);
    for (let recta = cola.shift(); recta; recta = cola.shift()) {
      for (const i of dobla.filter((k) => rectaDe[k] === recta)) {
        for (const j of dobla) {
          const nueva = rectaDe[j]!;
          if (decididas.has(nueva) || tramos[i]!.clase !== tramos[j]!.clase || paralelos(i, j)) continue;
          for (const [antes, esquina] of [puestos[i]!, [puestos[i]![1], puestos[i]![0]] as const]) {
            const despues = distancia(esquina, puestos[j]![0]) < JUNTOS ? puestos[j]![1] : distancia(esquina, puestos[j]![1]) < JUNTOS ? puestos[j]![0] : null;
            if (!despues || decididas.has(nueva)) continue;
            const llega = cruz(unitario(resta(esquina, antes)), corrimiento(i));
            const sale = cruz(unitario(resta(despues, esquina)), corrimiento(j));
            if (Math.sign(llega) !== Math.sign(sale)) nueva.signo = -1;
            decididas.add(nueva);
            cola.push(nueva);
          }
        }
      }
    }
  }

  return puestos.map((ab, i) => {
    const extremo = (p: Punto): Punto => {
      const corrido = suma(p, corrimiento(i));
      const llegan = deMayorAMenor.filter((j) => j !== i && tramos[j]!.clase === tramos[i]!.clase && !paralelos(i, j) && distanciaATramo(p, puestos[j]!) < JUNTOS);
      const j = llegan.find((k) => tramos[k]!.principal) ?? llegan[0];
      if (j === undefined) return corrido;
      const [u, v] = [rectaDe[i]!.u, rectaDe[j]!.u];
      const f = cruz(resta(suma(puestos[j]![0], corrimiento(j)), corrido), v) / cruz(u, v);
      const en: Punto = [corrido[0] + u[0] * f, corrido[1] + u[1] * f];
      return distancia(en, p) > ALCANCE ? corrido : en;
    };
    return [extremo(ab[0]), extremo(ab[1])];
  });
}

/** Si el trazo de `p` a `q` cruza el tramo (tocar su propio arranque en `p` no cuenta). */
function cruza(p: Punto, q: Punto, [a, b]: Segmento): boolean {
  const [r, s] = [resta(q, p), resta(b, a)];
  const d = cruz(r, s);
  if (Math.abs(d) < 1e-9) return false;
  const f = cruz(resta(a, p), s) / d;
  const h = cruz(resta(a, p), r) / d;
  return f > 0.02 && f <= 1 && h >= 0 && h <= 1;
}

interface Pieza {
  readonly nodo: Nodo;
  /** Su caja en la hoja. */
  readonly caja: CajaDeRotulo;
  readonly salida: boolean;
}

const cajaDe = (puntos: readonly Punto[]): CajaDeRotulo => {
  const xs = puntos.map((p) => p[0]);
  const ys = puntos.map((p) => p[1]);
  return { x1: Math.min(...xs), y1: Math.min(...ys), x2: Math.max(...xs), y2: Math.max(...ys) };
};

/** Cada mueble o salida recargado en su muro, como en el Cuantificador; se dibuja en metros del plano, con el giro y el espejo de la hoja. */
function piezasDe(inst: InstalacionDeLamina, l: Lienzo): Pieza[] {
  const mpu = l.metrosPorUnidad;
  const muros: Muro[] = l.planta.dibujo.muros.flatMap((m) =>
    m.puntos.slice(1).map((q, i) => ({ a: [m.puntos[i]![0] * mpu, m.puntos[i]![1] * mpu] as Punto, b: [q[0] * mpu, q[1] * mpu] as Punto, e: m.grosor })),
  );
  const puestas: { llave: string; x: number; y: number }[] = [];
  return inst.piezas.flatMap((p): Pieza[] => {
    const figura = figuraDe(p);
    if (!figura) return [];
    const llave = 'mueble' in figura ? figura.mueble : figura.salida;
    const [x, y] = [p.x * mpu, p.y * mpu];
    // El artefacto y la salida suelta del mismo mueble son uno solo en el dibujo.
    if (puestas.some((o) => o.llave === llave && Math.hypot(o.x - x, o.y - y) < 0.25)) return [];
    puestas.push({ llave, x, y });
    const mueble = 'mueble' in figura ? MUEBLES[figura.mueble]! : null;
    const salida = 'salida' in figura ? SALIDAS[figura.salida]! : null;
    const radio = RADIO / l.k;
    const [ancho, fondo] = mueble ? [mueble.ancho, mueble.fondo] : [0.2, 0.15];
    const alcance = mueble ? 0.6 : salida!.donde === 'muro' ? 0.45 : null;
    const r = alcance === null ? null : recargar([x, y], muros, ancho, fondo, alcance);
    const [cx, cy] = r ? r.p : [x, y];
    const giro = (r?.g ?? 0) + (p.giro ?? 0);
    const arriba = r || !mueble ? 0 : -fondo / 2;
    const rad = (giro * Math.PI) / 180;
    const enHoja = ([lx, ly]: Punto): Punto => l.H([(cx + lx * Math.cos(rad) - ly * Math.sin(rad)) / mpu, (cy + lx * Math.sin(rad) + ly * Math.cos(rad)) / mpu]);
    const esquinas: Punto[] = mueble
      ? [[-ancho / 2, arriba], [ancho / 2, arriba], [ancho / 2, arriba + fondo], [-ancho / 2, arriba + fondo]]
      : [[-radio * 1.6, salida!.donde === 'muro' ? 0 : -radio * 1.6], [radio * 1.6, salida!.donde === 'muro' ? 0 : -radio * 1.6], [radio * 1.6, radio * 2.2], [-radio * 1.6, radio * 2.2]];
    const dibujo = mueble
      ? mueble.dibuja(lapiz(l.k)).map((h) => entintado(h, 'tinta'))
      : salida!.dibuja(lapiz(RADIO)).map((h) => entintado(h, salida!.servicio));
    const nodo = g({ transform: `translate(${n(cx * l.k)} ${n(cy * l.k)}) rotate(${n(giro)}) translate(0 ${n(arriba * l.k)})` }, dibujo);
    return [{ nodo, caja: cajaDe(esquinas.map(enHoja)), salida: !mueble }];
  });
}

/**
 * Una pastilla del color del servicio con su texto en blanco, en el primer lugar libre junto al segmento: nunca encima de un tubo, ni del otro lado
 * de uno de `ajenos`, que se leería como de él.
 */
function pastilla(l: Lienzo, texto: string, clase: string, [a, b]: Segmento, ajenos: readonly Segmento[]): Nodo[] {
  const w = anchoDe(texto, 20, 600) + 12;
  const largo = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1;
  const normal: Punto = [-(b[1] - a[1]) / largo, (b[0] - a[0]) / largo];
  // Lo que hay que apartarse del tubo para no tocarlo, según hacia dónde corre.
  const junto = (Math.abs(normal[0]) * w + Math.abs(normal[1]) * PASTILLA) / 2 + 9;
  // Más grande que 1:50, los muebles ocupan más papel: la pastilla puede tener que apartarse más para librarlos.
  const grande = l.k > unidadesPorMetroEn(50);
  const distancias = [0, 22, 50, 80, 110, ...(grande ? [120] : []), 140, ...(grande ? [160, 200] : [])];
  const lugares = distancias.flatMap((mas) =>
    [0.5, 0.35, 0.65, 0.2, 0.8, 0.08, 0.92].flatMap((f) =>
      [-1, 1].flatMap((s): Punto[] => {
        const pie: Punto = [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f];
        const en: Punto = [pie[0] + normal[0] * s * (junto + mas), pie[1] + normal[1] * s * (junto + mas)];
        return ajenos.some((o) => cruza(pie, en, o)) ? [] : [en];
      }),
    ),
  );
  const caja = ([x, y]: Punto): CajaDeRotulo => ({ x1: x - w / 2, x2: x + w / 2, y1: y - PASTILLA / 2, y2: y + PASTILLA / 2 });
  // Fuera de los muros si se puede; si no, sobre uno, que la pastilla es opaca.
  const en = lugares.find((p) => l.sitio.libre(caja(p)) && !l.muros.some((m) => seTocan(m, caja(p)))) ?? lugares.find((p) => l.sitio.libre(caja(p)));
  if (!en) return [];
  const puesta = caja(en);
  l.sitio.ocupar({ x1: puesta.x1 - AIRE, y1: puesta.y1 - AIRE, x2: puesta.x2 + AIRE, y2: puesta.y2 + AIRE });
  return [rect(en[0] - w / 2, en[1] - PASTILLA / 2, w, PASTILLA, `${clase}-t`, 4), t(en[0], en[1] + 7, texto, 20, { ancla: 'middle', peso: 600, clase: 'blanco-t' })];
}

function capaDeInstalacion(e: EntradaDeLamina, inst: InstalacionDeLamina, servicio: Servicio, l: Lienzo): Nodo[] {
  const piezas = piezasDe(inst, l);
  for (const p of piezas) l.sitio.ocupar(p.caja);
  const origenes = inst.origenes.flatMap((o) => {
    const [x, y] = l.H([o.x, o.y]);
    l.sitio.ocupar({ x1: x - 20, y1: y - 20, x2: x + 20, y2: y + 20 });
    const tinta = servicio === 'hidraulica' ? 'af' : 'dr';
    return [circulo(x, y, 19, `i-${tinta}-t`), t(x, y + 9, o.letra, 24, { ancla: 'middle', peso: 600, clase: 'blanco-t' })];
  });
  const acomodados = acomodar(l, inst.tramos);
  const tramos = inst.tramos.map((x, i) => ({ x, ab: acomodados[i]! }));
  // Lo que queda a menos de 25 cm de un extremo es del mismo mueble.
  const ajenos = (ab: Segmento) => acomodados.filter((o) => o !== ab && !o.some((p) => ab.some((q) => distancia(p, q) < 0.25 * l.k)));
  const tubos = tramos.map(({ x, ab: [a, b] }) => {
    for (const c of cajasDeLinea(a, b, x.principal ? 5 : 3)) l.sitio.ocupar(c);
    return linea(a[0], a[1], b[0], b[1], claseDeTubo(servicio, x));
  });

  // Las letras de cada línea (en sus tramos largos, al menos una vez) y el diámetro de cada ramal.
  const largo = ({ ab: [a, b] }: (typeof tramos)[number]) => Math.hypot(b[0] - a[0], b[1] - a[1]);
  const deMayorAMenor = [...tramos].sort((p, q) => largo(q) - largo(p));
  const rotulos: Nodo[] = [];
  const conLetra = new Set<string>();
  for (const s of deMayorAMenor.filter((s) => s.x.principal)) {
    if (conLetra.has(s.x.rotulo) && largo(s) < 2.5 * l.k) continue;
    const puesta = pastilla(l, s.x.rotulo, `i-${s.x.clase}`, s.ab, ajenos(s.ab));
    if (puesta.length) conLetra.add(s.x.rotulo);
    rotulos.push(...puesta);
  }
  const dichos = new Set<number>();
  for (const s of deMayorAMenor.filter((s) => !s.x.principal)) {
    const suyos = s.x.recorridos.map((r) => r * 100 + s.x.estilo);
    if (suyos.every((r) => dichos.has(r))) continue;
    const puesta = pastilla(l, s.x.rotulo, `i-${s.x.clase}`, s.ab, ajenos(s.ab));
    if (puesta.length) for (const r of suyos) dichos.add(r);
    rotulos.push(...puesta);
  }

  const muebles = piezas.filter((p) => !p.salida).map((p) => p.nodo);
  const salidas = piezas.filter((p) => p.salida).map((p) => p.nodo);
  return [
    g({ transform: l.enPlano }, muebles),
    ...tubos,
    g({ transform: l.enPlano }, salidas),
    ...nombresDeCuartos(l, e.datos.cuartos ?? []),
    ...origenes,
    ...rotulos,
  ];
}

// ── Las tablas ─────────────────────────────────────────────────────────────────────────────────────

const muestraDeTubo = (servicio: Servicio, tubo: TuboDeInstalacion): Celda => ({
  dibujo: (x, y) => [linea(x + 14, y + 20, x + 128, y + 20, claseDeTubo(servicio, tubo))],
});

type Extension = [number, number, number, number];

/** La caja de un dibujo de `lapiz` (rectángulos, círculos, elipses y caminos de rectas y medias lunas), a partir de `desde`. */
function extensionDe(nodos: readonly Nodo[], desde: Extension): Extension {
  return nodos.reduce<Extension>(([x1, y1, x2, y2], { e, a }) => {
    const v = (k: string) => Number(a[k] ?? 0);
    let puntos: Punto[] = [];
    if (e === 'rect') puntos = [[v('x'), v('y')], [v('x') + v('width'), v('y') + v('height')]];
    else if (e === 'circle') puntos = [[v('cx') - v('r'), v('cy') - v('r')], [v('cx') + v('r'), v('cy') + v('r')]];
    else if (e === 'ellipse') puntos = [[v('cx') - v('rx'), v('cy') - v('ry')], [v('cx') + v('rx'), v('cy') + v('ry')]];
    else if (e === 'path') {
      puntos = [...String(a.d).matchAll(/[ML](-?[\d.]+) (-?[\d.]+)|A([\d.]+) [\d.]+ 0 0 0 (-?[\d.]+) (-?[\d.]+)/g)].flatMap((m): Punto[] =>
        m[1] !== undefined ? [[Number(m[1]), Number(m[2])]] : [[Number(m[4]), Number(m[5])], [Number(m[4]) - Number(m[3]), Number(m[5]) + Number(m[3])]],
      );
    }
    return puntos.reduce<Extension>(([p, q, r, s], [x, y]) => [Math.min(p, x), Math.min(q, y), Math.max(r, x), Math.max(s, y)], [x1, y1, x2, y2]);
  }, desde);
}

const muestraDeMueble = (m: MuebleDeInstalacion): Celda => {
  const figura = figuraDe(m);
  return {
    alto: 60,
    dibujo: (x, y) => {
      if (!figura) return [];
      if ('salida' in figura) {
        const s = SALIDAS[figura.salida]!;
        const abajo = s.donde === 'muro' ? y + 14 : y + 30;
        return [g({ transform: `translate(${n(x + 48)} ${n(abajo)})` }, s.dibuja(lapiz(RADIO)).map((h) => entintado(h, s.servicio)))];
      }
      const mueble = MUEBLES[figura.mueble]!;
      // Lo que de verdad se dibuja: puede salirse de su ancho y fondo (las flechas de aire de un mini split).
      const [x1, y1, x2, y2] = extensionDe(mueble.dibuja(lapiz(100)), [-mueble.ancho * 50, 0, mueble.ancho * 50, mueble.fondo * 100]).map((v) => v / 100) as Extension;
      const k = Math.min(80 / (x2 - x1), 46 / (y2 - y1));
      return [g({ transform: `translate(${n(x + 48 - ((x1 + x2) / 2) * k)} ${n(y + 30 - ((y1 + y2) / 2) * k)})` }, mueble.dibuja(lapiz(k)).map((h) => entintado(h, 'tinta')))];
    },
  };
};

export function tablasDeInstalacion(inst: InstalacionDeLamina, servicio: Servicio, cantidades: boolean): Tabla[] {
  const agua = servicio === 'hidraulica';
  const tuberia: Tabla = {
    titulo: 'Tubería',
    vacia: agua ? 'No hay tubería de agua trazada en esta hoja.' : 'No hay drenaje trazado en esta hoja.',
    columnas: [{ titulo: 'Línea', ancho: 150 }, { titulo: 'Qué es' }, ...(cantidades ? [{ titulo: 'Metros', ancho: 160, derecha: true }] : [])],
    filas: inst.tubos.map((tubo) => [muestraDeTubo(servicio, tubo), tubo.texto, ...(cantidades ? [tubo.metros == null ? 'Sin medir' : `${fmtNum(tubo.metros)} m`] : [])]),
  };
  const de = (v: string | null | undefined) => v ?? '–';
  const muebles: Tabla = {
    titulo: agua ? 'Muebles' : 'Muebles y coladeras',
    vacia: agua ? 'No hay muebles de agua en esta hoja.' : 'No hay muebles ni coladeras con desagüe en esta hoja.',
    columnas: [
      { titulo: 'Símbolo', ancho: 120 },
      { titulo: 'Mueble' },
      ...(agua ? [{ titulo: 'Agua fría', ancho: 210 }, { titulo: 'Agua caliente', ancho: 210 }] : [{ titulo: 'Desagüe', ancho: 260 }]),
      ...(cantidades ? [{ titulo: 'Piezas', ancho: 120, derecha: true }] : []),
    ],
    filas: inst.muebles.map((m) => [
      muestraDeMueble(m), m.nombre, ...(agua ? [de(m.fria), de(m.caliente)] : [de(m.desague)]), ...(cantidades ? [String(m.piezas)] : []),
    ]),
  };
  return [tuberia, muebles];
}

function laminaDeInstalacion(e: EntradaDeLamina, servicio: Servicio): ResultadoDeLamina {
  const inst = e.datos.instalaciones?.[servicio];
  const motivo = e.datos.motivo_sin_laminas ?? (inst ? inst.motivo : 'Las instalaciones todavía no están disponibles: falta actualizar el servidor');
  if (motivo || !inst) return { laminas: [], escala: null, motivo: motivo! };
  const agua = servicio === 'hidraulica';
  return componerConFondo(e, {
    tipo: agua ? 'HID' : 'SAN',
    titulo: agua ? 'Instalación hidráulica' : 'Instalación sanitaria',
    contenido: [
      agua ? 'Agua fría y caliente, con sus diámetros' : 'Drenaje y ramales, con sus diámetros',
      agua ? 'Muebles y lo que llega a cada uno' : 'Muebles, coladeras y su desagüe',
      ...(e.cantidades ? ['Metros y piezas'] : []),
    ],
    capa: (l) => capaDeInstalacion(e, inst, servicio, l),
    puntos: [...inst.origenes.map((o): Punto => [o.x, o.y]), ...inst.tramos.flatMap((x): Punto[] => [[x.x1, x.y1], [x.x2, x.y2]])],
    tablas: tablasDeInstalacion(inst, servicio, e.cantidades),
    notas: inst.notas.filter((nota) => e.cantidades || !nota.startsWith('Metros:')),
  });
}

export const laminaDeAgua = (e: EntradaDeLamina): ResultadoDeLamina => laminaDeInstalacion(e, 'hidraulica');
export const laminaDeDrenaje = (e: EntradaDeLamina): ResultadoDeLamina => laminaDeInstalacion(e, 'sanitaria');
