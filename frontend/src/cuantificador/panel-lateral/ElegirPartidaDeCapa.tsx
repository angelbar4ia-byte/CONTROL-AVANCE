/**
 * «Elige su partida» (A1e): una fila por concepto (no una por muro) con las partidas posibles y la rama donde está cada una. Lo elegido vale para
 * toda la obra y la fila deja de estar pendiente; en «Partidas elegidas» se puede quitar. Eligen Costos y Control de obra. Si el servidor no trae opciones, se quedan las filas de siempre.
 */

import { useState, type ReactNode } from 'react';

import type { ErrorApi } from '@/api/cliente';
import {
  getPartidasDeCapaApiV1ObrasObraIdPartidasDeCapaGetQueryKey,
  useElegirPartidaDeCapaApiV1ObrasObraIdPartidasDeCapaPut,
  usePartidasDeCapaApiV1ObrasObraIdPartidasDeCapaGet,
} from '@/api/generado/acabados-del-muro-por-capas/acabados-del-muro-por-capas';
import { getEstadoDeCuantificacionApiV1ObrasObraIdCuantificacionGetQueryKey, getRastroDeArtefactosApiV1ObrasObraIdArtefactosRastroGetQueryKey } from '@/api/generado/cuantificacion/cuantificacion';
import { useNivelesDeLaObraApiV1ObrasObraIdNivelesGet } from '@/api/generado/niveles-de-obra/niveles-de-obra';
import { getDiferenciasDePartesApiV1ObrasObraIdPartesDiferenciasGetQueryKey } from '@/api/generado/partes/partes';
import type { PartidaDeCapaPorElegir } from '@/api/generado/modelo';
import { queryClient } from '@/app/queryClient';
import { useSesion } from '@/app/sesion';
import { fmtNum } from '@/lib/formato';

/** Lo elegido para la obra y cómo cambiarlo (`nodoId` null lo quita). Lo comparten las pendientes y las ya elegidas. */
function usePartidasDeCapa(obraId: string) {
  const { sesion } = useSesion();
  const puedeElegir = sesion?.rol === 'control_obra' || sesion?.rol === 'costos';
  const consulta = usePartidasDeCapaApiV1ObrasObraIdPartidasDeCapaGet(obraId, { query: { refetchOnMount: 'always' } });
  const elegir = useElegirPartidaDeCapaApiV1ObrasObraIdPartidasDeCapaPut<ErrorApi>();
  const [error, setError] = useState<string | null>(null);

  async function poner(p: Pick<PartidaDeCapaPorElegir, 'concepto_id' | 'planta_id' | 'fachada'>, nodoId: string | null) {
    setError(null);
    try {
      const r = await elegir.mutateAsync({
        obraId,
        data: { concepto_id: p.concepto_id, planta_id: p.planta_id, fachada: p.fachada, nodo_id: nodoId },
      });
      queryClient.setQueryData(getPartidasDeCapaApiV1ObrasObraIdPartidasDeCapaGetQueryKey(obraId), r);
      void queryClient.invalidateQueries({ queryKey: getRastroDeArtefactosApiV1ObrasObraIdArtefactosRastroGetQueryKey(obraId) });
      void queryClient.invalidateQueries({ queryKey: getEstadoDeCuantificacionApiV1ObrasObraIdCuantificacionGetQueryKey(obraId) });
      // Por prefijo: alcanza también la consulta de «Revisar y enviar».
      void queryClient.invalidateQueries({ queryKey: getDiferenciasDePartesApiV1ObrasObraIdPartesDiferenciasGetQueryKey(obraId) });
    } catch (e) {
      setError(e instanceof Error ? e.message : 'No se pudo cambiar la partida.');
    }
  }

  const aviso = error && (
    <p className="text-xs mct__error" role="alert">
      {error}
    </p>
  );
  return { datos: consulta.data, puedeElegir, ocupado: elegir.isPending, aviso, poner };
}

/**
 * «Partidas elegidas»: cada elección vale para toda la obra, así que tiene que poder quitarse. Solo para Costos y Control de obra.
 */
export function PartidasElegidas({ obraId }: { readonly obraId: string }) {
  const { datos, puedeElegir, ocupado, aviso, poner } = usePartidasDeCapa(obraId);
  const hayElegidas = (datos?.elegidas.length ?? 0) > 0;
  const plantas = useNivelesDeLaObraApiV1ObrasObraIdNivelesGet(obraId, { query: { enabled: puedeElegir && hayElegidas } });
  if (!datos || !puedeElegir || !hayElegidas) return null;
  return (
    <section className="partidas-elegidas">
      <h4>Partidas elegidas</h4>
      {aviso}
      <ul className="artefactos-renglones" aria-label="Partidas elegidas">
        {datos.elegidas.map((p) => {
          const planta = plantas.data?.niveles.find((n) => n.id === p.planta_id);
          const donde = p.fachada ? 'Fachada' : (planta?.descripcion ?? 'Planta');
          return (
            <li key={`${p.concepto_id}-${p.planta_id ?? 'fachada'}`} data-concepto={p.clave}>
              <span className="artefactos-renglones__titulo">
                <span>
                  <strong>
                    {p.clave} · {donde}
                  </strong>{' '}
                  → {p.partida}
                </span>
                <button
                  type="button"
                  className="btn btn--ghost btn--sm"
                  aria-label={`Quitar la partida de ${p.clave} en ${donde}`}
                  disabled={ocupado}
                  onClick={() => void poner(p, null)}
                >
                  Quitar
                </button>
              </span>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

export function ElegirPartidaDeCapa({ obraId, children }: { readonly obraId: string; readonly children: ReactNode }) {
  const { datos, puedeElegir, ocupado, aviso, poner } = usePartidasDeCapa(obraId);
  const pendientes = datos?.por_elegir ?? [];
  if (pendientes.length === 0) return <>{children}</>;

  return (
    <>
      {!puedeElegir && <p className="text-mute text-xs">La eligen Costos o Control de obra.</p>}
      {aviso}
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
                      disabled={!puedeElegir || ocupado}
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
