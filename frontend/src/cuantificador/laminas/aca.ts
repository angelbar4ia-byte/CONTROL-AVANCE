/**
 * La lámina de acabados (ACA): sobre la planta tenue, cada cuarto con sus tres figuras (piso, muro y techo) y la seña de su piso, el azulejo junto a sus
 * muros y las caras que llevan otro acabado; a un lado las tablas. Los números, las capas y los m² llegan hechos del servidor.
 */

import type { AcabadosDeLamina, RenglonDeAcabados } from '@/api/generado/modelo';
import { fmtNum } from '@/lib/formato';

import { camino, circulo, linea, rect, trazo, type Nodo, type Punto } from '../dibujo/nodo';

import type { EntradaDeLamina, ResultadoDeLamina } from './alb';
import { componerConFondo, type Lienzo } from './fondo';
import { t, type Celda, type Tabla } from './hoja';
import { anchoDe } from './letra';
import { seTocan, type CajaDeRotulo } from './lugares';

export type Figura = 'piso' | 'muro' | 'techo';

/** Cuadro para el piso, triángulo para el muro y círculo para el techo, con su número; sin acabado, «–». */
export function figura(cual: Figura, numero: number | null | undefined, x: number, y: number): Nodo[] {
  const escrito = numero == null ? '–' : String(numero);
  const forma =
    cual === 'piso' ? rect(x - 19, y - 19, 38, 38, 'figura')
    : cual === 'techo' ? circulo(x, y, 21, 'figura')
    : trazo(camino([[x, y - 26], [x + 27, y + 19], [x - 27, y + 19]], true), 'figura');
  return [forma, t(x, y + (cual === 'muro' ? 13 : 8), escrito, 22, { ancla: 'middle', peso: 600 })];
}

/** Las señas de piso, en orden de número: rejilla, rayas, cortadas, puntos y más rayas. La rejilla chica va de las últimas: pesa más que los muros. No
 * son el despiece. */
const SENAS: readonly { readonly grados: readonly number[]; readonly paso: number; readonly clase: string; readonly puntos?: boolean }[] = [
  { grados: [0, 90], paso: 40, clase: 'sena' },
  { grados: [45], paso: 26, clase: 'sena' },
  { grados: [0], paso: 24, clase: 'sena-guion' },
  { grados: [], paso: 28, clase: 'sena-punto', puntos: true },
  { grados: [-45], paso: 26, clase: 'sena' },
  { grados: [90], paso: 22, clase: 'sena' },
  { grados: [0], paso: 18, clase: 'sena' },
  { grados: [45, -45], paso: 40, clase: 'sena' },
  { grados: [0, 90], paso: 22, clase: 'sena' },
  { grados: [45], paso: 46, clase: 'sena-guion' },
];

const dentroDe = (anillos: readonly (readonly Punto[])[], [x, y]: Punto): boolean => {
  let dentro = false;
  for (const anillo of anillos) {
    anillo.forEach((a, i) => {
      const b = anillo[(i + 1) % anillo.length]!;
      if (a[1] <= y !== b[1] <= y && x < a[0] + ((y - a[1]) / (b[1] - a[1])) * (b[0] - a[0])) dentro = !dentro;
    });
  }
  return dentro;
};

/** La seña `numero` recortada al polígono (con sus huecos). */
export function sena(anillos: readonly (readonly Punto[])[], numero: number): Nodo[] {
  const s = SENAS[(numero - 1) % SENAS.length]!;
  const todos = anillos.flat();
  if (todos.length === 0) return [];
  if (s.puntos) {
    const xs = todos.map((p) => p[0]);
    const ys = todos.map((p) => p[1]);
    const nodos: Nodo[] = [];
    for (let x = Math.ceil(Math.min(...xs) / s.paso) * s.paso; x < Math.max(...xs); x += s.paso) {
      for (let y = Math.ceil(Math.min(...ys) / s.paso) * s.paso; y < Math.max(...ys); y += s.paso) {
        if (dentroDe(anillos, [x, y])) nodos.push(circulo(x, y, 2.6, s.clase));
      }
    }
    return nodos;
  }
  let d = '';
  for (const grados of s.grados) {
    const r = (grados * Math.PI) / 180;
    const u: Punto = [Math.cos(r), Math.sin(r)];
    const v: Punto = [-u[1], u[0]];
    const en = (p: Punto) => p[0] * v[0] + p[1] * v[1];
    const q = todos.map(en);
    for (let c = Math.ceil(Math.min(...q) / s.paso) * s.paso + 0.01; c < Math.max(...q); c += s.paso) {
      const cortes: number[] = [];
      for (const anillo of anillos) {
        anillo.forEach((a, i) => {
          const b = anillo[(i + 1) % anillo.length]!;
          const [ea, eb] = [en(a) - c, en(b) - c];
          if (ea < 0 !== eb < 0) {
            const f = ea / (ea - eb);
            cortes.push((a[0] + (b[0] - a[0]) * f) * u[0] + (a[1] + (b[1] - a[1]) * f) * u[1]);
          }
        });
      }
      cortes.sort((a, b) => a - b);
      for (let i = 0; i + 1 < cortes.length; i += 2) {
        const P = (m: number): Punto => [u[0] * m + v[0] * c, u[1] * m + v[1] * c];
        d += camino([P(cortes[i]!), P(cortes[i + 1]!)]);
      }
    }
  }
  return d ? [trazo(d, s.clase)] : [];
}

