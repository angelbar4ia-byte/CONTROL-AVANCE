/** Dónde y con qué nombre se ve en el plano cada artefacto puesto. */

import type { ArtefactoColocado } from '@/api/generado/modelo';

import { centroide, type EtiquetaDeMedida } from '../etiquetas';
import { largoDe, partesDe, type Punto } from '../geometria';
import { metros, rotuloEnElPlano } from './reglas';

/** El punto de la geometría donde va la marca: el punto, la mitad de la línea o el centro del área. */
export function anclaDe(geometria: Parameters<typeof partesDe>[0]): Punto | null {
  const parte = partesDe(geometria).find((p) => !p.hueco);
  if (!parte || parte.puntos.length === 0) return null;
  if (parte.tipo === 'anillo') return centroide(parte.puntos);
  if (parte.puntos.length === 1) return parte.puntos[0] as Punto;
  const [a, b] = segmentoDelMedio(parte.puntos);
  return [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
}

function segmentoDelMedio(puntos: readonly Punto[]): [Punto, Punto] {
  const i = Math.floor((puntos.length - 1) / 2);
  return [puntos[i] as Punto, puntos[i + 1] as Punto];
}

/** El segmento de la línea donde va su marca; `undefined` en un punto o en un área. */
function ejeDe(geometria: Parameters<typeof partesDe>[0]): [Punto, Punto] | undefined {
  const parte = partesDe(geometria).find((p) => !p.hueco);
  return parte && parte.tipo !== 'anillo' && parte.puntos.length > 1 ? segmentoDelMedio(parte.puntos) : undefined;
}

/** La etiqueta de una línea va arriba, salvo que su tramo se vea más vertical que horizontal (con la hoja como se ve): arriba quedaría encima de la línea. */
export function vaAlLado(eje: readonly [Punto, Punto] | undefined, anguloEnPantalla: (a: Punto, b: Punto) => number): boolean {
  return eje !== undefined && Math.abs(anguloEnPantalla(eje[0], eje[1])) > 45;
}

/** El color y el dibujo de una línea principal en el plano salen de su símbolo; la etiqueta además lo escribe, para no depender del color. */
export type ClaseDeLinea = 'af' | 'ac' | 'dr' | 'ch' | 'td' | 'otra';

export function claseDeLinea(simbolo: string | null | undefined): ClaseDeLinea {
  const s = (simbolo ?? '').trim().toLowerCase();
  return (['af', 'ac', 'dr', 'ch', 'td'].includes(s) ? s : 'otra') as ClaseDeLinea;
}

/** Trazo → la línea principal de la que es tramo. */
export function trazosDeLineas(colocados: readonly ArtefactoColocado[]): Map<string, ClaseDeLinea> {
  return new Map(
    colocados
      .filter((c) => (c.lineas?.length ?? 0) > 0)
      .map((c) => [c.en_trazo, claseDeLinea(c.simbolo)]),
  );
}

/** Una etiqueta por línea («AF · 41.3 m»), en su tramo más largo. Devuelve qué colocados la llevan; los demás tramos de líneas no llevan marca. */
function tramoDeLaEtiqueta(colocados: readonly ArtefactoColocado[], geometrias: ReadonlyMap<string, Parameters<typeof partesDe>[0]>): Set<string> {
  const mejor = new Map<string, { readonly id: string; readonly largo: number }>();
  for (const c of colocados) {
    if ((c.lineas?.length ?? 0) === 0) continue;
    const g = geometrias.get(c.en_trazo);
    const largo = g ? partesDe(g).reduce((s, p) => s + largoDe(p.puntos), 0) : 0;
    const linea = `${c.raiz_id}|${c.tipo ?? ''}`;
    const actual = mejor.get(linea);
    if (!actual || largo > actual.largo) mejor.set(linea, { id: c.id, largo });
  }
  return new Set([...mejor.values()].map((m) => m.id));
}

export function marcasDeArtefactos(
  colocados: readonly ArtefactoColocado[],
  trazos: readonly { readonly id?: unknown; readonly geometry: unknown }[],
  vanos: readonly { readonly id: string; readonly x: number; readonly y: number }[],
): EtiquetaDeMedida[] {
  const geometrias = new Map(trazos.map((t) => [String(t.id), t.geometry as Parameters<typeof partesDe>[0]]));
  const conEtiqueta = tramoDeLaEtiqueta(colocados, geometrias);
  return colocados.flatMap((c) => {
    const linea = c.lineas?.[0];
    if (linea && !conEtiqueta.has(c.id)) return [];
    let punto: Punto | null = null;
    if (c.vano_id !== null) {
      const v = vanos.find((x) => x.id === c.vano_id);
      punto = v ? [v.x, v.y] : null;
    } else {
      const g = geometrias.get(c.en_trazo);
      punto = g ? anclaDe(g) : null;
    }
    if (!punto) return [];
    // Solo un punto se arrastra: una línea o un área se mueven con la herramienta Mover.
    const esPunto = c.vano_id === null && c.trazo_id !== null && partesDe(geometrias.get(c.en_trazo)!).some((p) => p.tipo !== 'anillo' && p.puntos.length === 1);
    const eje = linea ? ejeDe(geometrias.get(c.en_trazo)!) : undefined;
    return [{
      ...(eje ? { eje } : {}),
      tipo: 'artefacto' as const, punto, texto: linea ? `${rotuloEnElPlano(c.nombre, c.simbolo)} · ${metros(linea.largo_m)} m` : rotuloEnElPlano(c.nombre, c.simbolo),
      ...(esPunto ? { trazoId: c.trazo_id!, ...(Number(c.giro_grados ?? 0) !== 0 ? { giro: Number(c.giro_grados) } : {}) } : {}),
    }];
  });
}
