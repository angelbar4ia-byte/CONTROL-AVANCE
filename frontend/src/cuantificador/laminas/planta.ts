/**
 * La planta de una lámina: muros achurados por material, castillos, vanos con su clave, cuartos, ejes y cotas. Todo sale de lo trazado y de lo que
 * dice el servidor; las posiciones de las cotas se miden sobre el dibujo ya como se ve la hoja (girada o en espejo).
 */

import type { CastilloEnPlanta, CuartoDeLamina, EjeDeLamina } from '@/api/generado/modelo';

import type { DatosDelDibujo } from '../dibujo/datos';
import { figuraDeVano, toca, type Tramo, type VanoDeEscena } from '../dibujo/escena';
import { camino, circulo, g, linea, n, rect, trazo, type Nodo, type Punto } from '../dibujo/nodo';
import { transformacionDeVista, type VistaDelPlano } from '../vista';

import { achurado } from './achurado';
import { cadena, type Cadena } from './cotas';
import { t } from './hoja';
import { anchoDe } from './letra';
import { cajaDeSegmento, ocupacion, seTocan, type CajaDeRotulo } from './lugares';
import { unidadesPorMetroEn } from './papel';

export interface DatosDePlanta {
  readonly dibujo: DatosDelDibujo;
  readonly vanos: readonly VanoDeEscena[];
  readonly castillos: readonly CastilloEnPlanta[];
  readonly cuartos: readonly CuartoDeLamina[];
  readonly ejes: readonly EjeDeLamina[];
  /** Trazo → la clave de su renglón en la tabla de muros («M-1»). */
  readonly marcas: ReadonlyMap<string, string>;
  /** El castillo que va sin clave en la planta (lo dice una nota). */
  readonly castilloSinClave?: string | null;
  readonly vista: VistaDelPlano;
  readonly metrosPorUnidad: number;
}

/** Lo que las cotas y los globos de los ejes piden alrededor de la planta, en unidades de dibujo. */
export const ALREDEDOR = { antes: 270, despues: 130, abajo: 110 } as const;
const A_VANOS = 75;
const A_EJES = 123;
const A_TOTAL = 171;
const A_GLOBO = 233;
const RADIO_DE_GLOBO = 30;

/** Las esquinas del cuerpo de cada tramo de muro, en unidades de plano; el cuerpo se alarga medio grosor donde llega a otro. */
function cuerpos(d: DatosDePlanta) {
  const porUnidad = d.metrosPorUnidad;
  const tramos: (Tramo & { id: string; material: (typeof d.dibujo.muros)[number]['material'] })[] = [];
  for (const m of d.dibujo.muros) {
    for (let i = 1; i < m.puntos.length; i += 1) {
      tramos.push({ id: m.id, material: m.material, a: m.puntos[i - 1]!, b: m.puntos[i]!, e: m.grosor / porUnidad });
    }
  }
  return tramos.map((s) => {
    const dx = s.b[0] - s.a[0];
    const dy = s.b[1] - s.a[1];
    const l = Math.hypot(dx, dy) || 1;
    const u: Punto = [dx / l, dy / l];
    const v: Punto = [-u[1] * (s.e / 2), u[0] * (s.e / 2)];
    // `toca` compara en unidades de plano: su holgura de 2 cm se escala con la hoja.
    const escalado = (p: Punto): Punto => [p[0] * porUnidad, p[1] * porUnidad];
    const llega = (p: Punto) => tramos.some((o) => o !== s && toca(escalado(p), { a: escalado(o.a), b: escalado(o.b), e: o.e * porUnidad }));
    const a: Punto = llega(s.a) ? [s.a[0] - (u[0] * s.e) / 2, s.a[1] - (u[1] * s.e) / 2] : s.a;
    const b: Punto = llega(s.b) ? [s.b[0] + (u[0] * s.e) / 2, s.b[1] + (u[1] * s.e) / 2] : s.b;
    const anillo: Punto[] = [[a[0] + v[0], a[1] + v[1]], [b[0] + v[0], b[1] + v[1]], [b[0] - v[0], b[1] - v[1]], [a[0] - v[0], a[1] - v[1]]];
    return { ...s, anillo };
  });
}

