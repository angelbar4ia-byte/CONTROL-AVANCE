/**
 * Las salidas (contactos, apagadores, luminarias, llaves, coladeras…): de tamaño fijo en pantalla, medidas en radios. `muro`: recargada en su muro con `+y`
 * hacia el cuarto; `techo`: centrada en su punto. El color es el de su especialidad.
 */

import type { Lapiz, Nodo, Punto } from './nodo';

export type ServicioDeSalida = 'af' | 'dr' | 'el' | 'ga';

export interface Salida {
  readonly servicio: ServicioDeSalida;
  readonly donde: 'muro' | 'techo';
  readonly dibuja: (l: Lapiz) => Nodo[];
}

const de = (servicio: ServicioDeSalida, donde: Salida['donde'], dibuja: Salida['dibuja']): Salida => ({ servicio, donde, dibuja });

/** La raya de un apagador con sus `cuantos` dientes. */
function diente(L: Lapiz['L'], x: number, y: number, dx: number, dy: number, cuantos: number): Nodo[] {
  return [
    L([[x, y], [x + dx * 2.1, y + dy * 2.1]]),
    ...Array.from({ length: cuantos }, (_, i) => {
      const t = 2.1 - i * 0.5;
      return L([[x + dx * t, y + dy * t], [x + dx * t + dy * 0.6, y + dy * t - dx * 0.6]]);
    }),
  ];
}

const contacto = ({ C, L }: Lapiz): Nodo[] => [C(0, 1, 1), L([[-0.35, 0.35], [-0.35, 2.35]]), L([[0.35, 0.35], [0.35, 2.35]])];
const apagador =
  (dientes: number, escalera = false) =>
  ({ C, L }: Lapiz): Nodo[] => [C(0, 0.75, 0.42, 's-t'), ...diente(L, 0, 0.75, 0.6, 0.8, dientes), ...(escalera ? diente(L, 0, 0.75, -0.6, 0.8, 1) : [])];
const gas = ({ L, C }: Lapiz): Nodo[] => [L([[0, 0], [1, 1.1], [0, 2.2], [-1, 1.1], [0, 0]], 's-c'), C(0, 1.1, 0.38, 's-t')];
const rejas = (p: readonly Punto[], L: Lapiz['L']) => L(p);

