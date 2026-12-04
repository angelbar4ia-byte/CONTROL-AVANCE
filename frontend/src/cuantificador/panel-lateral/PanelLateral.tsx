/**
 * El panel lateral del Cuantificador: la fila de pestañas y el cuerpo de la elegida.
 *
 * Es solo el marco. Lo que va dentro de cada pestaña lo pone quien lo usa (`cuerpo`), un componente por pestaña
 * en esta misma carpeta. Mismo árbol de elementos, ids, roles y textos que cuando todo vivía en
 * `Cuantificador.tsx`.
 */

import type { ReactNode } from 'react';

import {
  pestanaEfectiva,
  pestanasVisibles,
  type ContadoresDePestanas,
  type Pestana,
  type PermisosDePestanas,
} from './pestanas';

interface Props {
  readonly pestana: Pestana;
  readonly onPestana: (pestana: Pestana) => void;
  readonly permisos: PermisosDePestanas;
  readonly contadores: ContadoresDePestanas;
  /** El cuerpo de la pestaña que se muestra (ya resuelta: nunca una que el rol no ve). */
  readonly cuerpo: (pestana: Pestana) => ReactNode;
}

export function PanelLateral({ pestana, onPestana, permisos, contadores, cuerpo }: Props) {
  const mostrada = pestanaEfectiva(pestana, permisos);
  return (
    <aside className="estacion__arbol" aria-label="Presupuesto">
      <div className="estacion__pestanas" role="tablist" aria-label="Panel lateral">
        {pestanasVisibles(permisos).map((p) => (
          <button
            key={p.clave}
            type="button"
            role="tab"
            id={`pestana-${p.clave}`}
            aria-selected={pestana === p.clave}
            aria-controls={`panel-${p.clave}`}
            className={pestana === p.clave ? 'estacion__pestana is-activa' : 'estacion__pestana'}
            onClick={() => onPestana(p.clave)}
          >
            {p.contador ? (
              <>
                {`${p.etiqueta} `}
                <span className="estacion__contador">{p.contador(contadores)}</span>
              </>
            ) : (
              p.etiqueta
            )}
          </button>
        ))}
      </div>
      <div
        role="tabpanel"
        id={`panel-${mostrada}`}
        aria-labelledby={`pestana-${mostrada}`}
        className="estacion__panel-pestana"
      >
        {cuerpo(mostrada)}
      </div>
    </aside>
  );
}
