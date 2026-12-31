/**
 * El corte del muro (1:25) y las secciones de castillos y cadenas (1:10), con lo que el artefacto dice. Lo que no dice no se dibuja: se anota.
 */

import type { CorteDelMuro, ElementoDeLaTabla } from '@/api/generado/modelo';

import { camino, circulo, linea, rect, trazo, type Nodo, type Punto } from '../dibujo/nodo';
import { materialDelMuro } from '../dibujo/tramas';

import { achurado } from './achurado';
import { comoCota } from './cotas';
import { t, type Caja } from './hoja';
import { partir } from './letra';
import { unidadesPorMetroEn } from './papel';

export const ESCALA_DEL_CORTE = 25;
export const ESCALA_DE_SECCION = 10;

/** El concreto: achurado ralo con su contorno. */
function concreto(x: number, y: number, ancho: number, alto: number): Nodo[] {
  const anillo: Punto[] = [[x, y], [x + ancho, y], [x + ancho, y + alto], [x, y + alto]];
  return [trazo(camino(anillo, true), 'suave'), ...achurado(anillo, 'concreto'), trazo(camino(anillo, true), 'p35')];
}

function cotaVertical(x: number, y1: number, y2: number, texto: string): Nodo[] {
  const s: Nodo[] = [linea(x, y1, x, y2, 'fino')];
  for (const y of [y1, y2]) s.push(trazo(camino([[x - 8, y + 8], [x + 8, y - 8]]), 'p25'), linea(x - 10, y, x + 10, y, 'tenue'));
  s.push(t(x - 8, (y1 + y2) / 2, texto, 21, { ancla: 'middle', gira: -90 }));
  return s;
}

/** A qué altura (metros sobre el piso, de abajo de la cadena) va cada cadena del corte; `null`: no se sabe. */
export function baseDeLaCadena(c: CorteDelMuro['cadenas'][number], alturaM: number): number | null {
  const alto = c.alto_m == null ? null : Number(c.alto_m);
  if (alto === null) return null;
  const z = c.z_m == null ? 0 : Number(c.z_m);
  if (c.posicion === 'desplante') return 0;
  if ((c.posicion === 'cerramiento' || c.posicion === 'remate') && z <= 0) return Math.max(alturaM - alto, 0);
  return z > 0 ? z : null;
}

export function dibujaCorte(corte: CorteDelMuro, caja: Caja): { nodos: Nodo[]; sinDibujar: string[] } {
  const k = unidadesPorMetroEn(ESCALA_DEL_CORTE);
  const altura = Number(corte.altura_m);
  const grosor = Number(corte.grosor_m);
  const losa = corte.losa_m == null ? null : Number(corte.losa_m);
  const x0 = caja.x + 150;
  const piso = caja.y + 40 + (losa ?? 0.1) * k + altura * k;
  const X = (m: number) => x0 + m * k;
  const Y = (m: number) => piso - m * k;
  const ancho = grosor * k;
  const material = materialDelMuro(corte.material);
  const muro: Punto[] = [[X(0), Y(altura)], [X(grosor), Y(altura)], [X(grosor), Y(0)], [X(0), Y(0)]];
  const s: Nodo[] = [...(material ? achurado(muro, material) : []), trazo(camino(muro, true), 'p35')];
  const sinDibujar: string[] = [];
  const notas: { m: number; desde: number; texto: string }[] = [{ m: altura * 0.55, desde: grosor / 2, texto: `Muro ${corte.muro}: ${corte.artefacto}` }];

  // El piso terminado: su línea, y debajo nada (la cimentación no es de este artefacto).
  s.push(linea(X(-0.3), Y(0), X(grosor + 0.3), Y(0), 'p35'), trazo(camino([[X(grosor + 0.2), Y(0)], [X(grosor + 0.2) - 9, Y(0) - 15], [X(grosor + 0.2) + 9, Y(0) - 15]], true), 'lleno'));
  s.push(t(X(grosor + 0.2) + 16, Y(0) - 8, 'N.P.T. ±0.00', 21));
  if (losa !== null) {
    s.push(...concreto(X(-0.2), Y(altura + losa), (grosor + 0.4) * k, losa * k));
    notas.push({ m: altura + losa / 2, desde: grosor + 0.2, texto: `Losa de ${Math.round(losa * 100)} cm` });
  } else sinDibujar.push('espesor de la losa');

  const cotas = new Set<number>([0, altura]);
  for (const c of corte.cadenas) {
    const base = baseDeLaCadena(c, altura);
    if (base === null || c.ancho_m == null) {
      sinDibujar.push(`altura o sección de ${c.clave}`);
      continue;
    }
    const alto = Number(c.alto_m);
    s.push(...concreto(X(0), Y(base + alto), ancho, alto * k));
    notas.push({ m: base + alto / 2, desde: grosor / 2, texto: `Cadena ${c.clave} de ${Math.round(Number(c.ancho_m) * 100)} × ${Math.round(alto * 100)}${base > 0 ? ` a ${base.toFixed(2)} m` : ''}` });
    cotas.add(base);
    cotas.add(base + alto);
  }
  for (const [caras, x, nombre] of [[corte.capas_a, -0.012, 'Cara A'], [corte.capas_b, grosor + 0.012, 'Cara B']] as const) {
    if (caras.length === 0) continue;
    s.push(linea(X(x), Y(altura), X(x), Y(0), 'p18'));
    notas.push({ m: altura * (nombre === 'Cara A' ? 0.32 : 0.18), desde: x, texto: `${nombre}: ${caras.join(', ')}` });
  }

  const puntos = [...cotas].map((m) => Math.round(m * 1000) / 1000).sort((a, b) => a - b);
  puntos.slice(1).forEach((m, i) => s.push(...cotaVertical(X(-0.3), Y(m), Y(puntos[i]!), comoCota(m - puntos[i]!))));

  // Las notas a la derecha, sin encimarse: de arriba abajo.
  const xNota = X(grosor) + 0.4 * k;
  const maximo = Math.max(caja.x + caja.ancho - xNota - 10, 120);
  let libre = -Infinity;
  for (const nota of [...notas].sort((a, b) => b.m - a.m)) {
    const renglones = partir(nota.texto, 22, maximo);
    const y = Math.max(Y(nota.m), libre);
    s.push(trazo(camino([[X(nota.desde), Y(nota.m)], [xNota - 20, y], [xNota - 4, y]]), 'fino'), circulo(X(nota.desde), Y(nota.m), 3.5, 'lleno'));
    renglones.forEach((r, i) => s.push(t(xNota, y + 7 + i * 27, r, 22)));
    libre = y + renglones.length * 27 + 8;
  }
  return { nodos: s, sinDibujar };
}