export const SALIDAS: Readonly<Record<string, Salida>> = {
  CON: de('el', 'muro', contacto),
  'CON·fuerza': de('el', 'muro', (l) => [...contacto(l), l.L([[-0.75, 1.1], [0.75, 1.1]])]),
  'CON·usb': de('el', 'muro', (l) => [...contacto(l), l.R(0.95, 1.5, 0.8, 0.8)]),
  'CON·intemperie': de('el', 'muro', (l) => [l.R(-1.25, 0, 2.5, 2.3), ...contacto(l)]),
  APA: de('el', 'muro', apagador(1)),
  'APA·doble': de('el', 'muro', apagador(2)),
  'APA·triple': de('el', 'muro', apagador(3)),
  'APA·escalera': de('el', 'muro', apagador(1, true)),
  'APA·contacto': de('el', 'muro', ({ C, L }) => [C(0, 1, 0.9), L([[-0.3, 0.4], [-0.3, 1.6]]), L([[0.3, 0.4], [0.3, 1.6]]), ...diente(L, 0.6, 1.6, 0.6, 0.8, 1)]),
  CEN: de('el', 'techo', ({ C, L }) => [C(0, 0, 1.15), L([[-0.81, -0.81], [0.81, 0.81]]), L([[0.81, -0.81], [-0.81, 0.81]])]),
  ARB: de('el', 'muro', ({ A, L }) => [A(0, 0, 1.15), L([[0, 0], [0, 1.15]]), L([[0, 1.6], [0, 2.1]]), L([[1.15, 1.15], [1.5, 1.5]]), L([[-1.15, 1.15], [-1.5, 1.5]])]),
  SPO: de('el', 'techo', ({ C }) => [C(0, 0, 1), C(0, 0, 0.42, 's-t')]),
  SPE: de('el', 'muro', ({ A }) => [A(0, 0, 1.05, 's-t')]),
  TV: de('el', 'muro', ({ R, L }) => [R(-1.35, 0.35, 2.7, 1.5, 's-c', 0.2), L([[-0.7, 2.25], [0.7, 2.25]])]),
  TVA: de('el', 'techo', ({ L }) => [L([[0, 1.2], [0, -0.3]]), L([[-1.1, -1.2], [0, -0.1], [1.1, -1.2]]), L([[-0.7, 1.2], [0.7, 1.2]])]),
  VYD: de('el', 'muro', ({ L }) => [L([[-1.1, 0], [1.1, 0], [0, 1.9], [-1.1, 0]], 's-t')]),
  TIM: de('el', 'muro', ({ A, C }) => [A(0, 0.2, 1.1), C(0, 1.75, 0.28, 's-t')]),
  ZUM: de('el', 'muro', ({ A, L }) => [A(0, 0.2, 1.1), L([[-0.5, 1.7], [0.5, 1.7]]), L([[-0.3, 2.1], [0.3, 2.1]])]),
  ACO: de('el', 'muro', ({ C, L }) => [C(0, 1.15, 1.15), L([[0.3, 0.35], [-0.4, 1.2], [0.35, 1.15], [-0.25, 1.95]])]),
  CDC: de('el', 'muro', ({ R, L }) => [R(-1.7, 0, 3.4, 1.4), L([[-1.7, 1.4], [1.7, 0], [1.7, 1.4], [-1.7, 1.4]], 's-t')]),
  LLN: de('af', 'muro', ({ C, L }) => [C(0, 1, 0.75), L([[0, 0], [0, 0.25]]), L([[-0.75, 1], [0.75, 1]]), L([[0, 1.75], [0, 2.3]])]),
  COL: de('dr', 'techo', ({ R, C, L }) => [R(-1.05, -1.05, 2.1, 2.1), C(0, 0, 0.7), L([[-0.5, -0.5], [0.5, 0.5]]), L([[0.5, -0.5], [-0.5, 0.5]])]),
  COLJ: de('dr', 'techo', ({ R, L }) => [
    R(-1.05, -1.05, 2.1, 2.1), ...[-0.35, 0.35].flatMap((q) => [rejas([[q, -1.05], [q, 1.05]], L), rejas([[-1.05, q], [1.05, q]], L)]),
  ]),
  RES: de('dr', 'techo', ({ C, L }) => [C(0, 0, 1), L([[0, 0.55], [0, -1.9]]), L([[-0.45, -1.35], [0, -1.9], [0.45, -1.35]])]),
  BAN: de('dr', 'techo', ({ C, A }) => [C(0, 0, 1.05), A(0, 0, 1.05, 's-t')]),
  BAP: de('af', 'techo', ({ C, L }) => [C(0, 0, 1.05), L([[0, -0.6], [0, 0.6]]), L([[-0.4, 0.2], [0, 0.65], [0.4, 0.2]])]),
  GES: de('ga', 'muro', gas),
  GED: de('ga', 'muro', gas),
  GRE: de('ga', 'muro', gas),
  GCV: de('ga', 'muro', ({ R, L }) => [R(-1.4, 0, 2.8, 1.9), L([[-0.9, 0.45], [0.9, 1.45], [0.9, 0.45], [-0.9, 1.45], [-0.9, 0.45]])]),
};

/** La salida que corresponde al tipo elegido («Doble», «De fuerza duplex»…). */
export function claveDeSalida(simbolo: string, tipo: string | null | undefined): string {
  const t = (tipo ?? '').toLowerCase();
  if (simbolo === 'APA') {
    if (/contacto/.test(t)) return 'APA·contacto';
    if (/escalera/.test(t)) return 'APA·escalera';
    if (/triple/.test(t)) return 'APA·triple';
    return /doble|2[ _]/.test(t) ? 'APA·doble' : 'APA';
  }
  if (simbolo === 'CON') return /fuerza/.test(t) ? 'CON·fuerza' : /usb/.test(t) ? 'CON·usb' : /intemperie/.test(t) ? 'CON·intemperie' : 'CON';
  return simbolo;
}
