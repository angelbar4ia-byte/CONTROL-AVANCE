/**
 * Los precios que pidieron quienes arman presupuestos (0225).
 *
 * Costos abre el concepto y lo prepara; al entrar en vigor la solicitud queda atendida sola. Lo que no está en el catálogo se da de
 * alta donde siempre y aquí se dice qué concepto es.
 */

import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';

import type { ErrorApi } from '@/api/cliente';
import {
  ligarSolicitudDePrecioApiV1SolicitudesDePrecioSolicitudIdLigarPost,
  pedirPrecioDeConceptoApiV1SolicitudesDePrecioPost,
  rechazarSolicitudDePrecioApiV1SolicitudesDePrecioSolicitudIdRechazarPost,
  useListarSolicitudesDePrecioApiV1SolicitudesDePrecioGet,
} from '@/api/generado/hojas-de-presupuesto/hojas-de-presupuesto';
import type { ConceptoGlobalRespuesta, SolicitudDePrecioRespuesta } from '@/api/generado/modelo';
import { ErrorBanner } from '@/lib/ErrorBanner';
import { fmtFecha } from '@/lib/formato';
import { Modal } from '@/lib/Modal';
import type { Rol } from '@/shell/navegacion';
import { BuscarConcepto } from './BuscarConcepto';
import { puedePreparar } from './reglas';

const ES_SOLICITUD = /solicitudes-de-precio|hojas-de-presupuesto/;

function useRefrescar() {
  const queryClient = useQueryClient();
  return () => void queryClient.invalidateQueries({ predicate: (q) => ES_SOLICITUD.test(String(q.queryKey[0])) });
}

