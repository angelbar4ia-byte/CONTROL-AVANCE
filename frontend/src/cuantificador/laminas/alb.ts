/** La lámina de albañilería (ALB): planta, tablas de muros, castillos, cadenas y vanos, corte del muro, secciones y notas. */

import type { LaminasRespuesta, PiezaDeLaTabla } from '@/api/generado/modelo';
import { fmtEntero, fmtNum } from '@/lib/formato';

import type { DatosDelDibujo } from '../dibujo/datos';
import type { VanoDeEscena } from '../dibujo/escena';
import { g, linea, rect, type Nodo } from '../dibujo/nodo';
import { materialDelMuro } from '../dibujo/tramas';
import type { VistaDelPlano } from '../vista';

import { comoCota } from './cotas';
import { altoDeNotas, dibujaNotas, dibujaTabla, medidasDeLaHoja, t, type Caja, type Tabla } from './hoja';
import { partir } from './letra';
import { claveDeLamina, type LaminaSinCajetin } from './lamina';
import { escalaQueCabe, unidadesPorMetroEn, type Papel } from './papel';
import { ALREDEDOR, dibujaPlanta, medirPlanta, type DatosDePlanta } from './planta';
import { dibujaCorte, dibujaSecciones, ESCALA_DE_SECCION, ESCALA_DEL_CORTE } from './secciones';

export interface EntradaDeLamina {
  readonly datos: LaminasRespuesta;
  readonly dibujo: DatosDelDibujo;
  readonly vanos: readonly VanoDeEscena[];
  readonly vista: VistaDelPlano;
  readonly papel: Papel;
  readonly escala: number | 'auto';
  readonly cantidades: boolean;
}

export type ResultadoDeLamina =
  | { readonly laminas: readonly LaminaSinCajetin[]; readonly escala: number; readonly motivo?: undefined }
  | { readonly laminas: readonly []; readonly escala: null; readonly motivo: string };

/** El rótulo de la planta: lo que mide, para que quepa en una esquina libre (sin globos ni cotas). */
const ROTULO = { ancho: 230, alto: 200 } as const;
const SIN = 'Sin capturar';

const metros = (v: string | null | undefined): string => (v == null ? SIN : `${comoCota(Number(v))} m`);

/** La planta que se dibuja: los muros de la hoja, sus vanos con la clave de la tabla, castillos, cuartos y ejes. */
export function plantaDe(e: EntradaDeLamina): DatosDePlanta {
  const muros = new Set(e.datos.trazos_de_muro ?? []);
  const clavesDeVano = new Map((e.datos.vanos ?? []).flatMap((v) => v.vano_ids.map((id) => [id, v.clave] as const)));
  return {
    dibujo: { ...e.dibujo, muros: e.dibujo.muros.filter((m) => muros.has(m.id)) },
    vanos: e.vanos.filter((v) => clavesDeVano.has(v.id)).map((v) => ({ ...v, clave: clavesDeVano.get(v.id)! })),
    castillos: e.datos.castillos ?? [],
    cuartos: e.datos.cuartos ?? [],
    ejes: e.datos.ejes ?? [],
    marcas: new Map((e.datos.muros ?? []).flatMap((m) => m.trazo_ids.map((id) => [id, m.clave] as const))),
    castilloSinClave: e.datos.castillo_sin_clave ?? null,
    vista: e.vista,
    metrosPorUnidad: e.datos.m_por_unidad ?? 1,
  };
}

function cantidadDe(p: PiezaDeLaTabla): string {
  // Las piezas van sin decimales; solo una estimación fraccionaria los conserva, para no decir otra cantidad que el Cuantificador.
  const piezas = p.piezas == null ? null : Number.isInteger(Number(p.piezas)) ? fmtEntero(Number(p.piezas)) : fmtNum(p.piezas);
  const valor = piezas != null ? `${piezas} pzas` : p.metros != null ? `${fmtNum(p.metros)} m` : SIN;
  return p.estimado ? `${valor} (estimado)` : valor;
}

