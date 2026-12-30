/** Dónde y con qué nombre se ve en el plano cada artefacto puesto. */

import type { ArtefactoColocado } from '@/api/generado/modelo';

import { centroide, type EtiquetaDeMedida } from '../etiquetas';
import { partesDe, type Punto } from '../geometria';
import { rotuloEnElPlano } from './reglas';

/** El punto de la geometría donde va la marca: el punto, la mitad de la línea o el centro del área. */
export function anclaDe(geometria: Parameters<typeof partesDe>[0]): Punto | null {
  const parte = partesDe(geometria).find((p) => !p.hueco);
  if (!parte || parte.puntos.length === 0) return null;
  if (parte.tipo === 'anillo') return centroide(parte.puntos);
  if (parte.puntos.length === 1) return parte.puntos[0] as Punto;
  const i = Math.floor((parte.puntos.length - 1) / 2);
  const a = parte.puntos[i] as Punto;
  const b = parte.puntos[i + 1] as Punto;
  return [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
}

export function marcasDeArtefactos(
  colocados: readonly ArtefactoColocado[],
  trazos: readonly { readonly id?: unknown; readonly geometry: unknown }[],
  vanos: readonly { readonly id: string; readonly x: number; readonly y: number }[],
): EtiquetaDeMedida[] {
  const geometrias = new Map(trazos.map((t) => [String(t.id), t.geometry as Parameters<typeof partesDe>[0]]));
  return colocados.flatMap((c) => {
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
    return [{
      tipo: 'artefacto' as const, punto, texto: rotuloEnElPlano(c.nombre, c.simbolo),
      ...(esPunto ? { trazoId: c.trazo_id!, ...(Number(c.giro_grados ?? 0) !== 0 ? { giro: Number(c.giro_grados) } : {}) } : {}),
    }];
  });
}
