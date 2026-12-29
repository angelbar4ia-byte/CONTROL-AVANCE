/**
 * «N salidas también cuentan en otra partida» (D1): las que se guardaron antes con su punto contando además en una partida. Nada se quita solo: se ve qué es, dónde y
 * cuánto, y alguien decide, una por una o todas. Consulta aparte: solo se pide al mirar las cantidades.
 */

import { useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';

import { useSesion } from '@/app/sesion';
import type { ErrorApi } from '@/api/cliente';
import type { SalidaEnOtraPartida } from '@/api/generado/modelo';
import {
  getListarSalidasEnOtraPartidaApiV1ObrasObraIdSalidasEnOtraPartidaGetQueryKey,
  useDejarDeContarAhiApiV1ObrasObraIdSalidasEnOtraPartidaDejarDeContarPost,
  useListarSalidasEnOtraPartidaApiV1ObrasObraIdSalidasEnOtraPartidaGet,
} from '@/api/generado/salidas-en-otra-partida/salidas-en-otra-partida';
import { fmtNum } from '@/lib/formato';

import { conceptoCorto } from '../salidas/unaSolaVez';

/** Los mismos roles que hoy quitan un enlace; el servidor lo impone. */
const QUIENES_QUITAN = new Set(['residente', 'supervisor', 'control_obra', 'super_intendente', 'costos']);

export function tituloDeSalidas(renglones: readonly Pick<SalidaEnOtraPartida, 'salida_id' | 'que'>[]): string {
  const n = new Set(renglones.map((r) => r.salida_id)).size;
  const recorridos = renglones.some((r) => r.que.startsWith('Recorrido'));
  if (n === 1) return `1 ${recorridos ? 'recorrido' : 'salida'} también cuenta en otra partida`;
  return `${n} ${recorridos ? 'salidas y recorridos' : 'salidas'} también cuentan en otra partida`;
}

export function SalidasEnOtraPartida({ obraId, onUbicar }: { readonly obraId: string; readonly onUbicar: (planoId: string, trazoId: string) => void }) {
  const { sesion } = useSesion();
  const queryClient = useQueryClient();
  const consulta = useListarSalidasEnOtraPartidaApiV1ObrasObraIdSalidasEnOtraPartidaGet(obraId, { query: { refetchOnMount: 'always' } });
  const dejar = useDejarDeContarAhiApiV1ObrasObraIdSalidasEnOtraPartidaDejarDeContarPost<ErrorApi>();
  const [error, setError] = useState<string | null>(null);
  const renglones = consulta.data?.renglones ?? [];
  if (renglones.length === 0) return null;
  const puede = sesion !== null && sesion !== undefined && QUIENES_QUITAN.has(sesion.rol);

  async function quitar(enlaces: readonly string[]) {
    setError(null);
    try {
      await dejar.mutateAsync({ obraId, data: { enlace_ids: [...enlaces] } });
    } catch (err) {
      setError(err instanceof Error ? err.message : 'No se pudo dejar de contar ahí.');
    }
    await queryClient.invalidateQueries({ queryKey: getListarSalidasEnOtraPartidaApiV1ObrasObraIdSalidasEnOtraPartidaGetQueryKey(obraId) });
    for (const parte of ['/trazos', '/cuantificacion', 'zonas-de-losa', '/matrices']) {
      void queryClient.invalidateQueries({ predicate: (q) => JSON.stringify(q.queryKey).includes(parte) });
    }
  }

  return (
    <details className="salidas-dobles" open={renglones.length <= 5} data-testid="salidas-en-otra-partida">
      <summary>{tituloDeSalidas(renglones)}</summary>
      <p className="text-mute text-xs">Ya cuentan como salida y, además, en la partida donde se guardó su trazo.</p>
      {error && (
        <p className="text-sm" role="alert">
          {error}
        </p>
      )}
      <ul className="artefactos-renglones" aria-label="Salidas que cuentan en otra partida">
        {renglones.map((r) => (
          <li key={r.enlace_id}>
            <span className="artefactos-renglones__titulo">
              <strong>
                {r.que} · {r.hoja}
              </strong>
              <span>{fmtNum(r.cantidad)}</span>
            </span>
            <span title={r.concepto}>
              {conceptoCorto(r.concepto)} ({r.partida})
            </span>
            <span className="salidas-dobles__acciones">
              <button type="button" className="btn btn--ghost btn--sm" onClick={() => onUbicar(r.plano_id, r.trazo_id)}>
                Ver en el plano
              </button>
              {puede && (
                <button type="button" className="btn btn--sm" disabled={dejar.isPending} onClick={() => void quitar([r.enlace_id])}>
                  Dejar de contar ahí
                </button>
              )}
            </span>
          </li>
        ))}
      </ul>
      {puede && renglones.length > 1 && (
        <button type="button" className="btn btn--sm" disabled={dejar.isPending} onClick={() => void quitar(renglones.map((r) => r.enlace_id))}>
          Dejar de contar ahí en todas
        </button>
      )}
    </details>
  );
}
