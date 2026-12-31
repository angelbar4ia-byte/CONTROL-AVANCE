/**
 * La lámina de puertas, ventanas y canceles (VAN): cada tipo de frente dibujado a escala con `laminaVano` (el mismo de la pantalla), una planta chica
 * con dónde va cada uno y la lista de piezas. Cuántos, cuánta área y entre qué cuartos quedan lo dice el servidor.
 */

import type { LaminasRespuesta, VanoDeLaTabla } from '@/api/generado/modelo';
import { fmtNum } from '@/lib/formato';

import { marcoDelVano } from '../dibujo/datos';
import type { VanoDeEscena } from '../dibujo/escena';
import { laminaVano, llevaLamina, renglonesDeLamina, type ClaveDeRenglon } from '../dibujo/lamina';
import { camino, g, linea, n, trazo, type Nodo, type Punto } from '../dibujo/nodo';
import { TIPOS_DE_VANO, type TipoDeVano } from '../vanos';

import { plantaDe, type EntradaDeLamina, type ResultadoDeLamina } from './alb';
import { altoDeNotas, dibujaNotas, dibujaTabla, medidasDeLaHoja, t, type Caja, type Tabla } from './hoja';
import { anchoDe, partir } from './letra';
import { ocupacion } from './lugares';
import { claveDeLamina } from './lamina';
import { escalaQueCabe, unidadesPorMetroEn } from './papel';
import { medirPlanta } from './planta';

/** Sin escala pedida: la de dibujo más grande en que todo cabe en una hoja; si en ninguna, a 1:50 y sigue en otra. */
const ESCALAS_DE_FRENTE = [25, 50, 75, 100] as const;
const SI_NO_CABE_EN_UNA = 50;
const COMO_ABRE: Record<string, string> = { una_hoja: 'Una hoja', dos_hojas: 'Dos hojas', corrediza: 'Corrediza', proyeccion: 'De proyección', fija: 'Fijo' };
const SIN_HOJA = new Set(['arco', 'paso']);
/** Lo mínimo que se le da a la planta chica y a la lista para empezar en una hoja. */
const ALTO_DE_ABAJO = 700;

export const comoSeDiceQueAbre = (v: Pick<VanoDeLaTabla, 'tipo' | 'como_abre'>): string =>
  SIN_HOJA.has(v.tipo) ? 'Sin hoja' : v.como_abre ? (COMO_ABRE[v.como_abre] ?? 'Sin capturar') : 'Sin capturar';

/** Los nodos de la vista de pantalla traen atributos de React y texto de panel: aquí quedan como SVG y con letra de al menos 2.6 mm (13 px al doble). */
function deImprenta(nodo: Nodo): Nodo {
  if (nodo.e === 'text') {
    const { textAnchor, className: _clase, x, y, ...resto } = nodo.a;
    return { e: 'text', a: { ...resto, x: x!, y: Number(y) + 4.5, 'font-size': 13, ...(textAnchor ? { 'text-anchor': textAnchor } : {}) }, texto: nodo.texto };
  }
  return nodo.h ? { ...nodo, h: nodo.h.map(deImprenta) } : nodo;
}

interface Frente {
  readonly ancho: number;
  /** Lo que sube desde el piso. */
  readonly alto: number;
  /** Se dibuja con la línea del piso en `(centro, piso)`. */
  readonly nodos: (centro: number, piso: number) => Nodo[];
}

/** Bajo el piso: la clave, qué es y cómo abre. */
const BAJO_EL_PISO = 160;
const ANCHO_DE_ROTULO = 420;

