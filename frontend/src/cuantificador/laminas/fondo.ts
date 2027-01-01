/**
 * Lo común de las láminas de acabados e instalaciones: la planta en fondo tenue (muros, castillos, vanos y ejes, sin cotas ni claves) y el acomodo de la
 * hoja (la planta a la izquierda; tablas y notas a la derecha, y lo que no cabe en otra hoja).
 */

import { figuraDeVano } from '../dibujo/escena';
import { camino, circulo, g, linea, n, rect, trazo, type Nodo, type Punto } from '../dibujo/nodo';

import { plantaDe, type EntradaDeLamina, type ResultadoDeLamina } from './alb';
import { altoDeNotas, dibujaNotas, dibujaTabla, medidasDeLaHoja, t, type Caja, type Tabla } from './hoja';
import { claveDeLamina, type TipoDeLamina } from './lamina';
import { anchoDe, partir } from './letra';
import { cajaDeSegmento, ocupacion, seTocan, type CajaDeRotulo } from './lugares';
import { escalaQueCabe, unidadesPorMetroEn } from './papel';
import { medirPlanta } from './planta';

/** Lo que piden los globos de los ejes alrededor de la planta. */
const MARGEN = { antes: 150, despues: 70 } as const;
const A_GLOBO = 100;
const RADIO_DE_GLOBO = 30;
/** El rótulo de la planta va debajo de ella, en un renglón: nombre, escala, barra y, si toca, «Ejes propuestos». */
const ROTULO = { alto: 40, barra: 240, aire: 30, bajo: 125 } as const;

function rotuloEnRenglon(x: number, base: number, e: EntradaDeLamina, escala: number): { nodos: Nodo[]; caja: CajaDeRotulo } {
  const k = unidadesPorMetroEn(escala);
  const largo = [2, 1, 0.5, 0.2].find((m) => m * k <= ROTULO.barra) ?? 0.2;
  const nivel = e.datos.cajetin.nivel?.split(' · ')[0] ?? '';
  const nombre = (/^planta\b/i.test(nivel) ? nivel : `Planta ${nivel}`).trim().toUpperCase();
  const s: Nodo[] = [t(x, base, nombre, 30, { peso: 600 })];
  let cx = x + anchoDe(nombre, 30, 600) + ROTULO.aire;
  const escrito = `Escala 1:${escala}`;
  s.push(t(cx, base, escrito, 22), t((cx += anchoDe(escrito, 22) + ROTULO.aire), base, '0', 20));
  cx += anchoDe('0', 20) + 8;
  s.push(rect(cx, base - 12, (largo * k) / 2, 10, 'lleno'), rect(cx, base - 12, largo * k, 10, 'p18'));
  const metros = `${largo} m`;
  s.push(t((cx += largo * k + 8), base, metros, 20));
  cx += anchoDe(metros, 20);
  if (e.datos.ejes_propuestos) {
    s.push(t(cx + ROTULO.aire, base, 'Ejes propuestos', 22, { peso: 600 }));
    cx += ROTULO.aire + anchoDe('Ejes propuestos', 22, 600);
  }
  return { nodos: s, caja: { x1: x, y1: base - ROTULO.alto + 10, x2: cx, y2: base + 10 } };
}

export interface Lienzo {
  /** Unidades de dibujo por metro. */
  readonly k: number;
  readonly metrosPorUnidad: number;
  /** Un punto del plano, en la hoja. */
  readonly H: (p: Punto) => Punto;
  /** Una dirección del plano (vector), como se ve en la hoja. */
  readonly D: (p: Punto) => Punto;
  /** El atributo `transform` para dibujar en metros del plano, con el giro y el espejo de la hoja. */
  readonly enPlano: string;
  readonly volteada: boolean;
  /** Donde ya hay algo: cada rótulo pide su lugar. */
  readonly sitio: ReturnType<typeof ocupacion>;
  /** Las cajas de los muros derechos en la hoja. */
  readonly muros: readonly CajaDeRotulo[];
  readonly planta: ReturnType<typeof plantaDe>;
}

/** Las cajas chicas que cubren un segmento: en diagonal, una sola caja taparía medio dibujo. */
export function cajasDeLinea(a: Punto, b: Punto, medio: number): CajaDeRotulo[] {
  const largo = Math.hypot(b[0] - a[0], b[1] - a[1]);
  const derecho = Math.min(Math.abs(b[0] - a[0]), Math.abs(b[1] - a[1])) < 1;
  const partes = derecho ? 1 : Math.max(1, Math.ceil(largo / 12));
  return Array.from({ length: partes }, (_, i) => {
    const en = (f: number): Punto => [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f];
    const c = cajaDeSegmento(en(i / partes), en((i + 1) / partes));
    return { x1: c.x1 - medio, y1: c.y1 - medio, x2: c.x2 + medio, y2: c.y2 + medio };
  });
}