export function tablasDeAlbanileria(datos: LaminasRespuesta, cantidades: boolean): Tabla[] {
  const quitar = <T,>(todas: readonly T[], sobran: readonly number[]): T[] => (cantidades ? [...todas] : todas.filter((_, i) => !sobran.includes(i)));
  const tabla = (titulo: string, vacia: string, columnas: Tabla['columnas'], filas: Tabla['filas'], cuentas: readonly number[]): Tabla => ({
    titulo, vacia, columnas: quitar(columnas, cuentas), filas: filas.map((f) => quitar(f, cuentas)),
  });
  return [
    tabla(
      'Muros', 'No hay muros trazados en esta hoja.',
      [{ titulo: 'Clave', ancho: 90 }, { titulo: '', ancho: 80 }, { titulo: 'Muro' }, { titulo: 'Grosor', ancho: 150, derecha: true }, { titulo: 'Altura', ancho: 150, derecha: true }, { titulo: 'Cantidad', ancho: 180, derecha: true }],
      (datos.muros ?? []).map((m) => [m.clave, { muestra: materialDelMuro(m.material) }, m.artefacto, metros(m.grosor_m), metros(m.altura_m), m.m2 == null ? SIN : `${fmtNum(m.m2)} m²`]),
      [5],
    ),
    tabla(
      'Castillos y cadenas', 'No hay castillos ni cadenas en esta hoja.',
      [{ titulo: 'Clave', ancho: 130 }, { titulo: '', ancho: 60 }, { titulo: 'Sección y armado' }, { titulo: 'Dónde va', ancho: 300 }, { titulo: 'Cantidad', ancho: 230, derecha: true }],
      (datos.piezas ?? []).map((p) => {
        const seccion = [p.elemento.seccion, p.elemento.armado].filter(Boolean).join(', ') || SIN;
        const altura = p.clase === 'cadena' && p.z_m != null && Number(p.z_m) > 0 ? [`a ${Number(p.z_m).toFixed(2)} m`] : [];
        const donde = [...p.donde, ...altura].join(', ') || SIN;
        return [p.clave, p.clase === 'castillo' ? { muestra: 'castillo' as const } : '', seccion, donde, cantidadDe(p)];
      }),
      [4],
    ),
    tabla(
      'Vanos', 'No hay vanos en esta hoja.',
      [{ titulo: 'Clave', ancho: 170 }, { titulo: 'Qué es' }, { titulo: 'Ancho', ancho: 130, derecha: true }, { titulo: 'Alto', ancho: 130, derecha: true }, { titulo: 'Antepecho', ancho: 160, derecha: true }, { titulo: 'Piezas', ancho: 120, derecha: true }],
      (datos.vanos ?? []).map((v) => [v.clave, v.que_es, Number(v.ancho_m).toFixed(2), Number(v.alto_m).toFixed(2), Number(v.antepecho_m) > 0 ? Number(v.antepecho_m).toFixed(2) : '–', String(v.piezas)]),
      [5],
    ),
  ];
}

function notasDe(datos: LaminasRespuesta, sinDibujar: readonly string[]): string[] {
  const sin = [...new Set([...(datos.sin_capturar ?? []), ...sinDibujar])];
  return [
    'Las cotas mandan sobre el dibujo. No midas con escalímetro.',
    ...(datos.castillo_sin_clave ? [`Los castillos sin clave son ${datos.castillo_sin_clave}.`] : []),
    'Cotas en metros, de eje a eje y de eje a vano.' + ((datos.cuartos ?? []).length ? ' Las medidas de los cuartos son a paño de muro sin acabado.' : ''),
    ...(datos.ejes_propuestos ? ['Ejes propuestos: revísalos antes de usar la lámina.'] : []),
    ...(datos.avisos ?? []),
    ...(sin.length ? [`Sin capturar: ${sin.join(', ')}.`] : []),
    'Revisa en obra antes de construir y avisa a Control de obra si algo no coincide.',
  ];
}