function frenteDe(e: EntradaDeLamina, v: VanoDeLaTabla, escala: number): Frente {
  const puestos = e.vanos.filter((x) => v.vano_ids.includes(x.id));
  // Cuál va de frente y de qué lado queda la calle lo dice el servidor (no el artefacto).
  const uno: VanoDeEscena | undefined = puestos.find((x) => x.id === v.vano_de_frente) ?? puestos[0];
  const cara = (lado: 'izquierda' | 'derecha') => (v.exterior ? (v.exterior === lado ? 'fachada' : 'interior') : null);
  const colocado = (e.colocados ?? []).find((c) => c.vano_id === uno?.id) ?? null;
  const cantidades = renglonesDeLamina(colocado?.medidas ?? []);
  const lleva = (clave: ClaveDeRenglon) => cantidades.some((r) => r.clave === clave && r.cantidad !== null);
  const antepecho = Number(v.antepecho_m);
  const rotulos = (centro: number, piso: number): Nodo[] => {
    const ancho = anchoDe(v.clave, 24, 600) + 30;
    const abre = [comoSeDiceQueAbre(v), ...(e.cantidades ? [`${v.piezas} ${v.piezas === 1 ? 'pieza' : 'piezas'}`] : [])].join(' · ');
    return [
      { e: 'rect', a: { x: n(centro - ancho / 2), y: n(piso + 22), width: n(ancho), height: 38, rx: 19, className: 'p18 papel' } },
      t(centro, piso + 50, v.clave, 24, { ancla: 'middle', peso: 600 }),
      t(centro, piso + 96, partir(v.que_es, 25, ANCHO_DE_ROTULO - 20, 600)[0] ?? '', 25, { ancla: 'middle', peso: 600 }),
      t(centro, piso + 128, abre, 22, { ancla: 'middle' }),
    ];
  };
  const minimo = Math.max(ANCHO_DE_ROTULO, anchoDe(v.clave, 24, 600) + 80);
  if (!llevaLamina(v.tipo)) {
    return { ancho: minimo, alto: 80, nodos: (centro, piso) => [t(centro, piso - 30, 'Sin vista de frente', 22, { ancla: 'middle', clase: 'gris-t' }), ...rotulos(centro, piso)] };
  }
  // El grupo va al doble, así que `laminaVano` recibe la mitad de la escala.
  const lamina = laminaVano(
    {
      tipo: v.tipo, ancho: Number(v.ancho_m), alto: Number(v.alto_m), antepecho,
      llegaAlPiso: antepecho === 0 && (TIPOS_DE_VANO[v.tipo as TipoDeVano]?.llegaAlPiso ?? false),
      comoAbre: uno?.comoAbre ?? null, bisagra: uno?.bisagra ?? 1, ladoHoja: uno?.ladoHoja ?? 1, apertura: uno?.aperturaGrados ?? 90,
      grosor: uno?.grosorPlano ?? 0.15, material: null,
      caraIzquierda: cara('izquierda'), caraDerecha: cara('derecha'), espejo: e.vista.volteoH !== e.vista.volteoV,
      marco: colocado ? marcoDelVano(colocado).marco : [], boquilla: lleva('boquilla'), sellado: lleva('sellado'),
    },
    'van',
    { k: unidadesPorMetroEn(escala) / 2, soloFrente: true },
  );
  const { x1, x2, y1, piso: suelo } = lamina.frente;
  // A la izquierda van las dos cotas verticales y arriba la del ancho.
  const izquierda = 70;
  const ancho = (x2 - x1 + izquierda + 20) * 2;
  return {
    ancho: Math.max(minimo, ancho),
    alto: (suelo - y1 + 30) * 2,
    nodos: (centro, piso) => [
      g({ className: 'frente', transform: `translate(${n(centro - (x1 + x2 - izquierda + 20))} ${n(piso - suelo * 2)}) scale(2)` }, lamina.nodos.map(deImprenta)),
      ...rotulos(centro, piso),
    ],
  };
}

