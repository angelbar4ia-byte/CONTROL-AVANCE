/**
 * Aceptar lo medido, parte por parte, al enviar a presupuesto (fase 4.1; D-659 §4).
 *
 * Medir no mueve el presupuesto: aquí se ve, por parte, qué sube, qué baja y cuánto cambia su importe, y cada parte se acepta por separado («Aceptar y enviar»). Aceptar ES
 * enviar la parte a presupuesto: lo mide el servidor (`POST /partes/transicion`, `enviar_a_presupuesto`), que escribe las cantidades y deja registrada la aceptación.
 */

import { useRef, useState } from 'react';

import { claveDeIdempotencia, type ErrorApi } from '@/api/cliente';
import type { DiferenciasDeParteRespuesta } from '@/api/generado/modelo';
import {
  useCambiarEstadoDePartesApiV1ObrasObraIdPartesTransicionPost,
  useDiferenciasDePartesApiV1ObrasObraIdPartesDiferenciasGet,
} from '@/api/generado/partes/partes';
import { queryClient } from '@/app/queryClient';
import { ErrorBanner } from '@/lib/ErrorBanner';
import { fmtMXN, fmtNum } from '@/lib/formato';
import { Modal } from '@/lib/Modal';

import { hayCambios, textoDelDelta, textoDelResumen } from './diferencias';
import { etiquetaDeEstado } from './reglas';

interface Props {
  readonly obraId: string;
  /** Las partes que se van a enviar (por `clave`). */
  readonly claves: readonly string[];
  readonly onCerrar: () => void;
  /** Se llama tras aceptar y enviar, con cuántas partes pasaron. */
  readonly onAceptadas?: (n: number) => void;
}

/** Lo que cambió en la obra al aceptar: el árbol de la cuantificación, las actividades, las partes y su bitácora. */
export function invalidarLoDeLaObra(obraId: string): void {
  void queryClient.invalidateQueries({
    predicate: (q) => JSON.stringify(q.queryKey).includes(obraId),
  });
}

