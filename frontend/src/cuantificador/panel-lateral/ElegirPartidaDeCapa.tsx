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

/** Elegir (o quitar, con `nodoId` null) la partida de un concepto en una planta o en la fachada, y refrescar lo que cambia con ello. */
export function useElegirPartida(obraId: string) {
  const { sesion } = useSesion();
  const puedeElegir = sesion?.rol === 'control_obra' || sesion?.rol === 'costos';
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
      void queryClient.invalidateQueries({ predicate: (q) => String(q.queryKey[0]).includes('/donde-cuenta/') });
    } catch (e) {
      setError(e instanceof Error ? e.message : 'No se pudo cambiar la partida.');
    }
  }

  const aviso = error && (
    <p className="text-xs mct__error" role="alert">
      {error}
    </p>
  );
  return { puedeElegir, ocupado: elegir.isPending, aviso, poner };
}

function usePartidasDeCapa(obraId: string) {
  const consulta = usePartidasDeCapaApiV1ObrasObraIdPartidasDeCapaGet(obraId, { query: { refetchOnMount: 'always' } });
  return { datos: consulta.data, ...useElegirPartida(obraId) };
}

/** Las partidas entre las que está la duda, cada una con la rama donde está. */
export function OpcionesDePartida({
  etiqueta,
  opciones,
  deshabilitado,
  onElegir,
}: {
  readonly etiqueta: string;
  readonly opciones: PartidaDeCapaPorElegir['opciones'];
  readonly deshabilitado: boolean;
  readonly onElegir: (nodoId: string) => void;
}) {
  return (
    <span className="partida-opciones" role="group" aria-label={etiqueta}>
      {opciones.map((o) => {
        const ruta = o.ruta.filter((r, i) => !(i === o.ruta.length - 1 && r === o.nombre));
        return (
          <button key={o.nodo_id} type="button" className="btn btn--sm partida-opciones__boton" disabled={deshabilitado} onClick={() => onElegir(o.nodo_id)}>
            <strong>{o.nombre}</strong>
            {ruta.length > 0 && <span className="text-mute">{ruta.join(' › ')}</span>}
          </button>
        );
      })}
    </span>
  );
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
          // Lo de los muros se lee por planta y m²; puertas, piezas, acabados y lo de las zonas, por cuántas son.
          const deMuros = p.muros > 0 || !p.que;
          return (
            <li key={`${p.concepto_id}-${p.planta_id ?? 'fachada'}`} data-testid="partida-por-elegir" data-concepto={p.clave}>
              <span className="artefactos-renglones__titulo">
                <strong>
                  {p.clave} · {deMuros ? donde : p.que}
                </strong>
                <span>{deMuros ? `${fmtNum(p.m2)} m²` : donde}</span>
              </span>
              <span className="artefactos-renglones__descripcion">{p.descripcion}</span>
              {deMuros && <span className="text-mute">{p.que ?? (p.muros === 1 ? '1 muro' : `${p.muros} muros`)}</span>}
              <OpcionesDePartida
                etiqueta={`Partida de ${p.clave} en ${donde}`}
                opciones={p.opciones}
                deshabilitado={!puedeElegir || ocupado}
                onElegir={(nodoId) => void poner(p, nodoId)}
              />
            </li>
          );
        })}
      </ul>
    </>
  );
}