/** Un vano del fondo: en gris y sin las flechas de cómo corre. */
const enGris = (nodo: Nodo): Nodo => {
  const clase = String(nodo.a.className ?? '');
  const fondo = /v-corte|v-cristal/.test(clase) ? 'f-blanco' : clase ? 'f-linea' : '';
  const hijos = nodo.h?.filter((h) => h.a.className !== 'v-flecha').map(enGris);
  return { ...nodo, a: { ...nodo.a, ...(fondo ? { className: fondo } : {}) }, ...(hijos ? { h: hijos } : {}) };
};

function lienzoDe(e: EntradaDeLamina, planta: ReturnType<typeof plantaDe>, medida: ReturnType<typeof medirPlanta>, escala: number, origen: Punto): Lienzo {
  const k = unidadesPorMetroEn(escala);
  const mpu = planta.metrosPorUnidad;
  const X = (m: number) => origen[0] + (m - medida.caja.x1) * k;
  const Y = (m: number) => origen[1] + (m - medida.caja.y1) * k;
  const H = (p: Punto): Punto => {
    const [x, y] = medida.ver(p);
    return [X(x), Y(y)];
  };
  const [sx, sy] = [e.vista.volteoH ? -1 : 1, e.vista.volteoV ? -1 : 1];
  const sitio = ocupacion();
  const muros: CajaDeRotulo[] = [];
  for (const m of medida.muros) {
    const esquinas = m.anillo.map(H);
    const xs = esquinas.map((p) => p[0]);
    const ys = esquinas.map((p) => p[1]);
    const caja = { x1: Math.min(...xs), y1: Math.min(...ys), x2: Math.max(...xs), y2: Math.max(...ys) };
    const cajas = Math.min(caja.x2 - caja.x1, caja.y2 - caja.y1) <= m.e * mpu * k + 2 ? [caja] : cajasDeLinea(H(m.a), H(m.b), (m.e * mpu * k) / 2);
    muros.push(...cajas);
  }
  return {
    k, metrosPorUnidad: mpu, H, D: (p) => medida.vista.aplicar(p) as Punto,
    enPlano: `translate(${n(X(0))} ${n(Y(0))}) rotate(${e.vista.rotacionGrados}) scale(${sx} ${sy})`,
    volteada: sx * sy < 0, sitio, muros, planta,
  };
}

/** Muros grises con su contorno, castillos, vanos y ejes con sus globos. */
function fondoDe(l: Lienzo, medida: ReturnType<typeof medirPlanta>): Nodo[] {
  const porPunto = l.metrosPorUnidad * l.k;
  const q = (p: Punto): Punto => [p[0] * porPunto, p[1] * porPunto];
  const anillos = medida.muros.map((m) => camino(m.anillo.map(q), true));
  const corrimientos = new Map(l.planta.dibujo.muros.map((m) => [m.id, m.corrimiento]));
  const geometria: Nodo[] = [
    ...anillos.map((d) => trazo(d, 'f-muro-borde')),
    ...anillos.map((d) => trazo(d, 'f-muro')),
    ...l.planta.vanos.map((v) => enGris(figuraDeVano(v, l.planta.dibujo, 1 / porPunto, corrimientos.get(v.trazoId ?? '') ?? 0, false))),
    ...l.planta.castillos.map((c) =>
      g({ transform: `translate(${n(c.x * porPunto)} ${n(c.y * porPunto)}) rotate(${n(c.angulo ?? 0)})` }, [
        rect((-c.ancho * porPunto) / 2, (-c.alto * porPunto) / 2, c.ancho * porPunto, c.alto * porPunto, 'f-castillo'),
      ]),
    ),
  ];
  const esquinas = medida.muros.flatMap((m) => m.anillo.map(l.H));
  const xs = esquinas.map((p) => p[0]);
  const ys = esquinas.map((p) => p[1]);
  const [x1, x2, y1, y2] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
  const ejes: Nodo[] = [];
  const ultimo = { vertical: -Infinity, acostado: -Infinity };
  for (const eje of [...medida.ejes].sort((a, b) => a.en - b.en)) {
    const en = l.H(eje.sentido === 'x' ? [eje.posicion, 0] : [0, eje.posicion])[eje.vertical ? 0 : 1];
    const sentido = eje.vertical ? 'vertical' : 'acostado';
    const u = Math.max(en, ultimo[sentido] + 2 * RADIO_DE_GLOBO + 4);
    ultimo[sentido] = u;
    const P = (a: number, v: number): Punto => (eje.vertical ? [a, v] : [v, a]);
    const borde = (eje.vertical ? y1 : x1) - A_GLOBO;
    const [globo, inicio, fin] = [P(u, borde), P(en, borde + RADIO_DE_GLOBO + (u - en > 0.5 ? 16 : 0)), P(en, (eje.vertical ? y2 : x2) + 20)];
    if (u - en > 0.5) {
      const arriba = P(u, borde + RADIO_DE_GLOBO);
      ejes.push(linea(arriba[0], arriba[1], inicio[0], inicio[1], 'eje'));
    }
    ejes.push(linea(inicio[0], inicio[1], fin[0], fin[1], 'eje'), circulo(globo[0], globo[1], RADIO_DE_GLOBO, 'f-linea papel'));
    ejes.push(t(globo[0], globo[1] + 10, eje.rotulo, 28, { ancla: 'middle', peso: 600, clase: 'f-texto' }));
    l.sitio.ocupar({ x1: globo[0] - 30, y1: globo[1] - 30, x2: globo[0] + 30, y2: globo[1] + 30 });
  }
  return [...ejes, g({ transform: l.enPlano }, geometria)];
}