/** Las secciones de los elementos, en renglones dentro de la caja. Regresa lo que no se pudo dibujar por falta de dato y las claves que no cupieron. */
export function dibujaSecciones(elementos: readonly ElementoDeLaTabla[], caja: Caja): { nodos: Nodo[]; yFin: number; sinDibujar: string[]; noCupieron: string[] } {
  const k = unidadesPorMetroEn(ESCALA_DE_SECCION);
  const s: Nodo[] = [];
  const sinDibujar: string[] = [];
  const noCupieron: string[] = [];
  let x = caja.x + 50;
  let y = caja.y + 50;
  let altoDelRenglon = 0;
  for (const e of elementos) {
    if (e.ancho_m == null || e.alto_m == null) {
      sinDibujar.push(`sección de ${e.clave}`);
      continue;
    }
    const a = Number(e.ancho_m) * k;
    const b = Number(e.alto_m) * k;
    const armado = e.armado ? partir(e.armado, 21, 220).slice(0, 4) : ['Armado sin capturar'];
    const paso = Math.max(a + 90, 240);
    if (x + Math.max(a, 190) > caja.x + caja.ancho && x > caja.x + 50) {
      x = caja.x + 50;
      y += altoDelRenglon;
      altoDelRenglon = 0;
    }
    const alto = b + 70 + armado.length * 27 + 50;
    if (y + alto > caja.y + caja.alto) {
      noCupieron.push(e.clave);
      continue;
    }
    altoDelRenglon = Math.max(altoDelRenglon, alto);
    s.push(...concreto(x, y, a, b));
    // Las varillas solo si se sabe cuántas: un armex va sin dibujar.
    if (e.varillas != null && e.varillas >= 4) {
      const q = 25;
      s.push(rect(x + q, y + q, a - 2 * q, b - 2 * q, 'p25', 7));
      const arriba = Math.ceil(e.varillas / 2);
      for (const [fila, cuantas] of [[y + q + 8, arriba], [y + b - q - 8, e.varillas - arriba]] as const) {
        for (let i = 0; i < cuantas; i += 1) s.push(circulo(cuantas === 1 ? x + a / 2 : x + q + 8 + (i * (a - 2 * q - 16)) / (cuantas - 1), fila, 8, 'lleno'));
      }
    }
    s.push(linea(x, y - 20, x + a, y - 20, 'fino'), trazo(camino([[x - 8, y - 12], [x + 8, y - 28]]), 'p25'), trazo(camino([[x + a - 8, y - 12], [x + a + 8, y - 28]]), 'p25'));
    s.push(t(x + a / 2, y - 26, Number(e.ancho_m).toFixed(2), 21, { ancla: 'middle' }), ...cotaVertical(x - 20, y, y + b, Number(e.alto_m).toFixed(2)));
    s.push(t(x + a / 2, y + b + 40, e.clave, 27, { ancla: 'middle', peso: 600 }));
    armado.forEach((r, i) => s.push(t(x + a / 2, y + b + 70 + i * 27, r, 21, { ancla: 'middle' })));
    x += paso;
  }
  return { nodos: s, yFin: y + altoDelRenglon, sinDibujar, noCupieron };
}
