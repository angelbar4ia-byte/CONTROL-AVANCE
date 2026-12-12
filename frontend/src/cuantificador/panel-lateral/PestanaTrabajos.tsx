/** Pestaña «Trabajos»: destajos y cuadrillas de la obra. Solo quien ve costos; solo Control de obra los edita. */

import type { ReactNode } from 'react';

import type { ActividadRespuesta, CuadrillaRespuesta, TrabajoDeObraRespuesta } from '@/api/generado/modelo';

import { PanelDeTrabajos, type TrabajoElegido } from '../PanelDeTrabajos';

interface Props {
  readonly trabajos: readonly TrabajoDeObraRespuesta[];
  readonly medidaPorActividad: ReadonlyMap<string, string | number | null | undefined>;
  readonly elegido: TrabajoElegido | null;
  readonly cargando: boolean;
  readonly onElegir: (trabajo: TrabajoElegido | null) => void;
  readonly cuadrillasDelCatalogo: readonly CuadrillaRespuesta[];
  /** El alta de destajos y cuadrillas (solo Control de obra); `undefined` si no se puede editar. */
  readonly alta: ReactNode;
  /** Dónde cae cada concepto en el árbol del presupuesto (nivel y etapa). */
  readonly actividades?: readonly ActividadRespuesta[];
}

export function PestanaTrabajos({ trabajos, medidaPorActividad, elegido, cargando, onElegir, cuadrillasDelCatalogo, alta, actividades }: Props) {
  return (
    <PanelDeTrabajos
      trabajos={trabajos}
      medidaPorActividad={medidaPorActividad}
      elegido={elegido}
      cargando={cargando}
      onElegir={onElegir}
      cuadrillasDelCatalogo={cuadrillasDelCatalogo}
      alta={alta}
      actividades={actividades}
    />
  );
}