/** El título de la planta y su escala gráfica; `(x, y)` es la esquina de arriba a la izquierda. */
function rotulo(x: number, y: number, datos: LaminasRespuesta, escala: number): Nodo[] {
  const k = unidadesPorMetroEn(escala);
  const largo = [2, 1, 0.5, 0.2].find((m) => m * k <= ROTULO.ancho) ?? 0.2;
  const nivel = datos.cajetin.nivel?.split(' · ')[0] ?? '';
  const nombre = /^planta\b/i.test(nivel) ? nivel : `Planta ${nivel}`;
  const s: Nodo[] = [];
  let yy = y;
  for (const r of partir(nombre.trim().toUpperCase(), 30, ROTULO.ancho, 600).slice(0, 2)) {
    yy += 34;
    s.push(t(x, yy, r, 30, { peso: 600 }));
  }
  yy += 30;
  s.push(t(x, yy, `Escala 1:${escala}`, 22));
  s.push(rect(x, yy + 14, (largo * k) / 2, 10, 'lleno'), rect(x, yy + 14, largo * k, 10, 'p18'));
  s.push(t(x, yy + 48, '0', 20), t(x + largo * k, yy + 48, `${largo} m`, 20, { ancla: 'end' }));
  if (datos.ejes_propuestos) {
    s.push(t(x, yy + 76, 'Ejes propuestos', 22, { peso: 600 }));
  }
  return s;
}

/** Los bloques de abajo de las tablas (corte, secciones y notas) dentro de la caja; `null`: no caben. */
function detalles(e: EntradaDeLamina, caja: Caja): { nodos: Nodo[] } | null {
  const corte = e.datos.corte;
  const nodos: Nodo[] = [linea(caja.x, caja.y, caja.x + caja.ancho, caja.y, 'p25')];
  const anchoDelCorte = corte ? Math.min(620, caja.ancho * 0.45) : 0;
  const sinDibujar: string[] = [];
  if (corte) {
    const k = unidadesPorMetroEn(ESCALA_DEL_CORTE);
    const altoDelCorte = 40 + (Number(corte.losa_m ?? 0.1) + Number(corte.altura_m)) * k + 150;
    if (altoDelCorte > caja.alto) return null;
    const d = dibujaCorte(corte, { x: caja.x, y: caja.y + 10, ancho: anchoDelCorte, alto: caja.alto });
    nodos.push(...d.nodos);
    sinDibujar.push(...d.sinDibujar);
    const py = caja.y + altoDelCorte - 40;
    nodos.push(t(caja.x + 20, py, `CORTE DEL MURO ${corte.muro}`, 27, { peso: 600 }), t(caja.x + 20, py + 32, `Escala 1:${ESCALA_DEL_CORTE}`, 22));
  }
  const x = caja.x + anchoDelCorte + (corte ? 40 : 0);
  const ancho = caja.x + caja.ancho - x;
  const elementos = [...new Map((e.datos.piezas ?? []).map((p) => [p.clave, p.elemento])).values()];
  let y = caja.y + 40;
  if (elementos.length) {
    nodos.push(t(x, y + 20, 'Secciones', 30, { peso: 600 }), t(x + 170, y + 20, `Escala 1:${ESCALA_DE_SECCION}`, 22));
    const d = dibujaSecciones(elementos, { x, y: y + 30, ancho, alto: caja.alto - 70 });
    nodos.push(...d.nodos);
    sinDibujar.push(...d.sinDibujar);
    y = d.yFin + 40;
  }
  const notas = notasDe(e.datos, sinDibujar);
  if (y + altoDeNotas(notas, ancho) > caja.y + caja.alto) return null;
  nodos.push(...dibujaNotas(notas, x, y, ancho).nodos);
  return { nodos };
}

