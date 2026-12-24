/**
 * «Elige su partida» (A1e): una fila por concepto (no una por muro) con las partidas posibles y la rama donde está cada una. Lo elegido vale para
 * toda la obra y la fila deja de estar pendiente. Eligen Costos y Control de obra. Si el servidor no trae opciones, se quedan las filas de siempre.
 */

import { useState, type ReactNode } from 'react';

import type { ErrorApi } from '@/api/cliente';
import {
  getPartidasDeCapaApiV1ObrasObraIdPartidasDeCapaGetQueryKey,
  useElegirPartidaDeCapaApiV1ObrasObraIdPartidasDeCapaPut,
  usePartidasDeCapaApiV1ObrasObraIdPartidasDeCapaGet,
} from '@/api/generado/acabados-del-muro-por-capas/acabados-del-muro-por-capas';
import { getEstadoDeCuantificacionApiV1ObrasObraIdCuantificacionGetQueryKey, getRastroDeArtefactosApiV1ObrasObraIdArtefactosRastroGetQueryKey } from '@/api/generado/cuantificacion/cuantificacion';
import type { PartidaDeCapaPorElegir } from '@/api/generado/modelo';
import { queryClient } from '@/app/queryClient';
import { useSesion } from '@/app/sesion';
import { fmtNum } from '@/lib/formato';

export function ElegirPartidaDeCapa({ obraId, children }: { readonly obraId: string; readonly children: ReactNode }) {
  const { sesion } = useSesion();
  const puedeElegir = sesion?.rol === 'control_obra' || sesion?.rol === 'costos';
  const consulta = usePartidasDeCapaApiV1ObrasObraIdPartidasDeCapaGet(obraId, { query: { refetchOnMount: 'always' } });
  const elegir = useElegirPartidaDeCapaApiV1ObrasObraIdPartidasDeCapaPut<ErrorApi>();
  const [error, setError] = useState<string | null>(null);
  const pendientes = consulta.data?.por_elegir ?? [];
  if (pendientes.length === 0) return <>{children}</>;

  async function poner(p: PartidaDeCapaPorElegir, nodoId: string) {
    setError(null);
    try {
      const r = await elegir.mutateAsync({
        obraId,
        data: { concepto_id: p.concepto_id, planta_id: p.planta_id, fachada: p.fachada, nodo_id: nodoId },
      });
      queryClient.setQueryData(getPartidasDeCapaApiV1ObrasObraIdPartidasDeCapaGetQueryKey(obraId), r);
      void queryClient.invalidateQueries({ queryKey: getRastroDeArtefactosApiV1ObrasObraIdArtefactosRastroGetQueryKey(obraId) });
      void queryClient.invalidateQueries({ queryKey: getEstadoDeCuantificacionApiV1ObrasObraIdCuantificacionGetQueryKey(obraId) });
    } catch (e) {
      setError(e instanceof Error ? e.message : 'No se pudo elegir la partida.');
    }
  }

  return (
    <>
      {!puedeElegir && <p className="text-mute text-xs">La eligen Costos o Control de obra.</p>}
      {error && (
        <p className="text-xs mct__error" role="alert">
          {error}
        </p>
      )}
      <ul className="artefactos-renglones" aria-label="Partidas por elegir">
        {pendientes.map((p) => {
          const donde = p.fachada ? 'Fachada' : (p.planta ?? 'Sin planta');
          return (
            <li key={`${p.concepto_id}-${p.planta_id ?? 'fachada'}`} data-testid="partida-por-elegir" data-concepto={p.clave}>
              <span className="artefactos-renglones__titulo">
                <strong>
                  {p.clave} · {donde}
                </strong>
                <span>{fmtNum(p.m2)} m²</span>
              </span>
              <span className="artefactos-renglones__descripcion">{p.descripcion}</span>
              <span className="text-mute">{p.muros === 1 ? '1 muro' : `${p.muros} muros`}</span>
              <span className="partida-opciones" role="group" aria-label={`Partida de ${p.clave} en ${donde}`}>
                {p.opciones.map((o) => {
                  const ruta = o.ruta.filter((r, i) => !(i === o.ruta.length - 1 && r === o.nombre));
                  return (
                    <button
                      key={o.nodo_id}
                      type="button"
                      className="btn btn--sm partida-opciones__boton"
                      disabled={!puedeElegir || elegir.isPending}
                      onClick={() => void poner(p, o.nodo_id)}
                    >
                      <strong>{o.nombre}</strong>
                      {ruta.length > 0 && <span className="text-mute">{ruta.join(' › ')}</span>}
                    </button>
                  );
                })}
              </span>
            </li>
          );
        })}
      </ul>
    </>
  );
}
