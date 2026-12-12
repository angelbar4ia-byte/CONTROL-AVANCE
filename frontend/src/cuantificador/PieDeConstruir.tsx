/**
 * Lo que la paleta Construir lleva debajo de sus herramientas (fase 3.1): el nivel de la hoja, el **tipo activo** de la
 * herramienta elegida (el tipo de muro, el tipo de vano o el elemento que se está colocando) y los elementos de la
 * biblioteca que se pueden colocar en este nivel y con el tipo de medición activo.
 *
 * Colocar un elemento es lo mismo que «Colocar» en la pestaña Elementos: elige la herramienta que le toca y deja lo que se
 * trace marcado como ese elemento. Aquí solo se ofrece sin salir del plano.
 */

import { elementosDeConstruir, NOMBRE_DEL_NIVEL, type ElementoColocable, type TipoDeNivel } from './paletas';

interface Props {
  readonly elementos: readonly ElementoColocable[];
  readonly nivel: TipoDeNivel | null;
  /** El tipo de medición del concepto o de la medición activa: filtra los elementos. */
  readonly tipoActivo: 'area' | 'lineal' | 'conteo' | null;
  readonly colocandoId: string | null;
  readonly onColocar: (e: { id: string; clave: string; tipo: string }) => void;
  /** Lo que dice el tipo activo de la herramienta elegida: «Muro confinado», «Puerta», «EJ-100»…; `null` si no tiene. */
  readonly tipoDeLaHerramienta: string | null;
}

export function PieDeConstruir({ elementos, nivel, tipoActivo, colocandoId, onColocar, tipoDeLaHerramienta }: Props) {
  const visibles = elementosDeConstruir(elementos, nivel, tipoActivo, colocandoId);
  return (
    <div className="paleta__pie" data-testid="pie-de-construir">
      <div className="paleta__nivel" data-nivel={nivel ?? ''}>
        {nivel ? NOMBRE_DEL_NIVEL[nivel] : 'Hoja sin nivel'}
      </div>
      {tipoDeLaHerramienta !== null && (
        <div className="paleta__tipo" data-testid="tipo-activo" title="El tipo con que se traza lo siguiente">
          <span className="paleta__rotulo">Tipo activo</span>
          <span>{tipoDeLaHerramienta}</span>
        </div>
      )}
      {visibles.length > 0 && (
        <ul className="paleta__elementos" aria-label="Elementos de la biblioteca">
          {visibles.map((e) => (
            <li key={e.id}>
              <button
                type="button"
                className={colocandoId === e.id ? 'paleta__elemento is-activo' : 'paleta__elemento'}
                aria-pressed={colocandoId === e.id}
                aria-label={`Elemento ${e.clave}`}
                title={`${e.clave} · ${e.nombre}: ${colocandoId === e.id ? 'termina de colocarlo' : 'traza con la herramienta que le toca; cada trazo nace marcado como este elemento (Esc termina)'}`}
                onClick={() => onColocar({ id: e.id, clave: e.clave, tipo: e.tipo })}
              >
                <span className="mono">{e.clave}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