/** La planta en metros como se ve. */
export function medirPlanta(d: DatosDePlanta) {
  const vista = transformacionDeVista(d.vista);
  const ver = (p: Punto): Punto => {
    const [x, y] = vista.aplicar(p);
    return [x * d.metrosPorUnidad, y * d.metrosPorUnidad];
  };
  const muros = cuerpos(d);
  const puntos = muros.flatMap((m) => m.anillo.map(ver));
  const ejesX: number[] = [];
  const ejesY: number[] = [];
  const ejes = d.ejes.map((e) => {
    const [x, y] = ver(e.sentido === 'x' ? [e.posicion, 0] : [0, e.posicion]);
    const en = e.vertical ? x : y;
    (e.vertical ? ejesX : ejesY).push(en);
    return { ...e, en };
  });
  ejesX.sort((a, b) => a - b);
  ejesY.sort((a, b) => a - b);
  const xs = [...puntos.map((p) => p[0]), ...ejesX];
  const ys = [...puntos.map((p) => p[1]), ...ejesY];
  const caja = xs.length
    ? { x1: Math.min(...xs), y1: Math.min(...ys), x2: Math.max(...xs), y2: Math.max(...ys) }
    : { x1: 0, y1: 0, x2: 1, y2: 1 };
  return { vista, ver, muros, ejes, ejesX, ejesY, caja };
}

/** Cada línea de muro partida donde le llega o la cruza otro: esos son sus tramos en el plano (entre esquina y esquina). */
export function tramosEntreCruces(muros: readonly { readonly id: string; readonly a: Punto; readonly b: Punto; readonly e: number }[]) {
  return muros.flatMap((m) => {
    const d: Punto = [m.b[0] - m.a[0], m.b[1] - m.a[1]];
    const largo = Math.hypot(d[0], d[1]) || 1;
    const cortes = [0, 1];
    for (const o of muros) {
      if (o === m) continue;
      for (const q of [o.a, o.b]) {
        const f = ((q[0] - m.a[0]) * d[0] + (q[1] - m.a[1]) * d[1]) / (largo * largo);
        const fuera = Math.abs((q[0] - m.a[0]) * d[1] - (q[1] - m.a[1]) * d[0]) / largo;
        if (f > m.e / largo && f < 1 - m.e / largo && fuera <= (m.e + o.e) / 2) cortes.push(f);
      }
    }
    cortes.sort((x, y) => x - y);
    const en = (f: number): Punto => [m.a[0] + d[0] * f, m.a[1] + d[1] * f];
    return cortes.slice(1).flatMap((f, i) => ((f - cortes[i]!) * largo > m.e ? [{ ...m, a: en(cortes[i]!), b: en(f) }] : []));
  });
}

interface VanoVisto {
  readonly v: VanoDeEscena;
  readonly centro: Punto;
  /** Corre de izquierda a derecha en la hoja. */
  readonly acostado: boolean;
  readonly ancho: number;
  /** Hacia dónde abre, en la hoja: -1 arriba o izquierda, 1 abajo o derecha. */
  readonly abre: number;
  /** Su muro va a escuadra con la hoja. En diagonal no lleva cota: su ancho sobre un eje horizontal o vertical no sería el suyo. */
  readonly derecho: boolean;
  /** En qué orilla de la casa está; `null`: interior. */
  readonly lado: 'arriba' | 'abajo' | 'izquierda' | 'derecha' | null;
}

const ORILLA_M = 0.35;
const ESCUADRA_GRADOS = 2;

function vanosVistos(d: DatosDePlanta, p: ReturnType<typeof medirPlanta>): VanoVisto[] {
  return d.vanos.map((v) => {
    const r = (v.angulo * Math.PI) / 180;
    const [cx, cy] = p.ver([v.x, v.y]);
    const u = p.vista.aplicar([Math.cos(r), Math.sin(r)]);
    const derecha = p.vista.aplicar([-Math.sin(r), Math.cos(r)]);
    const acostado = Math.abs(u[0]) >= Math.abs(u[1]);
    const lado = v.ladoHoja === 1 ? 1 : -1;
    const abre = Math.sign((acostado ? derecha[1] : derecha[0]) * lado) || 1;
    const cerca = (a: number, b: number | undefined) => b !== undefined && Math.abs(a - b) <= ORILLA_M;
    const inclinacion = (Math.atan2(Math.abs(u[1]), Math.abs(u[0])) * 180) / Math.PI;
    const derecho = Math.min(inclinacion, 90 - inclinacion) <= ESCUADRA_GRADOS;
    const orilla = !derecho
      ? null
      : acostado
      ? cerca(cy, p.ejesY[0]) ? 'arriba' : cerca(cy, p.ejesY.at(-1)) ? 'abajo' : null
      : cerca(cx, p.ejesX[0]) ? 'izquierda' : cerca(cx, p.ejesX.at(-1)) ? 'derecha' : null;
    return { v, centro: [cx, cy] as const, acostado, ancho: v.anchoPlano * d.metrosPorUnidad, abre, derecho, lado: orilla };
  });
}

/** Si hay algún vano que se queda sin cota por ir en diagonal. */
export const hayVanosEnDiagonal = (d: DatosDePlanta): boolean => vanosVistos(d, medirPlanta(d)).some((v) => !v.derecho);

