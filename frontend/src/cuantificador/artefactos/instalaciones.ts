/** Los muebles de instalación (I1): sus grupos en la paleta, cuáles se pueden poner y qué les falta. */

import type { Artefacto } from '@/api/generado/modelo';

/** El grupo de un mueble es su familia; en este orden salen en la paleta. */
export const GRUPOS_DE_INSTALACION = ['Baño', 'Cocina', 'Lavado', 'Exterior', 'Eléctrica y clima', 'Drenaje', 'Gas', 'Líneas principales'] as const;

export const esDeInstalacion = (a: Artefacto): boolean => a.forma === 'punto' && (GRUPOS_DE_INSTALACION as readonly string[]).includes(a.familia ?? '');

/** Las líneas principales: se trazan en el plano, no se ponen en un punto. */
export const esLineaPrincipal = (a: Artefacto): boolean => a.forma === 'linea' && a.familia === 'Líneas principales';

export const sePuedePoner = (a: Artefacto): boolean => a.autorizacion.autorizado;

export function porGrupo(artefactos: readonly Artefacto[]): { readonly grupo: string; readonly muebles: readonly Artefacto[] }[] {
  const suyos = artefactos.filter((a) => esDeInstalacion(a) || esLineaPrincipal(a));
  return GRUPOS_DE_INSTALACION.map((grupo) => ({ grupo, muebles: suyos.filter((a) => a.familia === grupo) })).filter((g) => g.muebles.length > 0);
}
