/**
 * Herramientas de vista del programa de una obra: escala, árbol, filtros y exportar.
 *
 * Ninguna cambia el programa. Las que sí lo cambian viven en el panel de la actividad,
 * junto al formulario que llenan (`herramientasObra.ts`).
 */

import { ChevronsDownUp, ChevronsUpDown, Crosshair, Download, Maximize2, ZoomIn, ZoomOut } from 'lucide-react';

import { PASOS_ZOOM, ZOOM_AJUSTADO, acercar, alejar } from './herramientasObra';

interface Props {
  readonly zoom: number;
  readonly onZoom: (zoom: number) => void;
  readonly onIrAlCorte: () => void;
  /** Solo en la vista de árbol. */
  readonly arbol?: { readonly onExpandir: () => void; readonly onColapsar: () => void };
  readonly soloCriticas: boolean;
  readonly onSoloCriticas: (valor: boolean) => void;
  readonly soloAtrasadas: boolean;
  readonly onSoloAtrasadas: (valor: boolean) => void;
  readonly onExportar: () => void;
  readonly nVisibles: number;
}

export function BarraHerramientasObra({
  zoom,
  onZoom,
  onIrAlCorte,
  arbol,
  soloCriticas,
  onSoloCriticas,
  soloAtrasadas,
  onSoloAtrasadas,
  onExportar,
  nVisibles,
}: Props) {
  const ajustado = zoom === ZOOM_AJUSTADO;
  return (
    <div
      className="row gap-8 mb-8"
      role="toolbar"
      aria-label="Herramientas del programa de obra"
      style={{ flexWrap: 'wrap', alignItems: 'center' }}
    >
      <div className="row gap-4" role="group" aria-label="Escala">
        <button
          type="button"
          className="btn btn--sm"
          aria-label="Alejar"
          title="Alejar"
          disabled={ajustado || zoom === PASOS_ZOOM[0]}
          onClick={() => onZoom(alejar(zoom))}
        >
          <ZoomOut size={13} aria-hidden />
        </button>
        <button
          type="button"
          className="btn btn--sm"
          aria-label="Acercar"
          title="Acercar"
          disabled={zoom === PASOS_ZOOM[PASOS_ZOOM.length - 1]}
          onClick={() => onZoom(acercar(zoom))}
        >
          <ZoomIn size={13} aria-hidden />
        </button>
        <button
          type="button"
          className="btn btn--sm"
          aria-pressed={ajustado}
          title="El programa entero en el ancho de la pantalla"
          onClick={() => onZoom(ZOOM_AJUSTADO)}
        >
          <Maximize2 size={13} aria-hidden /> Ajustar
        </button>
        <button
          type="button"
          className="btn btn--sm"
          title="Desplaza el Gantt hasta la fecha de corte"
          onClick={onIrAlCorte}
        >
          <Crosshair size={13} aria-hidden /> Ir al corte
        </button>
      </div>

      {arbol && (
        <div className="row gap-4" role="group" aria-label="Árbol">
          <button type="button" className="btn btn--sm" onClick={arbol.onExpandir}>
            <ChevronsUpDown size={13} aria-hidden /> Expandir todo
          </button>
          <button type="button" className="btn btn--sm" onClick={arbol.onColapsar}>
            <ChevronsDownUp size={13} aria-hidden /> Colapsar todo
          </button>
        </div>
      )}

      <div className="row gap-4" role="group" aria-label="Mostrar">
        <button
          type="button"
          className={`btn btn--sm${soloCriticas ? ' btn--accent' : ''}`}
          aria-pressed={soloCriticas}
          onClick={() => onSoloCriticas(!soloCriticas)}
        >
          Solo la ruta crítica
        </button>
        <button
          type="button"
          className={`btn btn--sm${soloAtrasadas ? ' btn--accent' : ''}`}
          aria-pressed={soloAtrasadas}
          onClick={() => onSoloAtrasadas(!soloAtrasadas)}
        >
          Solo con atraso
        </button>
      </div>

      <button
        type="button"
        className="btn btn--sm"
        disabled={nVisibles === 0}
        title="Descarga las actividades que estás viendo, para abrirlas en Excel"
        onClick={onExportar}
      >
        <Download size={13} aria-hidden /> Exportar CSV
      </button>
    </div>
  );
}