/** Las cadenas de una orilla: la de sus vanos y, arriba y a la izquierda, la de ejes y la total. */
export function cadenasDeLaOrilla(ejes: readonly number[], vanos: readonly { readonly en: number; readonly ancho: number }[]) {
  const cero = ejes[0] ?? 0;
  const relativo = (m: number) => m - cero;
  const extremos = ejes.length ? [relativo(ejes[0]!), relativo(ejes.at(-1)!)] : [];
  return {
    cero,
    vanos: vanos.length ? cadena([...extremos, ...vanos.flatMap((v) => [relativo(v.en) - v.ancho / 2, relativo(v.en) + v.ancho / 2])]) : null,
    ejes: cadena(ejes.map(relativo)),
    total: cadena(extremos),
  };
}

const CIFRA = 22;

/** Las líneas de las cadenas y sus cifras, que se colocan al final, cuando ya se sabe por dónde pasa todo. */
interface Cotas {
  readonly lineas: Nodo[];
  readonly segmentos: CajaDeRotulo[];
  readonly cifras: CifraPorColocar[];
}

interface CifraPorColocar {
  readonly texto: string;
  readonly acostada: boolean;
  /** La coordenada de la línea de la cadena. */
  readonly a: number;
  /** El tramo, a lo largo de la cadena. */
  readonly u0: number;
  readonly u1: number;
  readonly primera: boolean;
  readonly ultima: boolean;
}

/** Una cadena de cotas sobre una recta horizontal (`acostada`) o vertical; `a` es la coordenada fija y `lugar` convierte metros a la hoja. */
function trazaCadena(cotas: Cotas, c: Cadena, acostada: boolean, a: number, lugar: (m: number) => number, cara: number | null): void {
  if (c.tramos.length === 0) return;
  const P = (u: number, v: number): Punto => (acostada ? [u, v] : [v, u]);
  const raya = (desde: Punto, hasta: Punto, clase: string) => {
    cotas.lineas.push(trazo(camino([desde, hasta]), clase));
    cotas.segmentos.push(cajaDeSegmento(desde, hasta));
  };
  const puntos = [c.tramos[0]!.desde, ...c.tramos.map((x) => x.hasta)].map(lugar);
  raya(P(puntos[0]! - 10, a), P(puntos.at(-1)! + 10, a), 'fino');
  for (const u of puntos) {
    raya(P(u - 8, a + 8), P(u + 8, a - 8), 'p25');
    if (cara !== null) raya(P(u, cara), P(u, a - Math.sign(cara - a) * 14), 'tenue');
  }
  c.tramos.forEach((x, i) => {
    const [u0, u1] = [lugar(x.desde), lugar(x.hasta)].sort((p, q) => p - q) as [number, number];
    cotas.cifras.push({ texto: x.texto, acostada, a, u0, u1, primera: i === 0, ultima: i === c.tramos.length - 1 });
  });
}

/**
 * Los lugares donde puede ir una cifra, del mejor al peor: entre sus marcas (corriéndose si la cruza un eje), al extremo libre de la cadena y, si no,
 * más lejos de la línea. `u` va a lo largo de la cadena y `base` es el renglón de la letra.
 */
function lugaresDeCifra(c: CifraPorColocar, w: number): { u: number; base: number }[] {
  const medio = (c.u0 + c.u1) / 2;
  const arriba = c.a - 10;
  const abajo = c.a + 26;
  const dentro = (base: number) => {
    const holgura = (c.u1 - c.u0 - w) / 2 - 3;
    if (holgura < 0) return [];
    const corridas = [0];
    for (let k = 6; k <= holgura; k += 6) corridas.push(k, -k);
    return corridas.map((k) => ({ u: medio + k, base }));
  };
  const fuera = (base: number) => [
    ...(c.primera ? [0, 12, 30].map((k) => ({ u: c.u0 - w / 2 - 14 - k, base })) : []),
    ...(c.ultima ? [0, 12, 30].map((k) => ({ u: c.u1 + w / 2 + 14 + k, base })) : []),
  ];
  const cercanos = [0, -16, 16, -32, 32];
  return [
    ...dentro(arriba),
    ...fuera(arriba),
    ...dentro(abajo),
    ...fuera(abajo),
    ...[arriba, abajo, c.a - 34, c.a + 50].flatMap((base) => cercanos.map((k) => ({ u: medio + k, base }))),
  ];
}