export default function AceptacionDeLasPartes({ obraId, claves, onCerrar, onAceptadas }: Props) {
  const [nota, setNota] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [aceptadas, setAceptadas] = useState<ReadonlySet<string>>(new Set());
  const [abiertas, setAbiertas] = useState<ReadonlySet<string>>(new Set());
  const clave = useRef(claveDeIdempotencia());

  const consulta = useDiferenciasDePartesApiV1ObrasObraIdPartesDiferenciasGet<DiferenciasDeParteRespuesta[], ErrorApi>(
    obraId,
    undefined,
    { query: { enabled: obraId !== '', refetchOnMount: 'always' } },
  );
  const elegidas = (consulta.data ?? []).filter((d) => claves.includes(d.clave) && !aceptadas.has(d.clave));
  const aceptables = elegidas.filter((d) => d.aceptable);

  const mutacion = useCambiarEstadoDePartesApiV1ObrasObraIdPartesTransicionPost<ErrorApi>({
    mutation: {
      onError: (e) => setError(e.message),
    },
    request: { headers: () => ({ 'Idempotency-Key': clave.current }) },
  });

  const aceptar = (claves_: readonly string[]) => {
    clave.current = claveDeIdempotencia();
    setError(null);
    mutacion.mutate(
      {
        obraId,
        data: { accion: 'enviar_a_presupuesto', claves: [...claves_], todas: false, a: null, nota: nota.trim() || null },
      },
      {
        onSuccess: (pasos) => {
          setAceptadas((antes) => new Set([...antes, ...pasos.map((p) => p.clave)]));
          invalidarLoDeLaObra(obraId);
          onAceptadas?.(pasos.length);
        },
      },
    );
  };

  const listas = consulta.data !== undefined && elegidas.length === 0 && aceptadas.size > 0;

  return (
    <Modal titulo="Aceptar lo medido y enviar a presupuesto" onCerrar={onCerrar}>
      <div className="sheet__body col gap-12">
        <p className="text-mute text-sm">
          Medir no mueve el presupuesto: cada parte se acepta por separado. Revisa lo que sube y lo que baja contra lo ya presupuestado; al aceptar, lo medido pasa a ser la cantidad
          del presupuesto de esa parte y la parte se envía.
        </p>
        {error && <ErrorBanner mensaje={error} />}
        {consulta.error && <ErrorBanner mensaje={consulta.error.message} />}
        {consulta.isLoading && <div className="text-mute text-sm">Calculando diferencias…</div>}
        {listas && (
          <div className="text-sm" role="status">
            {aceptadas.size === 1 ? 'La parte se aceptó y se envió' : `Las ${aceptadas.size} partes se aceptaron y se enviaron`} a presupuesto.
          </div>
        )}
        {elegidas.map((d) => (
          <section key={d.clave} className="card" aria-label={`Diferencias de ${d.nombre}`} style={{ padding: 12 }}>
            <div className="row gap-8" style={{ alignItems: 'baseline', flexWrap: 'wrap' }}>
              <strong>{d.nombre}</strong>
              <span className="badge badge--outline">{etiquetaDeEstado(d.estado)}</span>
              <span className="text-sm" style={{ marginLeft: 'auto' }}>
                {textoDelResumen(d)}
              </span>
            </div>
            <div className="text-xs text-mute tnum" style={{ marginTop: 4 }}>
              Importe de la parte: {fmtMXN(d.importe_antes)} → {fmtMXN(d.importe_despues)} ({textoDelDelta(d.delta_importe)})
              {d.n_sin_medir > 0 ? ` · ${d.n_sin_medir} sin medir (no cambian)` : ''}
            </div>
            {d.crearia_arbol_propio && (
              <div className="text-xs" style={{ marginTop: 4 }}>
                Es la primera vez que esta obra cambia lo del prototipo: al aceptar se crea el árbol propio de la obra y el prototipo no se toca.
              </div>
            )}
            {d.motivo && (
              <div className="text-xs" role="note" style={{ marginTop: 4 }}>
                {d.motivo}
              </div>
            )}
            {hayCambios(d) && (
              <>
                <button
                  type="button"
                  className="btn btn--ghost btn--sm"
                  aria-expanded={abiertas.has(d.clave)}
                  onClick={() =>
                    setAbiertas((antes) => {
                      const sig = new Set(antes);
                      if (sig.has(d.clave)) sig.delete(d.clave);
                      else sig.add(d.clave);
                      return sig;
                    })
                  }
                >
                  {abiertas.has(d.clave)
                    ? 'Ocultar renglones'
                    : d.lineas.length === 1
                      ? 'Ver el renglón que cambia'
                      : `Ver los ${d.lineas.length} renglones que cambian`}
                </button>
                {abiertas.has(d.clave) && (
                  <div className="table-scroll">
                    <table className="table" aria-label={`Renglones que cambian en ${d.nombre}`}>
                      <thead>
                        <tr>
                          <th>Concepto</th>
                          <th className="is-num">Presupuestado</th>
                          <th className="is-num">Medido</th>
                          <th className="is-num">Diferencia</th>
                          <th className="is-num">Importe</th>
                        </tr>
                      </thead>
                      <tbody>
                        {d.lineas.map((l) => (
                          <tr key={l.actividad_id}>
                            <td className="text-xs">
                              <span className="mono">{l.concepto_clave ?? '—'}</span> {l.descripcion}
                            </td>
                            <td className="is-num tnum">
                              {fmtNum(l.cant_antes)} {l.unidad ?? ''}
                            </td>
                            <td className="is-num tnum">
                              {fmtNum(l.cant_despues)} {l.unidad ?? ''}
                            </td>
                            <td className="is-num tnum">
                              {l.sentido === 'sube' ? '▲' : '▼'} {fmtNum(l.delta)}
                            </td>
                            <td className="is-num tnum">{textoDelDelta(l.delta_importe)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </>
            )}
            <div className="row gap-8" style={{ marginTop: 8, justifyContent: 'flex-end' }}>
              <button
                type="button"
                className="btn btn--primary btn--sm"
                disabled={!d.aceptable || mutacion.isPending}
                onClick={() => aceptar([d.clave])}
              >
                Aceptar y enviar {d.nombre}
              </button>
            </div>
          </section>
        ))}
        {elegidas.length > 0 && (
          <div className="field">
            <label className="field__label" htmlFor="aceptacion-nota">
              Anotación (queda en la bitácora)
            </label>
            <input id="aceptacion-nota" className="input" value={nota} onChange={(e) => setNota(e.target.value)} />
          </div>
        )}
      </div>
      <div className="sheet__footer">
        <button type="button" className="btn" onClick={onCerrar}>
          {listas ? 'Cerrar' : 'Cancelar'}
        </button>
        {aceptables.length > 1 && (
          <button type="button" className="btn btn--primary" disabled={mutacion.isPending} onClick={() => aceptar(aceptables.map((d) => d.clave))}>
            Aceptar y enviar las {aceptables.length} partes
          </button>
        )}
      </div>
    </Modal>
  );
}