export function PreciosPedidos({
  rol,
  catalogo,
  onAbrir,
}: {
  readonly rol: Rol;
  readonly catalogo: readonly ConceptoGlobalRespuesta[];
  readonly onAbrir: (conceptoId: string) => void;
}) {
  const refrescar = useRefrescar();
  const [todas, setTodas] = useState(false);
  const [paso, setPaso] = useState<{ tipo: 'ligar' | 'rechazar'; solicitud: SolicitudDePrecioRespuesta } | null>(null);
  const [respuesta, setRespuesta] = useState('');
  const consulta = useListarSolicitudesDePrecioApiV1SolicitudesDePrecioGet<SolicitudDePrecioRespuesta[], ErrorApi>();
  const cerrar = () => {
    setPaso(null);
    setRespuesta('');
    resolver.reset();
  };
  const resolver = useMutation<unknown, ErrorApi, { conceptoId?: string }>({
    mutationFn: ({ conceptoId }) =>
      conceptoId
        ? ligarSolicitudDePrecioApiV1SolicitudesDePrecioSolicitudIdLigarPost(paso!.solicitud.id, { concepto_id: conceptoId })
        : rechazarSolicitudDePrecioApiV1SolicitudesDePrecioSolicitudIdRechazarPost(paso!.solicitud.id, { respuesta: respuesta.trim() }),
    onSuccess: () => {
      cerrar();
      refrescar();
    },
  });

  const lista = consulta.data ?? [];
  const pendientes = lista.filter((s) => s.estado === 'pendiente');
  const visibles = todas ? lista : pendientes;
  if (consulta.error) return <ErrorBanner mensaje={consulta.error.message} />;
  if (lista.length === 0) return null;
  const resuelve = puedePreparar(rol);

  return (
    <section className="card mb-8" aria-label="Precios pedidos">
      <div className="card__body col gap-8">
        <div className="row gap-8" style={{ alignItems: 'center' }}>
          <strong>Precios pedidos</strong>
          <span className="text-sm text-mute">
            {pendientes.length === 0 ? 'Ninguno pendiente' : `${pendientes.length} ${pendientes.length === 1 ? 'pendiente' : 'pendientes'}`}
          </span>
          {lista.length > pendientes.length && (
            <button type="button" className="btn btn--ghost btn--sm" aria-pressed={todas} onClick={() => setTodas(!todas)}>
              {todas ? 'Ver solo los pendientes' : 'Ver también los resueltos'}
            </button>
          )}
        </div>
        {visibles.length > 0 && (
          <div className="table-scroll" style={{ maxHeight: 300 }}>
            <table className="table">
              <thead>
                <tr>
                  <th className="cell-larga">Concepto</th>
                  <th>Unidad</th>
                  <th>Para</th>
                  <th>Pidió</th>
                  <th>Estado</th>
                  <th className="cell-actions">Acciones</th>
                </tr>
              </thead>
              <tbody>
                {visibles.map((s) => (
                  <tr key={s.id}>
                    <td className="text-sm cell-larga">
                      <span className="mono">{s.concepto_clave ?? 'Fuera de catálogo'}</span>
                      <div className="text-xs text-mute truncate" title={s.descripcion}>
                        {s.descripcion}
                      </div>
                      {s.nota && <div className="text-xs">«{s.nota}»</div>}
                    </td>
                    <td className="text-sm">{s.unidad ?? '—'}</td>
                    <td className="text-sm">{s.hoja_folio ? `${s.hoja_folio} · ${s.hoja_nombre}` : '—'}</td>
                    <td className="text-sm">
                      {s.pedida_por ?? '—'}
                      <div className="text-xs text-mute">{fmtFecha(s.pedida_en)}</div>
                    </td>
                    <td className="text-sm">
                      {s.estado === 'pendiente' && <span className="badge badge--warn">Pendiente</span>}
                      {s.estado === 'atendida' && <span className="badge badge--ok">Ya tiene precio</span>}
                      {s.estado === 'rechazada' && <span className="badge badge--danger">Rechazada</span>}
                      {s.respuesta && <div className="text-xs">{s.respuesta}</div>}
                    </td>
                    <td className="cell-actions">
                      <span className="row gap-4">
                        {s.concepto_id && (
                          <button type="button" className="btn btn--sm" onClick={() => onAbrir(s.concepto_id!)}>
                            {resuelve && s.estado === 'pendiente' ? 'Preparar' : 'Abrir'}
                          </button>
                        )}
                        {resuelve && s.estado === 'pendiente' && (
                          <>
                            {!s.concepto_id && (
                              <button type="button" className="btn btn--sm" onClick={() => setPaso({ tipo: 'ligar', solicitud: s })}>
                                Ligar
                              </button>
                            )}
                            <button type="button" className="btn btn--ghost btn--sm" onClick={() => setPaso({ tipo: 'rechazar', solicitud: s })}>
                              Rechazar
                            </button>
                          </>
                        )}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {paso && (
        <Modal titulo={paso.tipo === 'ligar' ? 'Ligar a un concepto' : 'Rechazar la solicitud'} onCerrar={cerrar}>
          <div className="sheet__body col gap-12">
            <p className="text-sm">
              {paso.solicitud.descripcion} ({paso.solicitud.unidad ?? 'sin unidad'})
            </p>
            {resolver.error && <ErrorBanner mensaje={resolver.error.message} />}
            {paso.tipo === 'ligar' ? (
              <>
                <p className="text-xs text-mute">
                  Busca el concepto que es. Si todavía no existe, dalo de alta primero. Debe tener la misma unidad: la cantidad ya está medida.
                </p>
                <BuscarConcepto catalogo={catalogo} etiqueta="Concepto del catálogo" ocupado={resolver.isPending} onElegir={(c) => resolver.mutate({ conceptoId: c.concepto_id })} />
              </>
            ) : (
              <form
                className="col gap-8"
                onSubmit={(e) => {
                  e.preventDefault();
                  resolver.mutate({});
                }}
              >
                <label className="field">
                  <span className="field__label">Por qué</span>
                  <textarea className="textarea" rows={2} maxLength={500} value={respuesta} onChange={(e) => setRespuesta(e.target.value)} />
                </label>
                <button type="submit" className="btn btn--primary" disabled={respuesta.trim().length < 3 || resolver.isPending}>
                  Rechazar
                </button>
              </form>
            )}
          </div>
        </Modal>
      )}
    </section>
  );
}

/** Pedir el precio de un concepto del catálogo que no lo tiene. */
export function PedirPrecio({ conceptoId }: { readonly conceptoId: string }) {
  const refrescar = useRefrescar();
  const [nota, setNota] = useState('');
  const pedidas = useListarSolicitudesDePrecioApiV1SolicitudesDePrecioGet<SolicitudDePrecioRespuesta[], ErrorApi>();
  const pedir = useMutation<unknown, ErrorApi>({
    mutationFn: () => pedirPrecioDeConceptoApiV1SolicitudesDePrecioPost({ concepto_id: conceptoId, nota: nota.trim() || null }),
    onSuccess: refrescar,
  });
  if (pedidas.data?.some((s) => s.concepto_id === conceptoId && s.estado === 'pendiente')) {
    return <span className="badge badge--info">Precio pedido a Costos</span>;
  }
  return (
    <form
      className="row gap-8"
      style={{ flexWrap: 'wrap' }}
      onSubmit={(e) => {
        e.preventDefault();
        pedir.mutate();
      }}
    >
      <input className="input" style={{ width: 280 }} maxLength={500} aria-label="Nota para Costos" placeholder="Nota para Costos (opcional)" value={nota} onChange={(e) => setNota(e.target.value)} />
      <button type="submit" className="btn btn--primary" disabled={pedir.isPending}>
        Pedir el precio
      </button>
      {pedir.error && <ErrorBanner mensaje={pedir.error.message} />}
    </form>
  );
}
