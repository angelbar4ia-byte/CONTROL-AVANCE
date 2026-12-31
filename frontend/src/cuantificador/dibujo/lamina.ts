/**
 * La lámina de un vano: arriba de frente y abajo su corte en planta, a la misma escala y alineados. Se mira desde la fachada cuando se sabe de qué lado
 * queda. Solo dibuja: las medidas son las del vano y lo que cuenta lo dice el servidor.
 */

import { fmtNum } from '@/lib/formato';

import { g, n, rect, texto, trazo, type Nodo } from './nodo';
import type { Material } from './tramas';
import { dibujaVano, type ComoAbre } from './vanos';

export const ANCHO_DE_LAMINA = 340;
/** La línea del piso en la vista de frente. */
const PISO = 316;
const PLANTA = PISO + 116;

export interface VanoDeLamina {
  readonly tipo: string;
  /** Metros. */
  readonly ancho: number;
  readonly alto: number;
  readonly antepecho: number;
  /** Cuenta tres lados en lugar de cuatro. */
  readonly llegaAlPiso: boolean;
  readonly comoAbre: ComoAbre | null;
  readonly bisagra: number;
  readonly ladoHoja: number;
  readonly apertura: number;
  /** Grosor y material de su muro; sin muro, un grosor solo para dibujar y sin trama. */
  readonly grosor: number;
  readonly material: Material | null;
  /** A qué da cada lado del muro, según corre su línea. */
  readonly caraIzquierda: 'fachada' | 'interior' | null;
  readonly caraDerecha: 'fachada' | 'interior' | null;
  /** Caras con marco de cantera: `1` (derecha) y/o `-1` (izquierda). */
  readonly marco: readonly number[];
  readonly boquilla: boolean;
  readonly sellado: boolean;
  /** La hoja se ve en espejo (volteada en un solo eje): la bisagra queda del otro lado. */
  readonly espejo?: boolean;
}

export interface Lamina {
  readonly nodos: readonly Nodo[];
  readonly alto: number;
  /** Los píxeles por metro y lo que ocupa la vista de frente: el vano, con su marco si lo lleva, y la línea del piso. */
  readonly k: number;
  readonly frente: { readonly x1: number; readonly x2: number; readonly y1: number; readonly piso: number };
}

export interface OpcionesDeLamina {
  /** Píxeles por metro; sin él, la escala que quepa en el panel. */
  readonly k?: number;
  /** Solo la vista de frente, sin el muro de fondo, la planta ni los letreros (la lámina impresa los pone aparte). */
  readonly soloFrente?: boolean;
}

const SIN_LAMINA = ['domo', 'castillo'];
export const llevaLamina = (tipo: string): boolean => !SIN_LAMINA.includes(tipo);

const DE_VIDRIO = ['ventana', 'ventanal', 'cancel', 'cancel_acceso', 'cancel_bano'];

/** La vista desde la fachada: si queda a la izquierda del muro, todo se gira media vuelta. */
export function desdeLaFachada(v: VanoDeLamina): VanoDeLamina {
  if (v.caraIzquierda !== 'fachada' || v.caraDerecha === 'fachada') return v;
  return {
    ...v, bisagra: -v.bisagra || 1, ladoHoja: -v.ladoHoja || 1, caraIzquierda: v.caraDerecha, caraDerecha: v.caraIzquierda, marco: v.marco.map((c) => -c),
  };
}

function cotaH(xa: number, xb: number, y: number, t: string): Nodo[] {
  return [trazo(`M${n(xa)} ${n(y)}H${n(xb)}M${n(xa)} ${n(y - 4)}v8M${n(xb)} ${n(y - 4)}v8`, 'lam-cota'), texto((xa + xb) / 2, y - 10, t, { textAnchor: 'middle' })];
}

function cotaV(x: number, ya: number, yb: number, t: string, yt = (ya + yb) / 2): Nodo[] {
  return [trazo(`M${n(x)} ${n(ya)}V${n(yb)}M${n(x - 4)} ${n(ya)}h8M${n(x - 4)} ${n(yb)}h8`, 'lam-cota'), texto(x - 7, yt, t, { textAnchor: 'end' })];
}

const nota = (x: number, y: number, t: string, ancla: 'end' | 'start' = 'start'): Nodo => texto(x, y, t, { className: 'lam-nota', textAnchor: ancla });

/** El vidrio de una hoja, con su brillo. */
function cristal(x: number, y: number, ancho: number, alto: number): Nodo[] {
  return [
    rect(x, y, ancho, alto, 'lam-vidrio'),
    trazo(`M${n(x + ancho * 0.16)} ${n(y + alto * 0.46)}L${n(x + ancho * 0.5)} ${n(y + alto * 0.1)}M${n(x + ancho * 0.2)} ${n(y + alto * 0.62)}L${n(x + ancho * 0.7)} ${n(y + alto * 0.1)}`, 'lam-brillo'),
  ];
}