const unidad = ([x, y]: Punto): Punto => {
  const l = Math.hypot(x, y) || 1;
  return [x / l, y / l];
};

interface Corrida {
  readonly muro: number;
  readonly azulejo: boolean;
  readonly propia: boolean;
  readonly a: Punto;
  readonly b: Punto;
  /** Hacia dónde mira, en la hoja. */
  readonly n: Punto;
}

/** Las caras ya en la hoja, uniendo las que siguen de frente con lo mismo: un triángulo por cara corrida, no uno por tramo. */
export function corridas(aca: AcabadosDeLamina, l: Pick<Lienzo, 'H' | 'D'>): Corrida[] {
  const grupos = new Map<string, Corrida[]>();
  for (const c of aca.caras) {
    const [a, b] = [l.H([c.x1, c.y1]), l.H([c.x2, c.y2])];
    const nn = unidad(l.D([c.nx, c.ny]));
    const u = unidad([-nn[1], nn[0]]);
    const derecha: Punto = u[0] < -1e-6 || (Math.abs(u[0]) <= 1e-6 && u[1] < 0) ? [-u[0], -u[1]] : u;
    const [p, q] = [a, b].sort((m, o) => (m[0] - o[0]) * derecha[0] + (m[1] - o[1]) * derecha[1]) as [Punto, Punto];
    const llave = [c.muro, c.azulejo, c.propia, c.fachada, Math.round(nn[0] * 100), Math.round(nn[1] * 100), Math.round((p[0] * nn[0] + p[1] * nn[1]) / 6)].join(' ');
    grupos.set(llave, [...(grupos.get(llave) ?? []), { muro: c.muro, azulejo: c.azulejo, propia: c.propia, a: p, b: q, n: nn }]);
  }
  return [...grupos.values()].flatMap((grupo) => {
    const u = unidad([-grupo[0]!.n[1], grupo[0]!.n[0]]);
    const derecha: Punto = u[0] < -1e-6 || (Math.abs(u[0]) <= 1e-6 && u[1] < 0) ? [-u[0], -u[1]] : u;
    const en = (p: Punto) => p[0] * derecha[0] + p[1] * derecha[1];
    const salida: Corrida[] = [];
    for (const c of [...grupo].sort((x, y) => en(x.a) - en(y.a))) {
      const ultima = salida.at(-1);
      // Hasta 25 cm de separación: el grosor de un muro que topa no parte la cara.
      if (ultima && en(c.a) - en(ultima.b) <= 30) {
        if (en(c.b) > en(ultima.b)) salida[salida.length - 1] = { ...ultima, b: c.b };
      } else salida.push(c);
    }
    return salida;
  });
}

const cajaAlrededor = ([x, y]: Punto, mx: number, my: number): CajaDeRotulo => ({ x1: x - mx, x2: x + mx, y1: y - my, y2: y + my });

const PASO_DE_FIGURA = 48;