/** La planta chica: los muros en gris, cada vano en su lugar y su clave. */
function plantaChica(e: EntradaDeLamina, caja: Caja): Nodo[] {
  const planta = { ...plantaDe(e), ejes: [] };
  const p = medirPlanta(planta);
  const [ancho, alto] = [p.caja.x2 - p.caja.x1, p.caja.y2 - p.caja.y1];
  const margen = 60;
  const escala = escalaQueCabe(ancho, alto, caja.ancho - 2 * margen, caja.alto - 90 - 2 * margen);
  const s: Nodo[] = [t(caja.x, caja.y + 30, 'DÓNDE VA CADA UNO', 27, { peso: 600 })];
  if (escala === null) return [...s, t(caja.x, caja.y + 70, 'La planta no cabe aquí.', 22)];
  s.push(t(caja.x, caja.y + 62, `Escala 1:${escala}`, 22));
  const k = unidadesPorMetroEn(escala);
  const X = (m: number) => caja.x + margen + (m - p.caja.x1) * k;
  const Y = (m: number) => caja.y + 90 + margen + (m - p.caja.y1) * k;
  const sitio = ocupacion();
  for (const m of p.muros) s.push(trazo(camino(m.anillo.map((a) => p.ver(a)).map(([x, y]): Punto => [X(x), Y(y)]), true), 'muro-chico'));
  const vanos = planta.vanos.map((v) => {
    const r = (v.angulo * Math.PI) / 180;
    const medio = v.anchoPlano / 2;
    const [a, b] = [-1, 1].map((q) => p.ver([v.x + q * medio * Math.cos(r), v.y + q * medio * Math.sin(r)])) as [Punto, Punto];
    const [ax, ay, bx, by] = [X(a[0]), Y(a[1]), X(b[0]), Y(b[1])];
    const largo = Math.hypot(bx - ax, by - ay) || 1;
    const normal: Punto = [-(by - ay) / largo, (bx - ax) / largo];
    const h = Math.max(((v.grosorPlano ?? 0) * planta.metrosPorUnidad * k) / 2, 5);
    const esquina = (x: number, y: number, q: number): Punto => [x + normal[0] * h * q, y + normal[1] * h * q];
    s.push(trazo(camino([esquina(ax, ay, 1), esquina(bx, by, 1), esquina(bx, by, -1), esquina(ax, ay, -1)], true), 'p25 papel'));
    sitio.ocupar({ x1: Math.min(ax, bx) - h, y1: Math.min(ay, by) - h, x2: Math.max(ax, bx) + h, y2: Math.max(ay, by) + h });
    return { v, centro: [(ax + bx) / 2, (ay + by) / 2] as Punto, normal, h };
  });
  for (const { v, centro, normal, h } of vanos) {
    const w = anchoDe(v.clave, 20, 600) + 18;
    const lejos = [1, -1, 2, -2, 3, -3].map((q): Punto => {
      const d = h + 22 + (Math.abs(q) - 1) * 34 + (Math.abs(normal[0]) * w) / 2;
      return [centro[0] + normal[0] * d * Math.sign(q), centro[1] + normal[1] * d * Math.sign(q)];
    });
    const cajaDe = ([x, y]: Punto) => ({ x1: x - w / 2, x2: x + w / 2, y1: y - 14, y2: y + 14 });
    const [x, y] = lejos.find((l) => sitio.libre(cajaDe(l))) ?? lejos[0]!;
    sitio.ocupar(cajaDe([x, y]));
    s.push({ e: 'rect', a: { x: n(x - w / 2), y: n(y - 14), width: n(w), height: 28, rx: 14, className: 'p18 papel' } }, t(x, y + 7, v.clave, 20, { ancla: 'middle', peso: 600 }));
  }
  return s;
}

export function listaDePiezas(datos: LaminasRespuesta, cantidades: boolean): Tabla {
  const columnas: Tabla['columnas'] = [
    { titulo: 'Clave', ancho: 170 }, { titulo: 'Qué es' }, { titulo: 'Ancho', ancho: 110, derecha: true }, { titulo: 'Alto', ancho: 110, derecha: true },
    { titulo: 'Antepecho', ancho: 150, derecha: true }, { titulo: 'Cómo abre', ancho: 210 }, { titulo: 'Dónde va' },
    { titulo: 'Piezas', ancho: 100, derecha: true }, { titulo: 'Área total', ancho: 150, derecha: true },
  ];
  const filas = (datos.vanos ?? []).map((v) => [
    v.clave, v.que_es, Number(v.ancho_m).toFixed(2), Number(v.alto_m).toFixed(2), Number(v.antepecho_m) > 0 ? Number(v.antepecho_m).toFixed(2) : '–',
    comoSeDiceQueAbre(v), v.donde?.length ? v.donde.join('; ') : 'Sin capturar', String(v.piezas), `${fmtNum(v.area_m2 ?? '0')} m²`,
  ]);
  const quitar = <T,>(todas: readonly T[]): T[] => (cantidades ? [...todas] : todas.slice(0, -2));
  return { titulo: 'Lista de piezas', vacia: 'No hay vanos en esta hoja.', columnas: quitar(columnas), filas: filas.map((f) => quitar(f)) };
}