/** Un rótulo en gris sobre fondo blanco (el nombre de un cuarto), en el primer lugar libre cerca de su punto. */
export function nombresDeCuartos(l: Lienzo, cuartos: readonly { readonly nombre: string; readonly x: number; readonly y: number }[]): Nodo[] {
  return cuartos.flatMap((c) => {
    const [x, y] = l.H([c.x, c.y]);
    const renglones = partir(c.nombre.toUpperCase(), 22, 260, 600);
    const w = Math.max(...renglones.map((r) => anchoDe(r, 22, 600))) + 6;
    const alto = renglones.length * 26;
    const caja = ([cx, cy]: Punto): CajaDeRotulo => ({ x1: cx - w / 2, x2: cx + w / 2, y1: cy - alto / 2, y2: cy + alto / 2 });
    const lugares = [0, -40, 40, -80, 80, -120, 120].flatMap((dy) => [0, -50, 50, -100, 100].map((dx): Punto => [x + dx, y + dy]));
    const en = lugares.find((p) => l.sitio.libre(caja(p)) && !l.muros.some((m) => seTocan(m, caja(p))));
    // Sin lugar, el nombre no va: es solo para ubicar y no puede tapar lo de la lámina.
    if (!en) return [];
    const q = caja(en);
    l.sitio.ocupar(q);
    // El rectángulo blanco detrás: ni un eje ni un vano del fondo cruzan las letras.
    return [rect(q.x1, q.y1, w, alto, 'papel'), ...renglones.map((r, i) => t(en[0], en[1] - alto / 2 + 20 + i * 26, r, 22, { ancla: 'middle', peso: 600, clase: 'f-texto' }))];
  });
}

export interface LaminaConFondo {
  readonly tipo: TipoDeLamina;
  readonly titulo: string;
  readonly contenido: readonly string[];
  /** Lo que va sobre el fondo. */
  readonly capa: (l: Lienzo) => Nodo[];
  readonly tablas: readonly Tabla[];
  readonly notas: readonly string[];
  /** Puntos del plano que la capa dibuja y pueden salirse de los muros (una entrada de agua en la banqueta): la planta les deja lugar. */
  readonly puntos?: readonly Punto[];
}

