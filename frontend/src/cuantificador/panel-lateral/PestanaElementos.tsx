/**
 * Pestaña «Elementos» (fase 3.2): la biblioteca de elementos, los elementos con peso y los elementos paramétricos del plano (antes en Trazos). La pantalla de la biblioteca está en el
 * área de trabajo.
 */

import type { ComponentProps } from 'react';

import type { ElementoRespuesta } from '@/api/generado/modelo';

import { PanelDeBiblioteca } from '../elementos/PanelDeBiblioteca';
import { PanelDeElementos } from '../PanelDeElementos';
import { PanelDeParametricos } from '../PanelDeParametricos';

interface Props {
  readonly elegido: string | null;
  readonly onElegir: (clave: string) => void;
  readonly rol?: string | null;
  readonly planoElegido: string;
  readonly puedePonerPeso: boolean;
  readonly elementos: readonly ElementoRespuesta[];
  readonly onRecargarElementos: () => void;
  readonly elementoPorColocarId: string | null;
  readonly elementoAVer: string | null;
  readonly onColocarElemento: NonNullable<ComponentProps<typeof PanelDeParametricos>['onColocar']>;
  readonly onTrazarPorElemento: NonNullable<ComponentProps<typeof PanelDeParametricos>['onTrazarPorElemento']>;
  readonly porElementoId: string | null;
  readonly setAviso: (mensaje: string) => void;
}

export function PestanaElementos({
  elegido,
  onElegir,
  rol,
  planoElegido,
  puedePonerPeso,
  elementos,
  onRecargarElementos,
  elementoPorColocarId,
  elementoAVer,
  onColocarElemento,
  onTrazarPorElemento,
  porElementoId,
  setAviso,
}: Props) {
  return (
    <>
      <PanelDeBiblioteca elegida={elegido} onElegir={onElegir} rol={rol} />
      <PanelDeElementos
        elementos={elementos}
        puedePonerPeso={puedePonerPeso}
        onCambio={(aviso) => {
          onRecargarElementos();
          if (aviso) setAviso(aviso);
        }}
        onError={(m) => setAviso(m)}
      />
      <PanelDeParametricos
        planoId={planoElegido}
        puedeDefinir={puedePonerPeso}
        puedeAutorizar={rol === 'control_obra'}
        onCambio={(aviso) => {
          if (aviso) setAviso(aviso);
        }}
        onError={(m) => setAviso(m)}
        onColocar={onColocarElemento}
        colocandoId={elementoPorColocarId}
        onTrazarPorElemento={onTrazarPorElemento}
        porElementoId={porElementoId}
        abrirId={elementoAVer}
      />
    </>
  );
}
