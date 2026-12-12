/**
 * Pestaña «Espacios» (fase 3.2; MODELO-DEL-CUANTIFICADOR §7 y §14): los espacios de la obra con su tipo, las losas del nivel (antes en Trazos), los recintos que salen de la red de muros del plano
 * (confirmar uno, descartar la propuesta, línea divisoria) y la herencia de espacios del prototipo. Antes vivían al principio del panel de losas, dentro de Trazos.
 */

import type { Herramienta } from '../geometria';
import { PanelDeFachadaPorBandas } from '../FachadaPorBandas';
import { PanelDeZonasDeLosa, type PorColocar } from '../ZonasDeLosa';
import { CatalogoDeTiposDeEspacio } from '../CatalogoDeTiposDeEspacio';
import { PanelDeEspacios } from '../EspaciosDeLaObra';
import { HerenciaDeEspacios } from '../HerenciaDeEspacios';
import { PanelDeRecintos } from '../PanelDeRecintos';

interface Props {
  readonly obraId: string;
  readonly planoElegido: string;
  readonly puedeEditar: boolean;
  readonly setAviso: (mensaje: string) => void;
  readonly invalidarTrazos: () => void;
  // «Losas del nivel»: dibujar losa, punto de nivel, bajadas y pendientes (antes en Trazos).
  readonly rol: string | null;
  readonly zonaPorColocar: PorColocar | null;
  readonly setZonaPorColocar: (zona: PorColocar | null) => void;
  readonly setElementoPorColocar: (elemento: null) => void;
  readonly cambiarHerramienta: (herramienta: Herramienta) => void;
  // La fachada por bandas se recalcula cuando cambian los trazos o los vanos.
  readonly huellaDeLaFachada: string;
}

export function PestanaEspacios({
  obraId,
  planoElegido,
  puedeEditar,
  setAviso,
  invalidarTrazos,
  rol,
  zonaPorColocar,
  setZonaPorColocar,
  setElementoPorColocar,
  cambiarHerramienta,
  huellaDeLaFachada,
}: Props) {
  const onCambio = (aviso: string) => {
    setAviso(aviso);
    invalidarTrazos();
  };
  const onError = (mensaje: string) => setAviso(mensaje);
  return (
    <>
      {obraId !== '' && <PanelDeEspacios obraId={obraId} puedeEditar={puedeEditar} onCambio={onCambio} onError={onError} />}
      {obraId !== '' && <CatalogoDeTiposDeEspacio obraId={obraId} puedeEditar={puedeEditar} onCambio={onCambio} onError={onError} />}
      {planoElegido !== '' && <PanelDeRecintos planoId={planoElegido} puedeEditar={puedeEditar} onCambio={onCambio} onError={onError} />}
      {obraId !== '' && <HerenciaDeEspacios obraId={obraId} puedeEditar={puedeEditar} onCambio={onCambio} onError={onError} />}
      <PanelDeZonasDeLosa
        planoId={planoElegido}
        obraId={obraId}
        puedeEditar={rol === 'control_obra'}
        rol={rol}
        colocando={zonaPorColocar}
        onColocar={(c) => {
          setZonaPorColocar(c);
          if (c) {
            setElementoPorColocar(null);
            cambiarHerramienta(c.tipo === 'losa' ? 'rectangulo' : c.tipo === 'pendiente' ? 'linea' : 'punto');
            setAviso(
              c.tipo === 'losa'
                ? `Traza el área de la losa de «${c.nombre}». Esc termina.`
                : c.tipo === 'bajada'
                  ? 'Un clic en el plano por cada bajada pluvial del relleno. Esc termina.'
                  : c.tipo === 'pendiente'
                    ? 'Traza la línea de pendiente hacia la bajada (de lo alto a la bajada). Esc termina.'
                    : 'Un clic en el plano por cada punto de nivel exterior. Esc termina.',
            );
          }
        }}
        onCambio={onCambio}
        onError={onError}
      />
      <PanelDeFachadaPorBandas planoId={planoElegido} huella={huellaDeLaFachada} />
    </>
  );
}
