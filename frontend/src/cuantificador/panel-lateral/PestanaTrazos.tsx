/**
 * Pestaña «Trazos» (fase 3.2; MODELO-DEL-CUANTIFICADOR §14): el NAVEGADOR de los trazos del plano. Se agrupan por concepto, por tipo o por espacio; elegir una fila elige el trazo
 * en el plano y elegirlo en el plano acerca su fila. Ya no es el «cajón» de los demás paneles: las losas del nivel y la fachada viven en Espacios; los elementos con peso y los
 * paramétricos, en Elementos. Aquí quedan la lista y los vanos colocados.
 */

import type { ComponentProps } from 'react';

import type { VanoEnPlanoRespuesta } from '@/api/generado/modelo';
import type { Herramienta } from '../geometria';

import { TrazosDelPlano } from '../TrazosDelPlano';
import { VanosDelPlano } from '../VanosDelPlano';

interface Props {
  readonly trazos: ComponentProps<typeof TrazosDelPlano>['trazos'];
  readonly trazoElegidoId: string | null;
  readonly opcionesDeLaLista: ComponentProps<typeof TrazosDelPlano>['opciones'];
  readonly onElegirTrazo: (trazoId: string) => void;
  readonly cambiarHerramienta: (herramienta: Herramienta) => void;
  // Vanos colocados.
  readonly vanos: readonly VanoEnPlanoRespuesta[];
  readonly vanoElegidoId: string | null;
  readonly nombreDeTrazoPorId: (trazoId: string) => string;
  readonly elegirVano: (id: string | null) => void;
}

export function PestanaTrazos({
  trazos,
  trazoElegidoId,
  opcionesDeLaLista,
  onElegirTrazo,
  cambiarHerramienta,
  vanos,
  vanoElegidoId,
  nombreDeTrazoPorId,
  elegirVano,
}: Props) {
  return (
    <>
      <TrazosDelPlano trazos={trazos} elegidoId={trazoElegidoId} opciones={opcionesDeLaLista} onElegir={onElegirTrazo} />
      <VanosDelPlano
        vanos={vanos}
        elegidoId={vanoElegidoId}
        nombreDelMuro={nombreDeTrazoPorId}
        onElegir={(id) => {
          cambiarHerramienta('seleccionar');
          elegirVano(id);
        }}
      />
    </>
  );
}