/** Las notas explican solo las señas que la lámina trae. */
function notasDeLasSenas(vanos: readonly VanoDeLaTabla[]): string[] {
  const deFrente = vanos.filter((v) => llevaLamina(v.tipo) && !SIN_HOJA.has(v.tipo) && v.tipo !== 'cancel_bano');
  const abre = new Set(deFrente.map((v) => (v.tipo === 'cancel_acceso' ? 'corrediza' : v.como_abre)));
  return [
    ...(['una_hoja', 'dos_hojas', 'proyeccion'].some((c) => abre.has(c)) ? ['Las líneas punteadas apuntan a las bisagras.'] : []),
    ...(abre.has('fija') ? ['F: cristal fijo.'] : []),
    ...(abre.has('corrediza') ? ['Las flechas dicen que la hoja corre; cuántas hojas lleva se confirma con el fabricante.'] : []),
  ];
}

function notasDe(datos: LaminasRespuesta): string[] {
  const vanos = datos.vanos ?? [];
  const sinAbrir = vanos.filter((v) => comoSeDiceQueAbre(v) === 'Sin capturar').map((v) => v.clave);
  // Con mano y sin cuartos a los lados no se sabe desde dónde se está viendo.
  const sinCuartos = vanos
    .filter((v) => (v.como_abre === 'una_hoja' || (v.tipo === 'puerta' && v.como_abre === 'corrediza')) && !v.donde?.length)
    .map((v) => v.clave);
  return [
    'Medidas del vano en metros. Toma la medida en obra antes de fabricar.',
    ...notasDeLasSenas(vanos),
    ...(vanos.some((v) => v.tipo === 'puerta')
      ? [`El lado de las bisagras y hacia dónde abre cada puerta se ven en la planta de ${claveDeLamina('ALB', datos)}.`]
      : []),
    ...(sinCuartos.length ? [`Sin cuartos cerrados junto a ${[...new Set(sinCuartos)].join(', ')}: su vista puede ser desde adentro.`] : []),
    ...(datos.avisos ?? []),
    ...(sinAbrir.length ? [`Sin capturar: cómo abre de ${[...new Set(sinAbrir)].join(', ')}.`] : []),
    'Revisa en obra antes de construir y avisa a Control de obra si algo no coincide.',
  ];
}

export function laminaDeVanos(e: EntradaDeLamina): ResultadoDeLamina {
  if (e.escala !== 'auto') return aEscala(e, e.escala);
  const probadas = ESCALAS_DE_FRENTE.map((escala) => ({ escala, r: aEscala(e, escala) }));
  const enUna = probadas.find((x) => x.r.laminas.length === 1);
  const deSiempre = probadas.find((x) => x.escala >= SI_NO_CABE_EN_UNA && x.r.laminas.length > 0);
  return (enUna ?? deSiempre ?? probadas.at(-1)!).r;
}

