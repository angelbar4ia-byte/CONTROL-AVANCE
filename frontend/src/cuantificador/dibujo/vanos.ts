/**
 * Un vano en planta. En píxeles, con el muro a lo largo de `x` y el cuerpo del muro centrado en `y = 0`; `+y` es la derecha del muro según corre su línea.
 * Lo que no se sabe no se inventa: sin `comoAbre`, la puerta es de una hoja y la ventana sale solo con su vidrio; sin lado de fachada, sin vuelo.
 */

import { linea, n, rect, trazo, circulo, g, type Nodo } from './nodo';

export type ComoAbre = 'corrediza' | 'dos_hojas' | 'fija' | 'proyeccion' | 'una_hoja';

export interface VanoADibujar {
  readonly tipo: string;
  /** Ancho y grosor del muro, en metros. */
  readonly ancho: number;
  readonly grosor: number;
  readonly bisagra: number;
  readonly ladoHoja: number;
  readonly apertura: number;
  readonly comoAbre: ComoAbre | null;
  /** Hacia dónde queda la fachada: `1` (+y), `-1` (-y) o `0` si no se sabe o son los dos. */
  readonly fuera: number;
  /** En qué caras lleva marco de cantera: `1` (+y) y/o `-1` (-y). */
  readonly marco: readonly number[];
}

const DE_VIDRIO = ['ventana', 'ventanal', 'cancel', 'cancel_acceso'];

function flecha(x: number, y: number, sentido: number, k: number): Nodo {
  const a = Math.max(0.16 * k, 9);
  const p = Math.max(0.035 * k, 2.6);
  const d = sentido;
  return trazo(`M${n(x - (d * a) / 2)} ${n(y)}h${n(d * a)}m${n(-d * p)} ${n(-p)}l${n(d * p)} ${n(p)}l${n(-d * p)} ${n(p)}`, 'v-flecha');
}

/**
 * `k`: píxeles por metro. Chapa, bisagra y flechas solo desde 110 (o si se piden, como en la lámina); por debajo de 50 queda el vidrio o la hoja.
 * `boquilla`: las jambas la llevan marcada.
 */
