/**
 * Pestaña «Espacios» (fase 3.2; MODELO-DEL-CUANTIFICADOR §7 y §14): los espacios de la obra con su tipo, el catálogo de tipos (acabado típico del cuarto), los recintos que salen de la red de muros del plano
 * (confirmar uno, descartar la propuesta, línea divisoria) y la herencia de espacios del prototipo. Antes vivían al principio del panel de losas, dentro de Trazos.
 */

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
}

export function PestanaEspacios({ obraId, planoElegido, puedeEditar, setAviso, invalidarTrazos }: Props) {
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
    </>
  );
}