/** La etiqueta de un cuarto: su nombre y las tres figuras, dentro de su cuarto si caben. */
function etiquetas(aca: AcabadosDeLamina, l: Lienzo): Nodo[] {
  const nodos: Nodo[] = [];
  // Primero los cuartos chicos: tienen menos dónde moverse.
  const area = (anillo: readonly Punto[]) => Math.abs(anillo.reduce((s, a, i) => s + a[0] * anillo[(i + 1) % anillo.length]![1] - anillo[(i + 1) % anillo.length]![0] * a[1], 0));
  const cuartos = aca.cuartos.map((c) => ({ c, anillos: c.contorno.map((a) => a.map(l.H)) })).sort((a, b) => area(a.anillos[0]!) - area(b.anillos[0]!));
  for (const { c, anillos } of cuartos) {
    const [x, y] = l.H([c.x, c.y]);
    const nombre = c.nombre.toUpperCase();
    const w = Math.max(anchoDe(nombre, 22, 600) + 8, 3 * PASO_DE_FIGURA);
    const caja = (p: Punto) => cajaAlrededor(p, w / 2, 40);
    const cabe = (p: Punto) => {
      const q = caja(p);
      return l.sitio.libre(q) && !l.muros.some((m) => seTocan(m, q));
    };
    const lugares = [0, -40, 40, -80, 80, -130, 130, -190, 190].flatMap((dy) => [0, -50, 50, -100, 100, -160, 160].map((dx): Punto => [x + dx, y + dy]));
    const adentro = (p: Punto) => {
      const q = caja(p);
      return ([[q.x1, q.y1], [q.x2, q.y1], [q.x2, q.y2], [q.x1, q.y2]] as Punto[]).every((e) => dentroDe(anillos, e));
    };
    const en = lugares.find((p) => adentro(p) && cabe(p)) ?? lugares.find((p) => dentroDe(anillos, p) && cabe(p)) ?? lugares.find(cabe) ?? [x, y];
    l.sitio.ocupar(caja(en));
    const q = caja(en);
    nodos.push(
      rect(q.x1, q.y1, q.x2 - q.x1, q.y2 - q.y1, 'papel'),
      t(en[0], en[1] - 17, nombre, 22, { ancla: 'middle', peso: 600 }),
      ...figura('piso', c.piso, en[0] - PASO_DE_FIGURA, en[1] + 14),
      ...figura('muro', c.muro, en[0], en[1] + 16),
      ...figura('techo', c.techo, en[0] + PASO_DE_FIGURA, en[1] + 14),
    );
  }
  return nodos;
}

function capaDeAcabados(aca: AcabadosDeLamina, l: Lienzo): Nodo[] {
  const nodos: Nodo[] = [];
  const subzonas = aca.subzonas.map((s) => ({ ...s, anillos: s.contorno.map((a) => a.map(l.H)) }));
  // El piso de cada cuarto, sin sus subzonas, y encima las de cada una.
  for (const c of aca.cuartos) {
    if (c.piso == null) continue;
    const huecos = subzonas.filter((s) => dentroDe([c.contorno[0]!], [s.x, s.y])).map((s) => s.anillos[0]!);
    nodos.push(...sena([...c.contorno.map((a) => a.map(l.H)), ...huecos], c.piso));
  }
  for (const s of subzonas) {
    nodos.push(...(s.piso == null ? [] : sena(s.anillos, s.piso)), ...s.anillos.map((a) => trazo(camino(a, true), 'sena-borde')));
  }

  const caras = corridas(aca, l);
  const azulejo: Nodo[] = [];
  for (const c of caras) {
    if (!c.azulejo) continue;
    const corre = (p: Punto): Punto => [p[0] + c.n[0] * 9, p[1] + c.n[1] * 9];
    const [a, b] = [corre(c.a), corre(c.b)];
    azulejo.push(linea(a[0], a[1], b[0], b[1], 'con-azulejo'));
  }
  // La línea del azulejo va encima de las etiquetas: en un baño angosto el fondo de la etiqueta no la tapa.
  nodos.push(...etiquetas(aca, l), ...azulejo);

  for (const s of subzonas) {
    const [x, y] = l.H([s.x, s.y]);
    const en = [0, -50, 50, -90, 90].flatMap((dy) => [0, -60, 60].map((dx): Punto => [x + dx, y + dy])).find((p) => l.sitio.libre(cajaAlrededor(p, 24, 24))) ?? [x, y];
    l.sitio.ocupar(cajaAlrededor(en, 24, 24));
    nodos.push(...figura('piso', s.piso, en[0], en[1]));
  }

  for (const c of [...caras].sort((a, b) => Math.hypot(b.b[0] - b.a[0], b.b[1] - b.a[1]) - Math.hypot(a.b[0] - a.a[0], a.b[1] - a.a[1]))) {
    const largo = Math.hypot(c.b[0] - c.a[0], c.b[1] - c.a[1]);
    // Un canto (menos de 30 cm) no lleva triángulo.
    if (!c.propia || largo < 0.3 * l.k) continue;
    const lugares = [34, 46, 70].flatMap((lejos) =>
      [0.5, 0.3, 0.7, 0.15, 0.85, 0.4, 0.6].map((f): Punto => [c.a[0] + (c.b[0] - c.a[0]) * f + c.n[0] * lejos, c.a[1] + (c.b[1] - c.a[1]) * f + c.n[1] * lejos]),
    );
    const caja = (p: Punto) => cajaAlrededor(p, 28, 27);
    const en = lugares.find((p) => l.sitio.libre(caja(p)) && !l.muros.some((m) => seTocan(m, caja(p))));
    if (!en) continue;
    l.sitio.ocupar(caja(en));
    nodos.push(...figura('muro', c.muro, en[0], en[1] + 3));
  }
  return nodos;
}

