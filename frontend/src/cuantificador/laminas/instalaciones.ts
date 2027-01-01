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

/** Los extremos de un tramo en la hoja, corrido a su carril siempre hacia el mismo lado de la hoja. */
function enLaHoja(l: Pick<Lienzo, 'H'>, t0: TramoDeInstalacion): [Punto, Punto] {
  const [a, b] = [l.H([t0.x1, t0.y1]), l.H([t0.x2, t0.y2])];
  if (t0.carril === 0) return [a, b];
  const largo = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1;
  let [ux, uy] = [(b[0] - a[0]) / largo, (b[1] - a[1]) / largo];
  if (ux < -1e-6 || (Math.abs(ux) <= 1e-6 && uy < 0)) [ux, uy] = [-ux, -uy];
  const corre = (p: Punto): Punto => [p[0] - uy * t0.carril * CARRIL, p[1] + ux * t0.carril * CARRIL];
  return [corre(a), corre(b)];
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

/** Una pastilla del color del servicio con su texto en blanco, en el primer lugar libre junto al segmento (nunca encima de un tubo). */
function pastilla(l: Lienzo, texto: string, clase: string, a: Punto, b: Punto): Nodo[] {
  const w = anchoDe(texto, 20, 600) + 12;
  const largo = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1;
  const normal: Punto = [-(b[1] - a[1]) / largo, (b[0] - a[0]) / largo];
  // Lo que hay que apartarse del tubo para no tocarlo, según hacia dónde corre.
  const junto = (Math.abs(normal[0]) * w + Math.abs(normal[1]) * PASTILLA) / 2 + 9;
  // Más grande que 1:50, los muebles ocupan más papel: la pastilla puede tener que apartarse más para librarlos.
  const masLejos = l.k > unidadesPorMetroEn(50) ? [120, 160, 200] : [];
  const lugares = [0, 22, 50, 80, ...masLejos].flatMap((mas) =>
    [0.5, 0.35, 0.65, 0.2, 0.8, 0.08, 0.92].flatMap((f) =>
      [-1, 1].map((s): Punto => [a[0] + (b[0] - a[0]) * f + normal[0] * s * (junto + mas), a[1] + (b[1] - a[1]) * f + normal[1] * s * (junto + mas)]),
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
  const tramos = inst.tramos.map((x) => ({ x, ab: enLaHoja(l, x) }));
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
    const puesta = pastilla(l, s.x.rotulo, `i-${s.x.clase}`, ...s.ab);
    if (puesta.length) conLetra.add(s.x.rotulo);
    rotulos.push(...puesta);
  }
  const dichos = new Set<number>();
  for (const s of deMayorAMenor.filter((s) => !s.x.principal)) {
    const suyos = s.x.recorridos.map((r) => r * 100 + s.x.estilo);
    if (suyos.every((r) => dichos.has(r))) continue;
    const puesta = pastilla(l, s.x.rotulo, `i-${s.x.clase}`, ...s.ab);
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
      const k = Math.min(80 / mueble.ancho, 46 / mueble.fondo);
      return [g({ transform: `translate(${n(x + 48)} ${n(y + 30 - (mueble.fondo * k) / 2)})` }, mueble.dibuja(lapiz(k)).map((h) => entintado(h, 'tinta')))];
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
