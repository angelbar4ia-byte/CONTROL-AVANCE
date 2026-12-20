/**
 * Lo que la paleta Construir lleva debajo de sus herramientas (fase 3.1): el nivel de la hoja, el **tipo activo** de la
 * herramienta elegida (el tipo de muro, el tipo de vano o el elemento que se está colocando) y los elementos de la
 * biblioteca que se pueden colocar en este nivel y con el tipo de medición activo.
 *
 * Colocar un elemento es lo mismo que «Colocar» en la pestaña Elementos: elige la herramienta que le toca y deja lo que se
 * trace marcado como ese elemento. Aquí solo se ofrece sin salir del plano.
 */

import type { ZonaDeLosa } from '@/api/generado/modelo';
import { RotuloDeArtefacto } from './RotuloDeArtefacto';
import { RotuloDeElemento } from './RotuloDeElemento';
import type { ElementoATrazar, EstadoDelTrazoPorElemento } from './elementos/porElemento';
import type { DatosDeArtefacto } from './elementos/nombreDelArtefacto';
import { LineasDeConstruir, type LineaPorConstruir } from './LineasDeConstruir';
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
  /** Las losas del plano y sus puntos de nivel: a ellas se agregan la escalera, el cimiento, la zapata corrida y el muro de concreto. */
  readonly zonas: readonly ZonaDeLosa[];
  readonly puntosDeNivel: readonly { readonly trazo_id: string; readonly cota_m: string; readonly rotulo?: string | null }[];
  readonly lineaPorConstruir: LineaPorConstruir | null;
  readonly onConstruirLinea: (c: LineaPorConstruir | null) => void;
  readonly onError: (mensaje: string) => void;
  /** Al trazar un muro: el artefacto con que nace (`null` = sin plantilla). `undefined` = la herramienta no traza muros: no hay rótulo. */
  readonly artefactoDeTrazo?: { readonly artefacto: DatosDeArtefacto | null; readonly nivel: string | null; readonly etapa: string | null; readonly onAbrir: () => void };
  /** Manera 3 (por elemento): el elemento elegido en Elementos, si el concepto elegido en Presupuesto sirve y la versión de ese concepto. `undefined` = no se traza por elemento. */
  readonly elementoDeTrazo?: {
    readonly elemento: ElementoATrazar;
    readonly estado: EstadoDelTrazoPorElemento;
    readonly version: number | null;
    readonly onAbrir: () => void;
    readonly onSoltar: () => void;
  };
}

export function PieDeConstruir({ elementos, nivel, tipoActivo, colocandoId, onColocar, tipoDeLaHerramienta, zonas, puntosDeNivel, lineaPorConstruir, onConstruirLinea, onError, artefactoDeTrazo, elementoDeTrazo }: Props) {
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
      {artefactoDeTrazo && <RotuloDeArtefacto {...artefactoDeTrazo} />}
      {elementoDeTrazo && <RotuloDeElemento {...elementoDeTrazo} />}
      <LineasDeConstruir nivel={nivel} zonas={zonas} puntos={puntosDeNivel} colocando={lineaPorConstruir} onColocar={onConstruirLinea} onError={onError} />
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