function aEscala(e: EntradaDeLamina, escala: number): ResultadoDeLamina {
  if (e.datos.motivo_sin_laminas) return { laminas: [], escala: null, motivo: e.datos.motivo_sin_laminas };
  const vanos = e.datos.vanos ?? [];
  if (vanos.length === 0) return { laminas: [], escala: null, motivo: 'No hay puertas ni ventanas en esta hoja' };
  const { dibujo: area } = medidasDeLaHoja(e.papel);
  const fondo = area.y + area.alto - 20;
  const izquierda = area.x + 40;
  const util = area.ancho - 80;
  const frentes = vanos.map((v) => frenteDe(e, v, escala));
  const nombreDelPapel = e.papel === 'doble_carta' ? 'doble carta' : '90 × 60 cm';
  if (frentes.some((f) => f.ancho > util || f.alto + BAJO_EL_PISO + 90 > area.alto)) {
    return { laminas: [], escala: null, motivo: `A 1:${escala} no caben las vistas de frente en ${nombreDelPapel}` };
  }

  // Los renglones de vistas: los que caben a lo ancho comparten la línea del piso.
  const renglones: Frente[][] = [];
  let usado = Infinity;
  for (const f of frentes) {
    if (usado + f.ancho > util) {
      renglones.push([]);
      usado = 0;
    }
    renglones.at(-1)!.push(f);
    usado += f.ancho;
  }

  const hojas: Nodo[][] = [];
  let nodos: Nodo[] = [];
  let y = 0;
  // Solo se promete «desde afuera» si alguna pieza dibujada sabe de qué lado queda la calle.
  const desdeAfuera = vanos.some((v) => llevaLamina(v.tipo) && v.exterior) ? '; los de fachada, vistos desde afuera' : '';
  // `conVistas`: una hoja que solo lleva la lista no dice desde dónde se ve ni a qué escala.
  const hojaNueva = (conVistas = false) => {
    const titulo = 'PUERTAS, VENTANAS Y CANCELES';
    nodos = [
      t(izquierda, area.y + 50, titulo, 32, { peso: 600 }),
      ...(conVistas ? [t(izquierda + anchoDe(titulo, 32, 600) + 28, area.y + 50, `De frente${desdeAfuera}. Escala 1:${escala}`, 23)] : []),
    ];
    hojas.push(nodos);
    y = area.y + 80;
  };
  hojaNueva(true);
  for (const renglon of renglones) {
    const alto = Math.max(...renglon.map((f) => f.alto));
    if (y + alto + BAJO_EL_PISO > fondo) hojaNueva(true);
    const piso = y + alto;
    // Las celdas se reparten el ancho sin separarse más de lo que ocupan.
    const celda = Math.min(util / renglon.length, Math.max(...renglon.map((f) => f.ancho)) * 1.25);
    let x = izquierda;
    for (const f of renglon) {
      const suya = Math.max(f.ancho, Math.min(celda, util - (renglon.reduce((s, o) => s + o.ancho, 0) - f.ancho)));
      const ancho = renglon.reduce((s, o) => s + Math.max(o.ancho, celda), 0) <= util ? suya : f.ancho;
      nodos.push(...f.nodos(x + ancho / 2, piso));
      x += ancho;
    }
    y = piso + BAJO_EL_PISO;
  }

  // Debajo: la planta chica a la izquierda y la lista con sus notas a la derecha.
  if (y + ALTO_DE_ABAJO > fondo) hojaNueva();
  nodos.push(linea(izquierda, y + 10, izquierda + util, y + 10, 'p25'));
  y += 40;
  const anchoDePlanta = Math.round(util * 0.27);
  nodos.push(g({ className: 'planta-chica' }, plantaChica(e, { x: izquierda, y, ancho: anchoDePlanta, alto: fondo - y })));
  const x = izquierda + anchoDePlanta + 40;
  const ancho = util - anchoDePlanta - 40;
  let resto: Tabla | null = listaDePiezas(e.datos, e.cantidades);
  let [cx, cw] = [x, ancho];
  while (resto) {
    const d = dibujaTabla(resto, cx, y, cw, fondo);
    nodos.push(...d.nodos);
    if (d.resto) {
      resto = d.resto;
      hojaNueva();
      [cx, cw] = [izquierda, util];
    } else {
      resto = null;
      y = d.yFin + 30;
    }
  }
  const notas = notasDe(e.datos);
  if (y + altoDeNotas(notas, cw) > fondo) {
    hojaNueva();
    [cx, cw] = [izquierda, util];
  }
  nodos.push(...dibujaNotas(notas, cx, y, cw).nodos);

  const clave = claveDeLamina('VAN', e.datos);
  return {
    escala,
    laminas: hojas.map((h, i) => ({
      tipo: 'VAN' as const,
      clave,
      titulo: i === 0 ? 'Puertas, ventanas y canceles' : 'Puertas y ventanas (sigue)',
      contenido: ['Cada tipo de frente', 'Cómo abre', 'Dónde va cada uno', 'Lista de piezas'],
      escala: `1:${escala}`,
      nodos: h,
    })),
  };
}