export function laminaDeAlbanileria(e: EntradaDeLamina): ResultadoDeLamina {
  if (e.datos.motivo_sin_laminas) return { laminas: [], escala: null, motivo: e.datos.motivo_sin_laminas };
  const planta = plantaDe(e);
  if (planta.dibujo.muros.length === 0) return { laminas: [], escala: null, motivo: 'No hay muros trazados en esta hoja' };
  const { dibujo: area } = medidasDeLaHoja(e.papel);
  const columna = e.papel === 'doble_carta' ? 1470 : 2000;
  const zona: Caja = { x: area.x, y: area.y, ancho: area.ancho - columna, alto: area.alto };
  const { caja } = medirPlanta(planta);
  const [ancho, alto] = [caja.x2 - caja.x1, caja.y2 - caja.y1];
  const libre = { ancho: zona.ancho - ALREDEDOR.antes - ALREDEDOR.despues, alto: zona.alto - ALREDEDOR.antes - ALREDEDOR.abajo };
  const automatica = escalaQueCabe(ancho, alto, libre.ancho, libre.alto);
  const escala = e.escala === 'auto' ? automatica : e.escala;
  const nombreDelPapel = e.papel === 'doble_carta' ? 'doble carta' : '90 × 60 cm';
  if (escala === null || automatica === null || escala < automatica) {
    return { laminas: [], escala: null, motivo: escala === null ? `La planta no cabe en ${nombreDelPapel}` : `A 1:${escala} no cabe en ${nombreDelPapel}` };
  }
  const k = unidadesPorMetroEn(escala);
  const origen: [number, number] = [
    zona.x + ALREDEDOR.antes + Math.max(0, (libre.ancho - ancho * k) / 2),
    zona.y + ALREDEDOR.antes + Math.max(0, (libre.alto - alto * k) / 2),
  ];
  const primera: Nodo[] = [g({ className: 'planta' }, dibujaPlanta(planta, escala, origen)), ...rotulo(zona.x + 16, zona.y + 6, e.datos, escala)];

  // La columna de la derecha: tablas y, si caben debajo, los detalles. Lo que no cabe sigue en otra hoja.
  const x = zona.x + zona.ancho + 20;
  const util = columna - 60;
  const fondo = area.y + area.alto - 20;
  let y = area.y + 20;
  const pendientes: Tabla[] = [];
  for (const tabla of tablasDeAlbanileria(e.datos, e.cantidades)) {
    if (pendientes.length) {
      pendientes.push(tabla);
      continue;
    }
    const d = dibujaTabla(tabla, x, y, util, fondo);
    primera.push(...d.nodos);
    y = d.yFin + 30;
    if (d.resto) pendientes.push(d.resto);
  }
  const abajo = pendientes.length ? null : detalles(e, { x, y, ancho: util, alto: fondo - y });
  if (abajo) primera.push(...abajo.nodos);

  const hojas: Nodo[][] = [primera];
  let faltanDetalles = !abajo;
  while (pendientes.length || faltanDetalles) {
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
      const d = dibujaTabla(pendientes[0]!, cx, cy, mitad, fondo);
      nodos.push(...d.nodos);
      cy = d.yFin + 30;
      if (!d.resto) pendientes.shift();
      else {
        pendientes[0] = d.resto;
        if (!otraColumna()) break;
      }
    }
    if (!pendientes.length && faltanDetalles) {
      const d = detalles(e, { x: cx, y: cy, ancho: mitad, alto: fondo - cy }) ?? (otraColumna() ? detalles(e, { x: cx, y: cy, ancho: mitad, alto: fondo - cy }) : null);
      if (d) {
        nodos.push(...d.nodos);
        faltanDetalles = false;
      } else if (nodos.length === 0) {
        // Ni en una hoja vacía caben (un muro altísimo): van las notas solas.
        nodos.push(...dibujaNotas(notasDe(e.datos, ['corte del muro']), area.x + 40, area.y + 20, mitad).nodos);
        faltanDetalles = false;
      }
    }
    hojas.push(nodos);
  }

  const clave = claveDeLamina('ALB', e.datos);
  return {
    escala,
    laminas: hojas.map((nodos, i) => ({
      tipo: 'ALB' as const,
      clave,
      titulo: i === 0 ? 'Albañilería' : 'Albañilería (sigue)',
      contenido: ['Muros, castillos y cadenas', 'Vanos con su clave', 'Ejes y cotas', 'Corte del muro y secciones'],
      escala: `1:${escala}`,
      nodos,
    })),
  };
}