/** Cada cifra con su fondo blanco, en el primer lugar donde no toca línea ni rótulo. */
function colocaCifras(cifras: readonly CifraPorColocar[], sitio: ReturnType<typeof ocupacion>): Nodo[] {
  return cifras.map((c) => {
    const w = anchoDe(c.texto, CIFRA) + 4;
    const caja = ({ u, base }: { u: number; base: number }): CajaDeRotulo => {
      const [p, q] = [{ x1: u - w / 2, x2: u + w / 2, y1: base - 17, y2: base + 3 }, { x1: base - 17, x2: base + 3, y1: u - w / 2, y2: u + w / 2 }];
      return c.acostada ? p : q;
    };
    const lugares = lugaresDeCifra(c, w);
    const elegido = lugares.find((l) => sitio.libre(caja(l))) ?? { u: (c.u0 + c.u1) / 2, base: c.a - 10 };
    const q = caja(elegido);
    sitio.ocupar(q);
    const [x, y] = c.acostada ? [elegido.u, elegido.base] : [elegido.base, elegido.u];
    return g({ className: 'cota' }, [
      rect(q.x1, q.y1, q.x2 - q.x1, q.y2 - q.y1, 'papel'),
      t(x, y, c.texto, CIFRA, { ancla: 'middle', ...(c.acostada ? {} : { gira: -90 }) }),
    ]);
  });
}