/** La muestra de una tabla: la seña de piso con su cuadro, o la figura sola. */
const muestra = (cual: Figura, numero: number): Celda => ({
  alto: 56,
  dibujo: (x, y) => {
    if (cual !== 'piso') return figura(cual, numero, x + 34, y + 28);
    const cuadro: Punto[] = [[x + 62, y + 8], [x + 132, y + 8], [x + 132, y + 48], [x + 62, y + 48]];
    return [...sena([cuadro], numero), trazo(camino(cuadro, true), 'p18'), ...figura(cual, numero, x + 28, y + 28)];
  },
});

export const COLUMNAS_DE_CAPA = 6;

export function tablasDeAcabados(aca: AcabadosDeLamina, cantidades: boolean): Tabla[] {
  const figuras = (titulo: string, vacia: string, que: string, cual: Figura, filas: AcabadosDeLamina['pisos']): Tabla => ({
    titulo, vacia,
    columnas: [{ titulo: '', ancho: cual === 'piso' ? 170 : 90 }, { titulo: que, ancho: cual === 'piso' ? 620 : 700 }, { titulo: 'Dónde' }],
    // El número de cada capa no se separa de su nombre al partir el renglón.
    filas: filas.map((f) => [muestra(cual, f.numero), f.capas.map((c) => c.replace(/^(\d+) /, '$1\u00a0')).join(' · '), f.donde.join(', ')]),
  });
  const tablas = [
    figuras('Pisos', 'No hay acabados de piso en esta hoja.', 'Acabado', 'piso', aca.pisos),
    figuras('Muros', 'No hay acabados de muro en esta hoja.', 'Capas, en orden de aplicación', 'muro', aca.muros),
    figuras('Techos', 'No hay acabados de techo en esta hoja.', 'Acabado', 'techo', aca.techos),
  ];
  if (!cantidades || aca.filas.length === 0) return tablas;
  const m2 = (v: string | null | undefined) => (v == null ? '–' : fmtNum(v));
  const renglones: RenglonDeAcabados[] = [...aca.filas, aca.total];
  // Caben seis capas por tabla, con piso y techo en la primera; las demás siguen en otra.
  const grupos = Math.max(1, Math.ceil(aca.columnas.length / COLUMNAS_DE_CAPA));
  for (let g = 0; g < grupos; g += 1) {
    const desde = g * COLUMNAS_DE_CAPA;
    const nombres = aca.columnas.slice(desde, desde + COLUMNAS_DE_CAPA);
    const planos = g === 0 ? ['Piso', 'Techo'] : [];
    tablas.push({
      titulo: g === 0 ? 'Cantidades por espacio, m²' : 'Cantidades por espacio, m² (sigue)',
      vacia: '',
      columnas: [{ titulo: 'Espacio', ancho: 300 }, ...[...planos, ...nombres].map((titulo) => ({ titulo, derecha: true }))],
      filas: renglones.map((f) => [
        f.espacio,
        ...(g === 0 ? [m2(f.piso), m2(f.techo)] : []),
        ...nombres.map((_, i) => m2(f.capas?.[desde + i])),
      ]),
    });
  }
  return tablas;
}

export function laminaDeAcabados(e: EntradaDeLamina): ResultadoDeLamina {
  const aca = e.datos.acabados;
  const motivo = e.datos.motivo_sin_laminas ?? (aca ? aca.motivo : 'Los acabados todavía no están disponibles: falta actualizar el servidor');
  if (motivo || !aca) return { laminas: [], escala: null, motivo: motivo! };
  return componerConFondo(e, {
    tipo: 'ACA',
    titulo: 'Acabados',
    contenido: ['Pisos, muros y techos por cuarto', 'Capas de cada muro, en orden', ...(e.cantidades ? ['Cantidades por espacio'] : [])],
    capa: (l) => capaDeAcabados(aca, l),
    tablas: tablasDeAcabados(aca, e.cantidades),
    notas: aca.notas,
  });
}