/** La hoja (o las hojas) de una lámina con fondo tenue: la planta a la escala que quepa y la columna de tablas y notas. */
export function componerConFondo(e: EntradaDeLamina, d: LaminaConFondo): ResultadoDeLamina {
  const planta = plantaDe(e);
  const deMuros = medirPlanta(planta);
  const fuera = (d.puntos ?? []).map(deMuros.ver);
  const aire = 0.12; // el radio del círculo de un origen, en metros
  const medida = {
    ...deMuros,
    caja: {
      x1: Math.min(deMuros.caja.x1, ...fuera.map((p) => p[0] - aire)), y1: Math.min(deMuros.caja.y1, ...fuera.map((p) => p[1] - aire)),
      x2: Math.max(deMuros.caja.x2, ...fuera.map((p) => p[0] + aire)), y2: Math.max(deMuros.caja.y2, ...fuera.map((p) => p[1] + aire)),
    },
  };
  const { dibujo: area } = medidasDeLaHoja(e.papel);
  const columna = e.papel === 'doble_carta' ? 1470 : 2000;
  const zona: Caja = { x: area.x, y: area.y, ancho: area.ancho - columna, alto: area.alto };
  const [ancho, alto] = [medida.caja.x2 - medida.caja.x1, medida.caja.y2 - medida.caja.y1];
  const libre = { ancho: zona.ancho - MARGEN.antes - MARGEN.despues, alto: zona.alto - MARGEN.antes - MARGEN.despues };
  const automatica = escalaQueCabe(ancho, alto, libre.ancho, libre.alto);
  const escala = e.escala === 'auto' ? automatica : e.escala;
  const nombreDelPapel = e.papel === 'doble_carta' ? 'doble carta' : '90 × 60 cm';
  if (escala === null || automatica === null || escala < automatica) {
    return { laminas: [], escala: null, motivo: escala === null || automatica === null ? `La planta no cabe en ${nombreDelPapel}` : `A 1:${escala} no cabe en ${nombreDelPapel}` };
  }
  const k = unidadesPorMetroEn(escala);
  const origen: Punto = [zona.x + MARGEN.antes + Math.max(0, (libre.ancho - ancho * k) / 2), zona.y + MARGEN.antes + Math.max(0, (libre.alto - alto * k) / 2)];
  const l = lienzoDe(e, planta, medida, escala, origen);
  // El rótulo aparta su lugar antes que la capa; si sobra hoja baja un poco, para no estorbar a lo que rodea la planta.
  const titulo = rotuloEnRenglon(origen[0], Math.min(origen[1] + alto * k + ROTULO.bajo, zona.y + zona.alto - 12), e, escala);
  l.sitio.ocupar(titulo.caja);
  const fondoYCapa = [...fondoDe(l, medida), ...d.capa(l)];
  const primera: Nodo[] = [g({ className: 'planta' }, fondoYCapa), ...titulo.nodos];

  const x = zona.x + zona.ancho + 20;
  const util = columna - 60;
  const fondo = area.y + area.alto - 20;
  const notas = [...d.notas, ...(e.datos.ejes_propuestos ? ['Ejes propuestos: revísalos antes de usar la lámina.'] : []), 'Revisa en obra antes de construir y avisa a Control de obra si algo no coincide.'];
  let y = area.y + 20;
  const pendientes: Tabla[] = [];
  for (const tabla of d.tablas) {
    if (pendientes.length) {
      pendientes.push(tabla);
      continue;
    }
    const hecha = dibujaTabla(tabla, x, y, util, fondo);
    primera.push(...hecha.nodos);
    y = hecha.yFin + 30;
    if (hecha.resto) pendientes.push(hecha.resto);
  }
  let faltanNotas = pendientes.length > 0 || y + altoDeNotas(notas, util) > fondo;
  if (!faltanNotas) primera.push(...dibujaNotas(notas, x, y, util).nodos);

  const hojas: Nodo[][] = [primera];
  while (pendientes.length || faltanNotas) {
    const nodos: Nodo[] = [];
    const mitad = (area.ancho - 120) / 2;
    let cx = area.x + 40;
    let cy = area.y + 20;
    let columnas = 1;
    const otraColumna = () => {
      columnas += 1;
      cx += mitad + 40;
      cy = area.y + 20;
      return columnas <= 2;
    };
    while (pendientes.length) {
      const hecha = dibujaTabla(pendientes[0]!, cx, cy, mitad, fondo);
      nodos.push(...hecha.nodos);
      cy = hecha.yFin + 30;
      if (!hecha.resto) pendientes.shift();
      else {
        pendientes[0] = hecha.resto;
        if (!otraColumna()) break;
      }
    }
    if (!pendientes.length && faltanNotas) {
      if (cy + altoDeNotas(notas, mitad) <= fondo || otraColumna() || nodos.length === 0) {
        nodos.push(...dibujaNotas(notas, cx, cy, mitad).nodos);
        faltanNotas = false;
      }
    }
    hojas.push(nodos);
  }

  const clave = claveDeLamina(d.tipo, e.datos);
  return {
    escala,
    laminas: hojas.map((nodos, i) => ({
      tipo: d.tipo, clave, titulo: i === 0 ? d.titulo : `${d.titulo} (sigue)`, contenido: d.contenido, escala: `1:${escala}`, nodos,
    })),
  };
}
