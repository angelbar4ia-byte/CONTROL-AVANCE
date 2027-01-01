/** Una casa de 8 × 11 m, con las unidades del plano en metros, y las cajas de lo que se escribe en su planta. Para las pruebas de las láminas. */

import type { LaminasRespuesta } from '@/api/generado/modelo';
import { datosDelDibujo, type TrazoDeDatos } from '@/cuantificador/dibujo/datos';
import type { Nodo } from '@/cuantificador/dibujo/nodo';
import type { EntradaDeLamina } from '@/cuantificador/laminas/alb';
import { anchoDe } from '@/cuantificador/laminas/letra';
import { VISTA_NORMAL, type VistaDelPlano } from '@/cuantificador/vista';

const MUROS: [number, number][][] = [
  [[0, 0], [8, 0]],
  [[8, 0], [8, 11]],
  [[8, 11], [0, 11]],
  [[0, 11], [0, 0]],
  [[0, 6], [8, 6]],
  [[1.8, 6], [1.8, 11]],
];

const trazos: TrazoDeDatos[] = MUROS.map((coordinates, i) => ({
  id: `t${i}`,
  geometry: { type: 'LineString', coordinates },
  properties: { grosor_m: '0.15', alineacion: 'centro', muro_material: 'tabique_rojo' },
}) as unknown as TrazoDeDatos);

const ejes = [
  ...[0, 1.8, 8].map((posicion, i) => ({ sentido: 'x' as const, rotulo: 'ABC'[i]!, posicion, vertical: true, distancia_m: null })),
  ...[0, 6, 11].map((posicion, i) => ({ sentido: 'y' as const, rotulo: String(i + 1), posicion, vertical: false, distancia_m: null })),
];

const datos: LaminasRespuesta = {
  plano_id: 'p',
  version_plano: 1,
  cajetin: { organizacion: 'Constructora de prueba', proyecto: 'Proyecto', obra: 'OB-1', prototipo: null, nivel: null, hoja_numero: 1, hojas_total: 1, generado_por: null },
  m_por_unidad: 1,
  ejes,
  ejes_propuestos: false,
  avisos: [],
  sin_capturar: [],
  muros: [],
  trazos_de_muro: MUROS.map((_, i) => `t${i}`),
  piezas: [],
  castillos: [],
  vanos: [],
  cuartos: [],
  corte: null,
};

export const casa = (cambios: Partial<Omit<EntradaDeLamina, 'datos'>> & { datos?: Partial<LaminasRespuesta> } = {}): EntradaDeLamina => ({
  dibujo: datosDelDibujo(trazos, [], { unidadesPorMetro: 1 }),
  vanos: [],
  vista: VISTA_NORMAL,
  papel: 'doble_carta',
  escala: 'auto',
  cantidades: true,
  ...cambios,
  datos: { ...datos, ...cambios.datos },
});

export const VISTAS: readonly (readonly [string, VistaDelPlano])[] = [
  ['derecha', VISTA_NORMAL],
  ['girada 90°', { rotacionGrados: 90, volteoH: false, volteoV: false }],
  ['en espejo', { rotacionGrados: 0, volteoH: true, volteoV: false }],
];

export interface CajaEscrita {
  readonly texto: string;
  readonly x1: number;
  readonly y1: number;
  readonly x2: number;
  readonly y2: number;
}

type Caja = Omit<CajaEscrita, 'texto'>;

export const seTocan = (a: Caja, b: Caja): boolean => a.x1 < b.x2 && b.x1 < a.x2 && a.y1 < b.y2 && b.y1 < a.y2;

export const todos = (nodo: Nodo): Nodo[] => [nodo, ...(nodo.h ?? []).flatMap(todos)];

export const textos = (nodos: readonly Nodo[]): { texto: string; tam: number }[] =>
  nodos.flatMap(todos).filter((x) => x.texto !== undefined).map((x) => ({ texto: x.texto!, tam: Number(x.a['font-size']) }));

/** La caja de un texto derecho, con su ancla; un texto girado 90° cambia de ancho por alto. */
function cajaDeTexto(x: Nodo): CajaEscrita {
  const tam = Number(x.a['font-size']);
  const w = anchoDe(x.texto!, tam, x.a['font-weight'] === 'bold' ? 600 : 400);
  const [px, py] = [Number(x.a.x), Number(x.a.y)];
  const desde = x.a['text-anchor'] === 'middle' ? -w / 2 : x.a['text-anchor'] === 'end' ? -w : 0;
  const caja = { x1: px + desde, x2: px + desde + w, y1: py - tam * 0.72, y2: py + tam * 0.05 };
  if (!String(x.a.transform ?? '').startsWith('rotate(-90')) return { texto: x.texto!, ...caja };
  return { texto: x.texto!, x1: px - tam * 0.72, x2: px + tam * 0.05, y1: py - desde - w, y2: py - desde };
}

/** Lo escrito en la planta y sus figuras (cuadro, triángulo, círculo de acabado). */
export function cajasDeLaPlanta(nodos: readonly Nodo[]): { textos: CajaEscrita[]; figuras: Caja[] } {
  const planta = nodos.find((x) => x.a.className === 'planta')!;
  const dentro = todos(planta);
  const figuras = dentro.filter((x) => x.a.className === 'figura').map((x): Caja => {
    if (x.e === 'rect') return { x1: Number(x.a.x), y1: Number(x.a.y), x2: Number(x.a.x) + Number(x.a.width), y2: Number(x.a.y) + Number(x.a.height) };
    if (x.e === 'circle') {
      const [cx, cy, r] = [Number(x.a.cx), Number(x.a.cy), Number(x.a.r)];
      return { x1: cx - r, y1: cy - r, x2: cx + r, y2: cy + r };
    }
    const puntos = [...String(x.a.d).matchAll(/(-?[\d.]+) (-?[\d.]+)/g)].map((m) => [Number(m[1]), Number(m[2])] as const);
    const xs = puntos.map((p) => p[0]);
    const ys = puntos.map((p) => p[1]);
    return { x1: Math.min(...xs), y1: Math.min(...ys), x2: Math.max(...xs), y2: Math.max(...ys) };
  });
  return { textos: dentro.filter((x) => x.texto !== undefined).map(cajaDeTexto), figuras };
}

export const encimados = (cajas: readonly CajaEscrita[]): string[] =>
  cajas.flatMap((a, i) => cajas.slice(i + 1).filter((b) => seTocan(a, b)).map((b) => `«${a.texto}» con «${b.texto}»`));
