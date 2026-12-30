/** En qué partida del presupuesto cuenta una pieza, una puerta o ventana, o un espacio; y si no cuenta, por qué, con la elección ahí mismo (A1f). */

import { useDondeCuentaApiV1ObrasObraIdDondeCuentaCosaIdGet } from '@/api/generado/acabados-del-muro-por-capas/acabados-del-muro-por-capas';

import { OpcionesDePartida, useElegirPartida } from './panel-lateral/ElegirPartidaDeCapa';

interface Props {
  readonly obraId: string;
  readonly cosaId: string;
  /** Lo que se dice cuando la cosa no tiene nada que contar; sin él no se muestra nada. */
  readonly vacio?: string;
}

export function DondeCuenta({ obraId, cosaId, vacio }: Props) {
  const consulta = useDondeCuentaApiV1ObrasObraIdDondeCuentaCosaIdGet(obraId, cosaId);
  const { puedeElegir, ocupado, aviso, poner } = useElegirPartida(obraId);
  const renglones = consulta.data?.renglones;
  if (!renglones) {
    if (!consulta.isError) return <p className="text-mute text-xs">Buscando dónde cuenta…</p>;
    return (
      <p className="text-xs" role="alert">
        No se pudo ver dónde cuenta.{' '}
        <button type="button" className="btn btn--sm" onClick={() => void consulta.refetch()}>
          Reintentar
        </button>
      </p>
    );
  }
  if (renglones.length === 0) return vacio ? <p className="text-mute text-xs">{vacio}</p> : null;
  return (
    <ul className="donde-cuenta" aria-label="Dónde cuenta" data-testid="donde-cuenta">
      {renglones.map((r) => (
        <li key={`${r.concepto_id}-${r.partida ?? r.texto}`} className="text-xs" data-concepto={r.clave} data-cuenta={r.cuenta}>
          {r.cuenta ? (
            <span>
              <span className="mono">{r.clave}</span> cuenta en {r.partida}
            </span>
          ) : (
            <span className="donde-cuenta__aviso">{r.texto}</span>
          )}
          {r.opciones.length > 0 && (
            <>
              {!puedeElegir && <span className="text-mute">La eligen Costos o Control de obra.</span>}
              <OpcionesDePartida
                etiqueta={`Elegir la partida de ${r.clave}`}
                opciones={r.opciones}
                deshabilitado={!puedeElegir || ocupado}
                onElegir={(nodoId) => void poner({ concepto_id: r.concepto_id, planta_id: r.planta_id, fachada: r.fachada ?? false }, nodoId)}
              />
            </>
          )}
        </li>
      ))}
      {aviso}
    </ul>
  );
}
