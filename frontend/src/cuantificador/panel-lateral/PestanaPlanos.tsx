/** Pestaña «Planos»: el navegador de planos de la obra. */

import type { PlanoDetalleRespuesta } from '@/api/generado/modelo';

import { NavegadorDePlanos } from '../NavegadorDePlanos';

interface Props {
  readonly planos: readonly PlanoDetalleRespuesta[];
  readonly cargando: boolean;
  readonly planoElegido: string;
  /** Elegir otro plano: el llamador suelta el borrador y la selección. */
  readonly onElegirPlano: (planoId: string) => void;
  readonly onSubir: () => void;
}

export function PestanaPlanos({ planos, cargando, planoElegido, onElegirPlano, onSubir }: Props) {
  return (
    <NavegadorDePlanos
      planos={planos}
      cargando={cargando}
      activoId={planoElegido}
      onElegir={onElegirPlano}
      onSubir={onSubir}
    />
  );
}
