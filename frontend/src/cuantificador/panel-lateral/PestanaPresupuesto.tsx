/** Pestaña «Presupuesto»: el árbol del presupuesto medido contra la base; es donde se elige el concepto que se mide. */

import type { ComponentProps, Dispatch, SetStateAction } from 'react';

import { ErrorBanner } from '@/lib/ErrorBanner';

import { ArbolPresupuesto } from '../ArbolPresupuesto';
import { DisenoDePrototipo } from './DisenoDePrototipo';
import { PartesDelPresupuesto } from './PartesDelPresupuesto';
import type { MatrizActiva } from './pestanas';

interface Props {
  readonly obraId: string;
  readonly arbol: ComponentProps<typeof ArbolPresupuesto>['arbol'];
  /** El error al leer el estado de cuantificación, si lo hubo. */
  readonly errorDelEstado: { readonly message: string } | null;
  readonly elegidos: ReadonlySet<string>;
  readonly onLimpiarElegidos: () => void;
  readonly onElegirConceptos: (ids: readonly string[], marcar: boolean) => void;
  readonly conceptoEnFoco: string | undefined;
  readonly conceptoActivo: string | null;
  readonly matrizActiva: MatrizActiva | null;
  readonly setConceptoActivo: Dispatch<SetStateAction<string | null>>;
  readonly setMatrizActiva: (matriz: MatrizActiva | null) => void;
  /** Qué artefacto alimenta cada concepto (discreto: una insignia por concepto; el detalle va en el renglón del concepto elegido). */
  readonly artefactos?: ReadonlyMap<string, readonly { id: string; nombre: string }[]>;
}

export function PestanaPresupuesto({
  obraId,
  arbol,
  errorDelEstado,
  elegidos,
  onLimpiarElegidos,
  onElegirConceptos,
  conceptoEnFoco,
  conceptoActivo,
  matrizActiva,
  setConceptoActivo,
  setMatrizActiva,
  artefactos,
}: Props) {
  return (
    <>
      <div className="estacion__subencabezado">
        <span className="estacion__subtitulo">
          {elegidos.size === 0
            ? 'Medido contra la base'
            : `${elegidos.size} ${elegidos.size === 1 ? 'elegido' : 'elegidos'}`}
        </span>
        {elegidos.size > 0 && (
          <button
            type="button"
            className="btn btn--ghost btn--sm"
            style={{ marginLeft: 'auto' }}
            onClick={onLimpiarElegidos}
          >
            Limpiar
          </button>
        )}
      </div>
      <DisenoDePrototipo obraId={obraId} />
      <PartesDelPresupuesto obraId={obraId} />
      {errorDelEstado ? (
        <div style={{ padding: 8 }}>
          <ErrorBanner mensaje={errorDelEstado.message} />
        </div>
      ) : arbol.length === 0 ? (
        <div className="text-mute text-sm" style={{ padding: 10 }}>
          La obra todavía no tiene actividades: genérala para empezar a medir.
        </div>
      ) : (
        <ArbolPresupuesto
          memoriaId={obraId}
          artefactos={artefactos}
          arbol={arbol}
          elegidos={elegidos}
          onElegir={onElegirConceptos}
          actividadFocoId={conceptoEnFoco}
          onActivar={(id) => {
            setMatrizActiva(null);
            setConceptoActivo((actual) => (actual === id && !matrizActiva ? null : id));
          }}
          matrizActivaId={matrizActiva?.id ?? null}
          onActivarMatriz={(actividadId, m) => {
            if (matrizActiva?.id === m.id && conceptoActivo === actividadId) {
              setMatrizActiva(null);
              return;
            }
            setConceptoActivo(actividadId);
            setMatrizActiva(m);
          }}
        />
      )}
    </>
  );
}
