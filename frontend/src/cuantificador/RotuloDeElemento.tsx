/**
 * Qué elemento y qué concepto se está trazando por la manera 3 («por elemento»), siempre visible en el pie de la paleta Construir:
 * «Trazando: Elemento K-1 · Castillo K-1 · Concepto EST-02110 · v3». Sin concepto, o con uno que no toma del elemento, se dice en ámbar y se
 * avisa qué hacer. Un clic lleva a Presupuesto para elegir o cambiar el concepto; «Soltar» deja de trazar con el elemento.
 */

import { rotuloDeElemento, type ElementoATrazar, type EstadoDelTrazoPorElemento } from './elementos/porElemento';

interface Props {
  readonly elemento: ElementoATrazar;
  readonly estado: EstadoDelTrazoPorElemento;
  /** La versión vigente del concepto (cada cambio de parámetro del elemento crea una); `null` si aún no tiene. */
  readonly version: number | null;
  readonly onAbrir: () => void;
  readonly onSoltar: () => void;
}

export function RotuloDeElemento({ elemento, estado, version, onAbrir, onSoltar }: Props) {
  const { texto, tono } = rotuloDeElemento(elemento, estado, version);
  return (
    <div
      className={tono === 'listo' ? 'paleta__artefacto' : 'paleta__artefacto is-sin-plantilla'}
      data-testid="rotulo-de-elemento"
      data-estado={tono}
    >
      <button
        type="button"
        className="paleta__artefacto-boton"
        title="Abrir Presupuesto para elegir o cambiar el concepto con que se traza"
        onClick={onAbrir}
      >
        {texto}
      </button>
      <button type="button" className="btn btn--ghost btn--sm" aria-label={`Dejar de trazar con ${elemento.clave}`} onClick={onSoltar}>
        Soltar
      </button>
    </div>
  );
}
