/** El artefacto de una puerta o ventana (A3): cómo se guarda para poder rehacerlo y cómo se pide al colocar. */

import type { ArtefactoColocado, ArtefactoDelVanoPeticion, OpcionDeElemento } from '@/api/generado/modelo';

export interface EstadoDelArtefacto {
  readonly artefacto_id: string;
  readonly tipo: string | null;
  readonly espacio_id: string | null;
  readonly opciones: Record<string, OpcionDeElemento>;
}

export const estadoDe = (c: ArtefactoColocado): EstadoDelArtefacto => ({
  artefacto_id: c.artefacto_id,
  tipo: c.tipo,
  espacio_id: c.espacio_id,
  opciones: c.opciones,
});

/** Lo que se manda al volver a colocar un vano: el mismo artefacto con lo que se le cambió, o ninguno. */
export function peticionDelVano(estado: EstadoDelArtefacto | null): { artefacto?: ArtefactoDelVanoPeticion; sin_artefacto?: boolean } {
  return estado ? { artefacto: { ...estado, restaurar: true } } : { sin_artefacto: true };
}