export function dibujaPlanta(d: DatosDePlanta, escala: number, origen: Punto): Nodo[] {
  const p = medirPlanta(d);
  const k = unidadesPorMetroEn(escala);
  const X = (m: number) => origen[0] + (m - p.caja.x1) * k;
  const Y = (m: number) => origen[1] + (m - p.caja.y1) * k;
  const porPunto = d.metrosPorUnidad * k;
  const s: Nodo[] = [];

  // ── La geometría, en las coordenadas del plano y con la misma vista que la pantalla ────────────
  const q = (a: Punto): Punto => [a[0] * porPunto, a[1] * porPunto];
  const anillos = p.muros.map((m) => ({ ...m, anillo: m.anillo.map(q) }));
  const geometria: Nodo[] = [
    ...anillos.map((m) => trazo(camino(m.anillo, true), 'muro-borde')),
    ...anillos.map((m) => trazo(camino(m.anillo, true), 'muro-fondo')),
    ...anillos.flatMap((m) => (m.material ? achurado(m.anillo, m.material) : [])),
  ];
  const corrimientos = new Map(d.dibujo.muros.map((m) => [m.id, m.corrimiento]));
  for (const v of d.vanos) geometria.push(figuraDeVano(v, d.dibujo, 1 / porPunto, corrimientos.get(v.trazoId ?? '') ?? 0, false));
  for (const c of d.castillos) {
    const [x, y] = [c.x * porPunto, c.y * porPunto];
    geometria.push(g({ transform: `translate(${n(x)} ${n(y)}) rotate(${n(c.angulo ?? 0)})` }, [
      rect((-c.ancho * porPunto) / 2, (-c.alto * porPunto) / 2, c.ancho * porPunto, c.alto * porPunto, 'k-pieza'),
    ]));
  }
  const vista = d.vista;
  const sx = vista.volteoH ? -1 : 1;
  const sy = vista.volteoV ? -1 : 1;

  const sitio = ocupacion();
  const cotas: Cotas = { lineas: [], segmentos: [], cifras: [] };
  // Los muros ocupan su lugar: ninguna cifra cae sobre uno que vaya derecho en la hoja.
  const cajasDeMuro: CajaDeRotulo[] = [];
  for (const m of p.muros) {
    const esquinas = m.anillo.map((a) => p.ver(a)).map(([x, y]): Punto => [X(x), Y(y)]);
    const xs = esquinas.map((e) => e[0]);
    const ys = esquinas.map((e) => e[1]);
    const caja = { x1: Math.min(...xs), y1: Math.min(...ys), x2: Math.max(...xs), y2: Math.max(...ys) };
    if (Math.min(caja.x2 - caja.x1, caja.y2 - caja.y1) <= m.e * d.metrosPorUnidad * k + 2) {
      cajasDeMuro.push(caja);
      sitio.ocupar(caja);
    }
  }

  // ── Ejes: se dibujan primero, para que muros, vanos y castillos queden encima ──────────────────
  const cara = { arriba: Y(p.caja.y1), abajo: Y(p.caja.y2), izquierda: X(p.caja.x1), derecha: X(p.caja.x2) };
  const globos: Nodo[] = [];
  const ultimo = { vertical: -Infinity, acostado: -Infinity };
  for (const e of [...p.ejes].sort((a, b) => a.en - b.en)) {
    const sentido = e.vertical ? 'vertical' : 'acostado';
    const enSuLinea = e.vertical ? X(e.en) : Y(e.en);
    // Si su globo se encima con el anterior, se corre y su línea lleva un quiebre.
    const u = Math.max(enSuLinea, ultimo[sentido] + 2 * RADIO_DE_GLOBO + 4);
    ultimo[sentido] = u;
    const borde = (e.vertical ? cara.arriba : cara.izquierda) - A_GLOBO;
    const P = (a: number, v: number): Punto => (e.vertical ? [a, v] : [v, a]);
    const globo = P(u, borde);
    const fin = P(enSuLinea, e.vertical ? cara.abajo + 20 : cara.derecha + 20);
    let inicio = P(u, borde + RADIO_DE_GLOBO);
    if (u - enSuLinea > 0.5) {
      const quiebre = P(enSuLinea, borde + RADIO_DE_GLOBO + 18);
      s.push(linea(inicio[0], inicio[1], quiebre[0], quiebre[1], 'eje'));
      sitio.ocupar(cajaDeSegmento(inicio, quiebre));
      inicio = quiebre;
    }
    s.push(linea(inicio[0], inicio[1], fin[0], fin[1], 'eje'));
    sitio.ocupar(cajaDeSegmento(inicio, fin), { x1: globo[0] - 30, y1: globo[1] - 30, x2: globo[0] + 30, y2: globo[1] + 30 });
    globos.push(circulo(globo[0], globo[1], RADIO_DE_GLOBO, 'p25 papel'), t(globo[0], globo[1] + 10, e.rotulo, 28, { ancla: 'middle', peso: 600 }));
  }
  s.push(g({ transform: `translate(${n(X(0))} ${n(Y(0))}) rotate(${vista.rotacionGrados}) scale(${sx} ${sy})` }, geometria), ...globos);

  // ── Cotas de las orillas ──────────────────────────────────────────────────────────────────────
  const vanos = vanosVistos(d, p);
  for (const lado of ['arriba', 'abajo', 'izquierda', 'derecha'] as const) {
    const acostada = lado === 'arriba' || lado === 'abajo';
    const hacia = lado === 'arriba' || lado === 'izquierda' ? -1 : 1;
    const ejes = acostada ? p.ejesX : p.ejesY;
    const suyos = vanos.filter((v) => v.lado === lado).map((v) => ({ en: v.centro[acostada ? 0 : 1], ancho: v.ancho }));
    const c = cadenasDeLaOrilla(ejes, suyos);
    const lugar = (m: number) => (acostada ? X(m + c.cero) : Y(m + c.cero));
    const a = (distancia: number) => cara[lado] + hacia * distancia;
    if (c.vanos) trazaCadena(cotas, c.vanos, acostada, a(A_VANOS), lugar, cara[lado] + hacia * 4);
    if (hacia < 0) {
      const dosNiveles = c.ejes.tramos.length > 1;
      trazaCadena(cotas, c.ejes, acostada, a(dosNiveles ? A_EJES : A_TOTAL), lugar, null);
      if (dosNiveles) trazaCadena(cotas, c.total, acostada, a(A_TOTAL), lugar, null);
    }
  }

  // ── Los cuartos: sus nombres apartan su lugar antes que las cotas interiores y las claves ──────
  const nombres: Nodo[] = [];
  const cajasDeNombre: CajaDeRotulo[] = [];
  for (const c of d.cuartos) {
    const [mx, my] = p.ver([c.x, c.y]);
    const [x, y] = [X(mx), Y(my)];
    // Un cuarto girado 90° en la hoja se dice «ancho × largo» como se ve.
    const girado = vista.rotacionGrados === 90 || vista.rotacionGrados === 270;
    const lados = c.ancho_m != null && c.largo_m != null ? (girado ? [c.largo_m, c.ancho_m] : [c.ancho_m, c.largo_m]) : null;
    const renglones = [
      { texto: c.nombre.toUpperCase(), tam: 26, peso: 600 as const, y: y - 16 },
      ...(lados ? [{ texto: `${lados[0]!.toFixed(2)} × ${lados[1]!.toFixed(2)}`, tam: 22, peso: 400 as const, y: y + 14 }] : []),
      { texto: `${c.area_m2.toFixed(2)} m²`, tam: 22, peso: 400 as const, y: y + (lados ? 42 : 14) },
    ];
    for (const r of renglones) {
      const w = anchoDe(r.texto, r.tam, r.peso) + 6;
      cajasDeNombre.push({ x1: x - w / 2, x2: x + w / 2, y1: r.y - r.tam * 0.8, y2: r.y + r.tam * 0.2 });
      nombres.push(rect(x - w / 2, r.y - r.tam * 0.8, w, r.tam, 'papel'), t(x, r.y, r.texto, r.tam, { ancla: 'middle', peso: r.peso }));
    }
  }
  sitio.ocupar(...cajasDeNombre);

  // Lo que barre cada puerta.
  const radioDe = (v: VanoVisto): number =>
    v.v.tipo !== 'puerta' || v.v.comoAbre === 'corrediza' ? 0 : v.ancho * k * (v.v.comoAbre === 'dos_hojas' ? 0.5 : 1);
  const barridos = vanos.flatMap((v) => {
    const radio = radioDe(v);
    if (!radio) return [];
    const [x, y] = [X(v.centro[0]), Y(v.centro[1])];
    const medio = (v.ancho * k) / 2;
    const caja: CajaDeRotulo = v.acostado
      ? { x1: x - medio, x2: x + medio, y1: Math.min(y, y + v.abre * radio), y2: Math.max(y, y + v.abre * radio) }
      : { y1: y - medio, y2: y + medio, x1: Math.min(x, x + v.abre * radio), x2: Math.max(x, x + v.abre * radio) };
    return [{ v, caja }];
  });
  const medioGrosor = (v: VanoVisto) => ((v.v.grosorPlano ?? 0) * d.metrosPorUnidad * k) / 2;

  /** La píldora con la clave de un vano; `en`: su centro. */
  const caben = (v: VanoVisto, [px, py]: Punto): CajaDeRotulo => {
    const ancho = anchoDe(v.v.clave, 22, 600) + 24;
    const [mx, my] = v.acostado ? [ancho / 2, 17] : [17, ancho / 2];
    return { x1: px - mx, y1: py - my, x2: px + mx, y2: py + my };
  };
  const ponClave = (v: VanoVisto, [px, py]: Punto) => {
    const ancho = anchoDe(v.v.clave, 22, 600) + 24;
    const pildora: Nodo = { e: 'rect', a: { x: n(px - ancho / 2), y: n(py - 17), width: n(ancho), height: 34, rx: 17, className: 'p18 papel' } };
    s.push(g(v.acostado ? {} : { transform: `rotate(-90 ${n(px)} ${n(py)})` }, [pildora, t(px, py + 8, v.v.clave, 22, { ancla: 'middle', peso: 600 })]));
    sitio.ocupar(caben(v, [px, py]));
  };
  /** A `lejos` del eje de su muro, del lado `q`, corrida `a` a lo largo. */
  const junto = (v: VanoVisto, q: number, lejos: number, a = 0): Punto => {
    const [x, y] = [X(v.centro[0]), Y(v.centro[1])];
    return v.acostado ? [x + a, y + q * lejos] : [x + q * lejos, y + a];
  };
  // Las de las orillas van siempre junto a su muro, por fuera.
  for (const v of vanos.filter((x) => x.lado !== null)) {
    ponClave(v, junto(v, v.lado === 'arriba' || v.lado === 'izquierda' ? -1 : 1, medioGrosor(v) + 26));
  }

  // ── Cotas interiores: cada recta con vanos que no es de orilla, de eje a eje ──────────────────
  const rectas = new Map<string, VanoVisto[]>();
  for (const v of vanos.filter((x) => x.derecho && x.lado === null)) {
    const llave = `${v.acostado} ${Math.round(v.centro[v.acostado ? 1 : 0] * 5)}`;
    rectas.set(llave, [...(rectas.get(llave) ?? []), v]);
  }
  const trazadas: CajaDeRotulo[] = [...cotas.segmentos];
  const reservadas: CajaDeRotulo[] = [];
  const cotaDe = new Map<VanoVisto, { q: number; lejos: number }>();
  for (const grupo of rectas.values()) {
    const acostada = grupo[0]!.acostado;
    const cruzados = acostada ? p.ejesX : p.ejesY;
    const i = acostada ? 0 : 1;
    const desde = Math.min(...grupo.map((v) => v.centro[i] - v.ancho / 2));
    const hasta = Math.max(...grupo.map((v) => v.centro[i] + v.ancho / 2));
    const antes = [...cruzados].reverse().find((e) => e <= desde + 1e-6) ?? desde;
    const despues = cruzados.find((e) => e >= hasta - 1e-6) ?? hasta;
    const c = cadena([0, despues - antes, ...grupo.flatMap((v) => [v.centro[i] - v.ancho / 2 - antes, v.centro[i] + v.ancho / 2 - antes])]);
    if (c.tramos.length === 0) continue;
    const lugar = (m: number) => (acostada ? X(m + antes) : Y(m + antes));
    const eje = acostada ? Y(grupo[0]!.centro[1]) : X(grupo[0]!.centro[0]);
    const [u0, u1] = [lugar(c.tramos[0]!.desde), lugar(c.tramos.at(-1)!.hasta)].sort((x, y) => x - y) as [number, number];
    const raya = (a: number, recorte: number): CajaDeRotulo =>
      acostada ? { x1: u0 + recorte, x2: u1 - recorte, y1: a - 2, y2: a + 2 } : { x1: a - 2, x2: a + 2, y1: u0 + recorte, y2: u1 - recorte };
    // Hacia dónde abren las puertas de la recta; primero se prueba del otro lado.
    const abren = grupo.reduce((suma, v) => suma + (v.v.tipo === 'puerta' ? v.abre : 0), 0) > 0 ? 1 : -1;
    const barrido = Math.max(0, ...grupo.filter((v) => v.abre === abren).map(radioDe));
    const lugares = [[-abren, 70], [abren, Math.max(70, barrido + 40)], [-abren, 110], [abren, 110], [-abren, 150], [abren, 150]] as const;
    const choques = ([q, lejos]: readonly [number, number]) => {
      const a = eje + q * lejos;
      // Una cadena termina en los muros de sus extremos: ahí no cuenta que los toque.
      const dentro = raya(a, 24);
      const linea = raya(a, 1);
      return (
        cajasDeMuro.filter((m) => seTocan(m, dentro)).length +
        barridos.filter((b) => seTocan(b.caja, linea)).length +
        cajasDeNombre.filter((b) => seTocan(b, linea)).length +
        trazadas.filter((b) => seTocan(b, linea)).length
      );
    };
    const [q, lejos] = lugares.reduce((mejor, l) => (choques(l) < choques(mejor) ? l : mejor), lugares[0] as readonly [number, number]);
    const fija = eje + q * lejos;
    trazaCadena(cotas, c, acostada, fija, lugar, null);
    trazadas.push(raya(fija, 0));
    // Las líneas de referencia, desde los lados de cada vano.
    for (const v of grupo) {
      cotaDe.set(v, { q, lejos });
      for (const borde of [v.centro[i] - v.ancho / 2 - antes, v.centro[i] + v.ancho / 2 - antes]) {
        const P = (u: number, a: number): Punto => (acostada ? [u, a] : [a, u]);
        const [desdeMuro, hastaCota] = [P(lugar(borde), eje + q * (medioGrosor(v) + 4)), P(lugar(borde), fija + q * 14)];
        cotas.lineas.push(trazo(camino([desdeMuro, hastaCota]), 'tenue'));
        cotas.segmentos.push(cajaDeSegmento(desdeMuro, hastaCota));
      }
    }
    // El lugar donde cada cifra quiere ir, para que ninguna clave se lo quite.
    for (const x of c.tramos) {
      const [p0, p1] = [lugar(x.desde), lugar(x.hasta)].sort((m, o) => m - o) as [number, number];
      const w = anchoDe(x.texto, CIFRA) + 4;
      if (p1 - p0 < w + 6) continue;
      const u = (p0 + p1) / 2;
      reservadas.push(acostada ? { x1: u - w / 2, x2: u + w / 2, y1: fija - 27, y2: fija - 7 } : { x1: fija - 27, x2: fija - 7, y1: u - w / 2, y2: u + w / 2 });
    }
  }

  s.push(...cotas.lineas);
  sitio.ocupar(...cotas.segmentos);

  // ── Claves de los vanos interiores ────────────────────────────────────────────────────────────
  for (const v of vanos.filter((x) => x.lado === null)) {
    const libre = (en: Punto, suyo: boolean) => {
      const caja = caben(v, en);
      return sitio.libre(caja) && !reservadas.some((r) => seTocan(r, caja)) && barridos.every((b) => (suyo && b.v === v) || !seTocan(b.caja, caja));
    };
    // Sin brincarse un muro: la clave se queda del lado del suyo.
    const [x, y] = [X(v.centro[0]), Y(v.centro[1])];
    const sinBrinco = (en: Punto) => {
      const trayecto = cajaDeSegmento([x, y], en);
      return !cajasDeMuro.some((m) => seTocan(m, trayecto) && !seTocan(m, { x1: x - 1, x2: x + 1, y1: y - 1, y2: y + 1 }));
    };
    const pared = medioGrosor(v) + 26;
    const cota = cotaDe.get(v);
    const masAlla = cota?.q === -v.abre ? [cota.lejos + 42, cota.lejos + 80] : [112, 150];
    const radio = radioDe(v);
    const holgura = (v.ancho * k - (anchoDe(v.v.clave, 22, 600) + 24)) / 2 - 8;
    // Junto al muro puede correrse a lo largo de su propio vano antes de irse más lejos.
    const aLoLargo = holgura > 0 ? [0, holgura, -holgura] : [0];
    const fuera = [...aLoLargo.map((a) => junto(v, -v.abre, pared, a)), ...masAlla.map((l) => junto(v, -v.abre, l))].filter(sinBrinco);
    // Dentro de lo que barre su puerta, sin llegar a las jambas, que es donde queda la hoja.
    const dentro = radio && holgura >= 0
      ? [pared + 10, radio * 0.4, radio * 0.6].flatMap((l) => [0, holgura, -holgura].map((a) => junto(v, v.abre, l, a)))
      : [];
    const otroLado = radio ? [] : [pared, 112].map((l) => junto(v, v.abre, l)).filter(sinBrinco);
    const elegido = fuera.find((l) => libre(l, false)) ?? dentro.find((l) => libre(l, true)) ?? otroLado.find((l) => libre(l, false)) ?? junto(v, -v.abre, pared);
    ponClave(v, elegido);
  }
  // Donde barre una puerta no va ninguna clave de muro ni de castillo.
  sitio.ocupar(...barridos.map((b) => b.caja));
  s.push(...nombres);

  // ── Las cifras, antes que las claves de muros y castillos (que tienen más dónde moverse) ───────
  const cifras = colocaCifras(cotas.cifras, sitio);

  // ── La clave del muro en cada tramo de más de 2 m ─────────────────────────────────────────────
  const centro: Punto = [(X(p.caja.x1) + X(p.caja.x2)) / 2, (Y(p.caja.y1) + Y(p.caja.y2)) / 2];
  const marcados = new Set<string>();
  for (const m of tramosEntreCruces(p.muros).sort((a, b) => Math.hypot(b.b[0] - b.a[0], b.b[1] - b.a[1]) - Math.hypot(a.b[0] - a.a[0], a.b[1] - a.a[1]))) {
    const marca = d.marcas.get(m.id);
    if (!marca) continue;
    const [a, b] = [p.ver(m.a), p.ver(m.b)];
    // Los tramos cortos solo si su clave no quedó en ningún otro.
    if (Math.hypot(b[0] - a[0], b[1] - a[1]) <= 2 && marcados.has(marca)) continue;
    const borde = (m.e * d.metrosPorUnidad * k) / 2;
    const acostado = Math.abs(b[0] - a[0]) >= Math.abs(b[1] - a[1]);
    buscar: for (const f of [0.22, 0.5, 0.78, 0.36, 0.64, 0.1, 0.9]) {
      const x = X(a[0] + (b[0] - a[0]) * f);
      const y = Y(a[1] + (b[1] - a[1]) * f);
      const adentro = (acostado ? centro[1] - y : centro[0] - x) >= 0 ? 1 : -1;
      for (const hacia of [adentro, -adentro]) {
        const [hx, hy] = acostado ? [x, y + hacia * (borde + 45)] : [x + hacia * (borde + 60), y];
        const caja = { x1: hx - 36, x2: hx + 36, y1: hy - 19, y2: hy + 19 };
        if (!sitio.libre(caja)) continue;
        const hexagono: Punto[] = [[hx - 34, hy], [hx - 22, hy - 17], [hx + 22, hy - 17], [hx + 34, hy], [hx + 22, hy + 17], [hx - 22, hy + 17]];
        const [ux, uy] = acostado ? [x, y + hacia * borde] : [x + hacia * borde, y];
        s.push(linea(ux, uy, acostado ? hx : hx - hacia * 34, acostado ? hy - hacia * 17 : hy, 'fino'), trazo(camino(hexagono, true), 'p18 papel'), t(hx, hy + 8, marca, 22, { ancla: 'middle', peso: 600 }));
        sitio.ocupar(caja);
        marcados.add(marca);
        break buscar;
      }
    }
  }

  // ── La clave de los castillos que no son el de siempre ────────────────────────────────────────
  for (const c of d.castillos) {
    if (!d.castilloSinClave || c.clave === d.castilloSinClave) continue;
    const [mx, my] = p.ver([c.x, c.y]);
    const [x, y] = [X(mx), Y(my)];
    const lado = (Math.max(c.ancho, c.alto) * porPunto) / 2;
    const w = anchoDe(c.clave, 20, 600) + 6;
    const lugares = [1, 1.8, 2.8].flatMap((r) => [[1, 1], [-1, 1], [1, -1], [-1, -1], [1, 0], [-1, 0], [0, 1], [0, -1]].map(
      ([dx, dy]): Punto => [x + dx! * (lado + w / 2 + 4) * r, y + dy! * (lado + 14) * r],
    ));
    const caja = ([cx, cy]: Punto) => ({ x1: cx - w / 2, x2: cx + w / 2, y1: cy - 11, y2: cy + 11 });
    const [cx, cy] = lugares.find((l) => sitio.libre(caja(l))) ?? lugares[0]!;
    sitio.ocupar(caja([cx, cy]));
    s.push(rect(cx - w / 2, cy - 11, w, 22, 'papel'), t(cx, cy + 7, c.clave, 20, { ancla: 'middle', peso: 600 }));
  }
  s.push(...cifras);
  return s;
}