const flecha = (x: number, y: number, d: number): Nodo => trazo(`M${n(x - d * 13)} ${n(y)}h${n(26 * d)}m${n(-6 * d)} -5l${n(6 * d)} 5l${n(-6 * d)} 5`, 'lam-trazo');

/** Las punteadas que apuntan a la bisagra, a un lado (`1` izquierda, `-1` derecha). */
function haciaLaBisagra(x: number, y: number, ancho: number, alto: number, bisagra: number): Nodo {
  const [chapa, eje] = bisagra > 0 ? [x + ancho, x] : [x, x + ancho];
  return trazo(`M${n(chapa)} ${n(y)}L${n(eje)} ${n(y + alto / 2)}L${n(chapa)} ${n(y + alto)}`, 'lam-abre');
}

/** Los píxeles que necesita «antepecho» bajo el vano. */
const ALTO_DE_LA_PALABRA = 16;

export function laminaVano(original: VanoDeLamina, idDeTramas: string, o: OpcionesDeLamina = {}): Lamina {
  const orientado = desdeLaFachada(original);
  // El espejo va después de orientar la vista: primero se escoge desde dónde se mira.
  const v = orientado.espejo ? { ...orientado, bisagra: -orientado.bisagra || 1 } : orientado;
  // Cabe a lo ancho (con sus cotas a la izquierda) y a lo alto.
  const k = o.k ?? Math.min(104, 196 / v.ancho, 262 / (v.alto + v.antepecho));
  const x1 = ANCHO_DE_LAMINA / 2 - (v.ancho * k) / 2 + 16;
  const x2 = x1 + v.ancho * k;
  const y2 = PISO - v.antepecho * k;
  const y1 = y2 - v.alto * k;
  const conMarco = v.marco.length > 0;
  const a = conMarco ? 0.15 * k : 0;
  const r = Math.min(0.075 * k, (x2 - x1) / 6);
  const [i1, i2, j1] = [x1 + r, x2 - r, y1 + r];
  const j2 = v.llegaAlPiso ? PISO - 4 : y2 - r;
  const s: Nodo[] = o.soloFrente ? [] : [rect(0, 0, ANCHO_DE_LAMINA, PISO, 'lam-muro')];
  const frente = { x1: x1 - a, x2: x2 + a, y1: y1 - a, piso: PISO };

  if (conMarco) {
    s.push(rect(x1 - a + 3, y1 - a + 4, x2 - x1 + 2 * a, (v.llegaAlPiso ? PISO : Math.min(PISO, y2 + a)) - y1 + a - 4, 'lam-sombra'));
    const pieza = (x: number, y: number, w: number, h: number) => {
      s.push(rect(x, y, w, h, 'lam-cantera'));
      // El grano es un patrón de pantalla: en la lámina impresa la cantera va lisa.
      if (!o.soloFrente) s.push({ e: 'rect', a: { className: 'lam-grano', x: n(x), y: n(y), width: n(w), height: n(h), fill: `url(#${idDeTramas}-cantera)` } });
    };
    const alto = (v.llegaAlPiso ? PISO : y2) - y1;
    const jambas = Math.max(2, Math.round(alto / 62));
    for (const x of [x1 - a, x2]) for (let i = 0; i < jambas; i += 1) pieza(x, y1 + (alto * i) / jambas, a, alto / jambas);
    const dintel = (x2 - x1 + 2 * a) / 3;
    for (let i = 0; i < 3; i += 1) {
      pieza(x1 - a + dintel * i, y1 - a, dintel, a);
      if (!v.llegaAlPiso) pieza(x1 - a + dintel * i, y2, dintel, Math.min(a, PISO - y2));
    }
  }
  // El grosor del muro visto en perspectiva: un lado por cada uno que cuenta; sin boquilla, el canto del muro.
  const canto = (tono: 1 | 2 | 3) => (v.boquilla ? `lam-boquilla lam-boquilla--${tono}` : 'lam-canto');
  s.push(
    trazo(`M${n(x1)} ${n(y1)}L${n(i1)} ${n(j1)}V${n(j2)}L${n(x1)} ${n(y2)}Z`, canto(2)),
    trazo(`M${n(x2)} ${n(y1)}L${n(i2)} ${n(j1)}V${n(j2)}L${n(x2)} ${n(y2)}Z`, canto(1)),
    trazo(`M${n(x1)} ${n(y1)}H${n(x2)}L${n(i2)} ${n(j1)}H${n(i1)}Z`, canto(3)),
    trazo(`M${n(x1)} ${n(y2)}H${n(x2)}L${n(i2)} ${n(j2)}H${n(i1)}Z`, v.llegaAlPiso ? 'lam-piso' : canto(1)),
  );

  const c = Math.min(0.045 * k, r);
  if (v.tipo === 'puerta') {
    const dos = v.comoAbre === 'dos_hojas';
    const [hx, ancho, hy] = [i1 + c, i2 - i1 - 2 * c, j1 + c];
    const alto = j2 - hy;
    const hojas = dos ? 2 : 1;
    const an = ancho / hojas;
    s.push(rect(i1, j1, i2 - i1, j2 - j1, 'lam-chambrana'));
    for (let i = 0; i < hojas; i += 1) {
      const x = hx + an * i;
      // `1`: la bisagra a la izquierda y la chapa a la derecha.
      const bisagra = dos ? (i ? -1 : 1) : v.bisagra;
      const t = an * 0.17;
      const cx = bisagra > 0 ? x + an - 8 : x + 8;
      const cy = PISO - k;
      const mitad = alto * 0.5 - t * 1.4;
      s.push(rect(x, hy, an, alto, 'lam-hoja'), rect(x + t, hy + t, an - 2 * t, mitad, 'lam-hoja'), rect(x + t, hy + alto * 0.5 + t * 0.4, an - 2 * t, mitad, 'lam-hoja'));
      // Solo en papel: en pantalla el panel tiene su planta, que ya lo dice.
      if (o.soloFrente && (v.comoAbre === 'una_hoja' || v.comoAbre === 'dos_hojas')) s.push(haciaLaBisagra(x, hy, an, alto, bisagra));
      if (v.comoAbre === 'corrediza') s.push(rect(cx - 2.4, cy - 14, 4.8, 28, 'lam-metal', 2), flecha(x + an / 2, cy - 40, v.bisagra));
      else s.push(rect(cx - 2.4, cy - 9, 4.8, 18, 'lam-metal', 2), trazo(`M${n(cx)} ${n(cy - 2)}h${n(-bisagra * 11)}`, 'lam-trazo'));
    }
    s.push(rect(i1, j1, i2 - i1, 6, 'lam-caida'));
  } else if (DE_VIDRIO.includes(v.tipo)) {
    const [hx, ancho, hy] = [i1 + c, i2 - i1 - 2 * c, j1 + c];
    const alto = j2 - hy - c;
    const abre = v.tipo === 'cancel_acceso' ? 'corrediza' : v.comoAbre;
    s.push(rect(i1, j1, i2 - i1, j2 - j1, 'lam-aluminio'));
    // Sin «cómo abre», solo su vidrio: sin hojas ni flechas.
    if (abre === null || v.tipo === 'cancel_bano') s.push(...cristal(hx, hy, ancho, alto));
    else {
      const hojas = abre === 'corrediza' ? (v.ancho >= 2.2 ? 4 : 2) : abre === 'dos_hojas' ? 2 : 1;
      const an = ancho / hojas;
      for (let i = 0; i < hojas; i += 1) {
        const x = hx + an * i;
        const t = 3.6;
        s.push(rect(x, hy, an, alto, 'lam-aluminio'), ...cristal(x + t, hy + t, an - 2 * t, alto - 2 * t));
        if (abre === 'corrediza') {
          const d = i % 2 ? -1 : 1;
          s.push(flecha(x + an / 2, hy + alto * 0.78, d), rect(d > 0 ? x + 0.6 : x + an - 3, hy + alto / 2 - 9, 2.4, 18, 'lam-metal'));
        }
        if (!o.soloFrente) continue;
        if (abre === 'una_hoja' || abre === 'dos_hojas') s.push(haciaLaBisagra(x + t, hy + t, an - 2 * t, alto - 2 * t, abre === 'dos_hojas' ? (i ? -1 : 1) : v.bisagra));
        if (abre === 'proyeccion') s.push(trazo(`M${n(x + t)} ${n(hy + alto - t)}L${n(x + an / 2)} ${n(hy + t)}L${n(x + an - t)} ${n(hy + alto - t)}`, 'lam-abre'));
        if (abre === 'fija') s.push(texto(x + an / 2, hy + alto / 2, 'F', { textAnchor: 'middle' }));
      }
    }
    s.push(rect(i1, j1, i2 - i1, 5, 'lam-caida'));
  }
  if (v.sellado) s.push(trazo(v.llegaAlPiso ? `M${n(x1)} ${PISO}V${n(y1)}H${n(x2)}V${PISO}` : `M${n(x1)} ${n(y1)}H${n(x2)}V${n(y2)}H${n(x1)}Z`, 'lam-sellado'));

  const xc = x1 - a - 12;
  s.push(...cotaH(x1, x2, y1 - a - 10, v.ancho.toFixed(2)), ...cotaV(xc, y1, y2, v.alto.toFixed(2)));
  if (v.antepecho > 0) {
    const y = Math.min((y2 + PISO) / 2, PISO - 10);
    s.push(...cotaV(xc, y2, PISO, v.antepecho.toFixed(2), y));
    // La palabra solo si cabe entre el vano (con su marco) y el piso; si no, queda la medida.
    if (!o.soloFrente && PISO - (y2 + a) >= ALTO_DE_LA_PALABRA) s.push(nota(xc + 8, y, 'antepecho'));
  }
  if (o.soloFrente) {
    s.push(trazo(`M${n(xc - 20)} ${PISO}H${n(x2 + a + 20)}`, 'lam-suelo'));
    return { nodos: s, alto: PISO, k, frente };
  }
  s.push(trazo(`M0 ${PISO}H${ANCHO_DE_LAMINA}`, 'lam-suelo'));

  // El corte en planta, alineado con lo de arriba; la fachada queda abajo.
  const h = (v.grosor * k) / 2;
  const planta = Math.max(PLANTA, PISO + 56 + h);
  s.push(trazo(`M${n(x1)} ${PISO + 4}V${n(planta - h - 2)}M${n(x2)} ${PISO + 4}V${n(planta - h - 2)}`, 'lam-guia'));
  const vuelo = v.comoAbre === 'proyeccion' && v.caraDerecha === 'fachada' && v.caraIzquierda !== 'fachada' ? 0.24 * k : 0;
  const cuerpo: Nodo[] = [rect(-ANCHO_DE_LAMINA, -h, 2 * ANCHO_DE_LAMINA, 2 * h, 'm-borde')];
  cuerpo.push(
    v.material
      ? { e: 'rect', a: { className: `m-trama m-trama--${v.material}`, x: -ANCHO_DE_LAMINA, y: n(-h), width: 2 * ANCHO_DE_LAMINA, height: n(2 * h), fill: `url(#${idDeTramas}-${v.material})` } }
      : rect(-ANCHO_DE_LAMINA, -h, 2 * ANCHO_DE_LAMINA, 2 * h, 't-liso'),
  );
  cuerpo.push(
    ...dibujaVano(
      { tipo: v.tipo, ancho: v.ancho, grosor: v.grosor, bisagra: v.bisagra, ladoHoja: v.ladoHoja, apertura: v.apertura, comoAbre: v.comoAbre, fuera: vuelo ? 1 : 0, marco: v.marco },
      k,
      { det: true, boquilla: v.boquilla },
    ),
  );
  // La puerta que abre hacia la vista de frente ocupa su barrido debajo del muro.
  const barrido = v.tipo === 'puerta' && v.comoAbre !== 'corrediza' ? v.ancho * k * (v.comoAbre === 'dos_hojas' ? 0.5 : 1) : 0;
  const arriba = v.ladoHoja === -1 ? barrido : 0;
  const abajo = v.ladoHoja === -1 ? 0 : barrido;
  const centro = planta + Math.max(0, arriba - (planta - h - PISO - 30));
  s.push(g({ className: 'visor__dibujo', transform: `translate(${n((x1 + x2) / 2)} ${n(centro)})` }, cuerpo));
  const alto = centro + h + Math.max(abajo, vuelo) + 30;
  s.push(nota(10, 16, 'De frente'), nota(10, PISO + 18, 'En planta'));
  const nombre = (c: 'fachada' | 'interior') => (c === 'fachada' ? 'Fachada' : 'Interior');
  if (v.caraIzquierda) s.push(nota(ANCHO_DE_LAMINA - 10, centro - h - 14, nombre(v.caraIzquierda), 'end'));
  if (v.caraDerecha) s.push(nota(ANCHO_DE_LAMINA - 10, centro + h + 16, nombre(v.caraDerecha), 'end'));
  return { nodos: s, alto: n(alto), k, frente };
}

const RENGLONES = [
  { clave: 'boquilla', nombre: 'Boquilla', es: /boquilla/i },
  { clave: 'marco', nombre: 'Marco de cantera', es: /^marco.*cantera|^cantera.*marco/i },
  { clave: 'sellado', nombre: 'Sellado', es: /sellado.*marco/i },
] as const;

export type ClaveDeRenglon = (typeof RENGLONES)[number]['clave'];

/** Lo que mide cada renglón de cada clase, sin sumar ni calcular: las cantidades distintas que dio el servidor; `null`: no lleva. */
export function renglonesDeLamina(medidas: readonly { readonly nombre: string; readonly cantidad: string; readonly unidad: string }[]): {
  readonly clave: ClaveDeRenglon;
  readonly nombre: string;
  readonly cantidad: string | null;
}[] {
  return RENGLONES.map(({ clave, nombre, es }) => {
    const distintas = new Set(medidas.filter((m) => es.test(m.nombre)).map((m) => `${fmtNum(m.cantidad)} ${m.unidad}`));
    return { clave, nombre, cantidad: distintas.size > 0 ? [...distintas].join(' · ') : null };
  });
}