export function dibujaVano(v: VanoADibujar, k: number, { det = k >= 110, boquilla = false }: { readonly det?: boolean; readonly boquilla?: boolean } = {}): Nodo[] {
  const w = v.ancho * k;
  const e = v.grosor * k;
  const h = e / 2;
  const m = w / 2;
  const lejos = k < 50;
  const l = v.ladoHoja === 1 ? 1 : -1;
  const b = v.bisagra === 1 ? 1 : -1;
  const s: Nodo[] = [];
  const canto = (y: number, c: string) => linea(-m, y, m, y, c);
  const sale = (c: number) => (v.marco.includes(c) ? Math.max(0.05 * k, 3) : 0);
  if (v.tipo !== 'domo' && v.tipo !== 'cancel_bano') s.push(rect(-m, -h - 1.4, w, e + 2.8, 'v-corte'));

  if (v.tipo === 'puerta') {
    // Marco pegado a la cara hacia donde abre; la hoja gira en su esquina y llega justo al marco de enfrente.
    const f = Math.max(0.045 * k, 2.4);
    const d = Math.min(e, Math.max(0.1 * k, 5));
    const grueso = Math.max(0.04 * k, 3);
    const y = l > 0 ? h - d : -h;
    const x = m - f;
    const abre = v.comoAbre ?? 'una_hoja';
    s.push(canto(-h, 'v-umbral'), canto(h, 'v-umbral'), rect(-m, y, f, d, 'v-chambrana'), rect(x, y, f, d, 'v-chambrana'));
    const hoja = (s1: number, largo: number): Nodo => {
      const ap = v.apertura;
      const r = (ap * Math.PI) / 180;
      const fin = `${n(largo * Math.cos(r))} ${n(largo * Math.sin(r))}`;
      const arco = `A${n(largo)} ${n(largo)} 0 0 1 ${fin}`;
      const c = largo - 0.06 * k;
      const z = Math.max(0.03 * k, 2.4);
      const cuerpo: Nodo[] = [rect(0, -grueso, largo, grueso, 'v-hoja')];
      if (det) cuerpo.push(trazo(`M${n(c)} ${n(-grueso)}v${n(-z)}h${n(-0.075 * k)}M${n(c)} 0v${n(z)}h${n(-0.075 * k)}`, 'v-chapa'));
      return g({ transform: `translate(${n(-s1 * x)} ${n(l * h)}) scale(${s1} ${l})` }, [
        ...(ap > 0 ? [trazo(`M0 0H${n(largo)}${arco}Z`, 'v-barre'), trazo(`M${n(largo)} 0${arco}`, 'v-arco')] : []),
        g({ transform: `rotate(${ap})` }, cuerpo),
        ...(det ? [circulo(0, 0, Math.max(0.011 * k, 1.3), 'v-gozne')] : []),
      ]);
    };
    if (abre === 'corrediza') {
      const y0 = l > 0 ? h + 0.02 * k : -h - 0.02 * k - grueso;
      s.push(rect(-m, y0, w, grueso, 'v-proy'), rect(-m - b * w * 0.55, y0, w, grueso, 'v-hoja'), flecha(b * w * 0.16, l * (h + grueso + 0.09 * k), b, k));
    } else if (abre === 'dos_hojas') s.push(hoja(1, x), hoja(-1, x));
    else s.push(hoja(b, 2 * x));
  } else if (DE_VIDRIO.includes(v.tipo)) {
    const piso = v.tipo === 'cancel' || v.tipo === 'cancel_acceso';
    const p = Math.max(0.045 * k, 2.6);
    const q = Math.max(0.035 * k, 2.8);
    const util = w - 2 * p;
    const abre: ComoAbre | null = v.tipo === 'cancel_acceso' ? 'corrediza' : v.comoAbre;
    // Con antepecho se ve el muro de abajo: vidrio de cara a cara. De piso a cadena solo se ve el riel.
    if (piso) s.push(canto(-h, 'v-umbral'), canto(h, 'v-umbral'), rect(-m, -q - 0.8, w, 2 * q + 1.6, 'v-riel'));
    else s.push(rect(-m, -h, w, e, 'v-vidrio'), canto(-h, 'v-borde'), canto(h, 'v-borde'));
    const cristal = (x: number, y: number, a: number): Nodo[] => {
      const t = Math.max(0.03 * k, 2);
      return [rect(x, y, a, q, 'v-cristal'), linea(x + t, y + q / 2, x + a - t, y + q / 2, 'v-luna'), rect(x, y, t, q, 'v-montante'), rect(x + a - t, y, t, q, 'v-montante')];
    };
    if (lejos || abre === null) {
      if (lejos || piso) s.push(linea(-m, 0, m, 0, 'v-luna'));
    } else if (abre === 'corrediza') {
      const hojas = v.ancho >= 2.2 ? 4 : 2;
      const a = util / hojas;
      const encima = Math.max(0.045 * k, 4);
      for (let i = 0; i < hojas; i += 1) {
        const y = hojas === 2 ? (i ? 0 : -q) : i % 3 ? 0 : -q;
        const x1 = -m + p + i * a - (i ? encima / 2 : 0);
        const x2 = -m + p + (i + 1) * a + (i < hojas - 1 ? encima / 2 : 0);
        s.push(...cristal(x1, y, x2 - x1));
      }
      if (det) {
        const y = (c: number) => (h > q + 9 ? q + (h - q) / 2 : h + sale(c) + Math.max(0.11 * k, 6));
        if (hojas === 2) s.push(flecha(-util / 4, -y(-1), 1, k), flecha(util / 4, y(1), -1, k));
        else s.push(flecha(-a / 2, y(1), -1, k), flecha(a / 2, y(1), 1, k));
      }
    } else {
      const hojas = abre === 'dos_hojas' ? 2 : 1;
      for (let i = 0; i < hojas; i += 1) s.push(...cristal(-m + p + (util * i) / hojas, -q / 2, util / hojas));
      if (abre === 'proyeccion' && v.fuera !== 0) {
        const c = v.fuera;
        s.push(trazo(`M${n(-m + p)} ${n(c * h)}V${n(c * (h + 0.24 * k))}H${n(m - p)}V${n(c * h)}`, 'v-proy'));
      }
    }
    const z = Math.min(e, Math.max(2 * q + 2, 0.07 * k));
    s.push(rect(-m, -z / 2, p, z, 'v-poste'), rect(m - p, -z / 2, p, z, 'v-poste'));
  } else if (v.tipo === 'cancel_bano') {
    const q = Math.max(0.03 * k, 2.6);
    const p = Math.max(0.045 * k, 4);
    s.push(rect(-m, -q / 2, w, q, 'v-cristal'), linea(-m, 0, m, 0, 'v-luna'), rect(-m, -p / 2, p, p, 'v-poste'), rect(m - p, -p / 2, p, p, 'v-poste'));
    if (det) s.push(flecha(0, p + 0.05 * k, 1, k));
  } else if (v.tipo === 'domo') {
    s.push(rect(-m, -m, w, w, 'v-proy'), linea(-m, -m, m, m, 'v-proy'), linea(m, -m, -m, m, 'v-proy'));
  } else s.push(canto(-h, 'v-proy'), canto(h, 'v-proy'));

  if (v.tipo !== 'domo' && v.tipo !== 'cancel_bano') s.push(linea(-m, -h, -m, h, 'v-jamba'), linea(m, -h, m, h, 'v-jamba'));
  if (boquilla && v.tipo !== 'domo' && v.tipo !== 'cancel_bano') s.push(linea(-m, -h, -m, h, 'v-boquilla'), linea(m, -h, m, h, 'v-boquilla'));
  for (const c of v.marco) {
    const a = 0.15 * k;
    const f = Math.max(0.05 * k, 3);
    const y = c > 0 ? h : -h - f;
    // El repisón solo bajo una ventana: puertas, arcos, pasos y lo que llega al piso no lo llevan.
    if (v.tipo === 'ventana' || v.tipo === 'ventanal') s.push(rect(-m, y, w, f, 'v-cantera v-repison'));
    s.push(rect(-m - a, y, a, f, 'v-cantera'), rect(m, y, a, f, 'v-cantera'));
  }
  return s;
}

/** Castillo: macizo; desde 28 px, con su estribo y sus varillas. Centrado en el origen, `ancho` a lo largo de `x`. */
export function dibujaCastillo(ancho: number, alto: number): Nodo[] {
  const s: Nodo[] = [rect(-ancho / 2, -alto / 2, ancho, alto, 'k-pieza')];
  const lado = Math.min(ancho, alto);
  if (lado < 28) return s;
  const i = lado * 0.2;
  const r = Math.max(lado * 0.055, 1);
  s.push(rect(-ancho / 2 + i, -alto / 2 + i, ancho - 2 * i, alto - 2 * i, 'k-estribo', 2));
  for (const a of [-1, 1]) for (const b of [-1, 1]) s.push(circulo(a * (ancho / 2 - i - r), b * (alto / 2 - i - r), r, 'k-varilla'));
  return s;
}
