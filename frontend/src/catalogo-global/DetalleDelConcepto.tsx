/**
 * Un concepto del catálogo global: sus versiones, la matriz de cada una y qué cambia contra la que rige.
 */

import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';

import type { ErrorApi } from '@/api/cliente';
import {
  analisisDeVersionApiV1CatalogoGlobalVersionesVersionIdAnalisisGet as pedirAnalisis,
  autorizarVersionApiV1CatalogoGlobalVersionesVersionIdAutorizarPost,
  devolverVersionApiV1CatalogoGlobalVersionesVersionIdDevolverPost,
  retirarVersionApiV1CatalogoGlobalVersionesVersionIdRetirarPost,
  useVerConceptoDelCatalogoGlobalApiV1CatalogoGlobalConceptoIdGet,
  usarVersionComoPrincipalApiV1CatalogoGlobalVersionesVersionIdPrincipalPost,
} from '@/api/generado/catalogo-global/catalogo-global';
import type {
  CambioDeRenglonRespuesta,
  ConceptoConVersionesRespuesta,
  ConceptoGlobalRespuesta,
  VersionDelCatalogoRespuesta,
} from '@/api/generado/modelo';
import { BotonDeHistorial, HistorialDeCosto } from '@/catalogos/HistorialDeCosto';
import { ErrorBanner } from '@/lib/ErrorBanner';
import { fmtFecha, fmtMXN, fmtNum } from '@/lib/formato';
import { PdfOExcel } from '@/lib/PdfOExcel';
import { Sheet } from '@/lib/Sheet';
import type { Rol } from '@/shell/navegacion';
import { EditorDePrecio } from './EditorDePrecio';
import { PedirPrecio } from './PreciosPedidos';
import { diferenciaPct, estadoDeVersion, puedeAutorizar, puedePreparar } from './reglas';

type Paso = 'autorizar' | 'devolver' | 'principal' | 'retirar';
type InsumoElegido = { readonly id: string; readonly clave: string };

interface Props {
  readonly conceptoId: string;
  readonly rol: Rol;
  readonly catalogo: readonly ConceptoGlobalRespuesta[];
  readonly onCerrar: () => void;
}

export function DetalleDelConcepto({ conceptoId, rol, catalogo, onCerrar }: Props) {
  const queryClient = useQueryClient();
  const [editando, setEditando] = useState<VersionDelCatalogoRespuesta | 'primera' | null>(null);
  const [aviso, setAviso] = useState<string | null>(null);
  const [insumo, setInsumo] = useState<InsumoElegido | null>(null);
  const consulta = useVerConceptoDelCatalogoGlobalApiV1CatalogoGlobalConceptoIdGet<ConceptoConVersionesRespuesta, ErrorApi>(conceptoId);

  // El precio que rige lo usan el cuantificador, los presupuestos y la explosión: se refresca todo lo que lo cite.
  function refrescar() {
    void queryClient.invalidateQueries({ predicate: (q) => /catalogo-global|solicitudes-de-precio|hojas-de-presupuesto|\/conceptos|matrices/.test(String(q.queryKey[0])) });
  }

  const decidir = useMutation<unknown, ErrorApi, { version: VersionDelCatalogoRespuesta; paso: Paso; nota?: string }>({
    mutationFn: ({ version, paso, nota }) => {
      if (paso === 'autorizar') return autorizarVersionApiV1CatalogoGlobalVersionesVersionIdAutorizarPost(version.id);
      if (paso === 'principal') return usarVersionComoPrincipalApiV1CatalogoGlobalVersionesVersionIdPrincipalPost(version.id);
      if (paso === 'retirar') return retirarVersionApiV1CatalogoGlobalVersionesVersionIdRetirarPost(version.id);
      return devolverVersionApiV1CatalogoGlobalVersionesVersionIdDevolverPost(version.id, { nota: nota ?? '' });
    },
    onSuccess: (_, { version, paso }) => {
      setAviso(
        {
          autorizar: `Versión ${version.version} autorizada. Ya es la que toman los presupuestos nuevos.`,
          principal: `La versión ${version.version} es la que toman los presupuestos nuevos.`,
          retirar: `Versión ${version.version} retirada.`,
          devolver: `Versión ${version.version} devuelta a Costos.`,
        }[paso],
      );
      refrescar();
    },
    // Si otra persona se adelantó, lo que se ve ya no es lo que hay.
    onError: () => refrescar(),
  });

  const datos = consulta.data;
  const principal = datos?.versiones.find((v) => v.es_principal);
  const calculado = datos?.calculado_hoy;
  const seMovio = principal && calculado != null && Math.abs(Number(calculado) - Number(principal.precio_unitario)) >= 0.01;

  return (
    <Sheet titulo={datos?.clave ?? 'Concepto'} subtitulo={datos?.unidad ?? undefined} ancho={900} onCerrar={onCerrar}>
      {/* En el mismo cajón, y no en otro encima: Escape cerraría los dos. */}
      {insumo && (
        <div className="sheet__body col gap-12">
          <div className="row gap-8">
            <button type="button" className="btn btn--sm" onClick={() => setInsumo(null)}>
              ← Volver al concepto
            </button>
            <strong className="mono">{insumo.clave}</strong>
          </div>
          <HistorialDeCosto insumoId={insumo.id} />
        </div>
      )}
      <div className="sheet__body col gap-12" style={insumo ? { display: 'none' } : undefined}>
        {consulta.isLoading && <div className="text-mute text-sm">Cargando…</div>}
        {consulta.error && <ErrorBanner mensaje={consulta.error.message} />}
        {decidir.error && <ErrorBanner mensaje={decidir.error.message} />}
        {aviso && (
          <div className="text-sm" role="status">
            {aviso}
          </div>
        )}
        {datos && editando !== null && (
          <EditorDePrecio
            concepto={datos}
            version={editando === 'primera' ? null : editando}
            principal={principal}
            autoriza={puedeAutorizar(rol)}
            catalogo={catalogo}
            onCancelar={() => setEditando(null)}
            onGuardado={(texto) => {
              setEditando(null);
              setAviso(texto);
              refrescar();
            }}
          />
        )}
        {datos && editando === null && (
          <>
            <p className="text-sm">{datos.descripcion}</p>
            {seMovio && (
              <p className="text-sm">
                Con los costos de hoy, la matriz da <strong className="mono">{fmtMXN(calculado)}</strong>; el precio que rige es{' '}
                <span className="mono">{fmtMXN(principal.precio_unitario)}</span>.
              </p>
            )}
            {datos.versiones.length === 0 && (
              <div className="col gap-8" style={{ alignItems: 'flex-start' }}>
                <span className="text-sm text-mute">Este concepto no tiene precio todavía.</span>
                {rol === 'proyectos' && <PedirPrecio conceptoId={conceptoId} />}
                {puedePreparar(rol) && (
                  <button type="button" className="btn btn--sm btn--primary" onClick={() => setEditando('primera')}>
                    Preparar su precio
                  </button>
                )}
              </div>
            )}
            {datos.versiones.map((v) => (
              <TarjetaDeVersion
                key={v.id}
                version={v}
                principal={principal}
                rol={rol}
                ocupado={decidir.isPending}
                onEditar={() => {
                  setAviso(null);
                  setEditando(v);
                }}
                onPaso={(paso, nota) => {
                  setAviso(null);
                  decidir.mutate({ version: v, paso, nota });
                }}
                onHistorial={setInsumo}
              />
            ))}
          </>
        )}
      </div>
    </Sheet>
  );
}

function TarjetaDeVersion({
  version: v,
  principal,
  rol,
  ocupado,
  onEditar,
  onPaso,
  onHistorial,
}: {
  readonly version: VersionDelCatalogoRespuesta;
  readonly principal: VersionDelCatalogoRespuesta | undefined;
  readonly rol: Rol;
  readonly ocupado: boolean;
  readonly onEditar: () => void;
  readonly onPaso: (paso: Paso, nota?: string) => void;
  readonly onHistorial: (insumo: InsumoElegido) => void;
}) {
  const [verMatriz, setVerMatriz] = useState(v.es_principal || v.estado === 'por_autorizar');
  const [nota, setNota] = useState<string | null>(null);
  const estado = estadoDeVersion(v);
  const heredado = v.estado === 'precio_por_actualizar';
  const pct = v.es_principal || heredado || v.estado === 'retirada' ? null : diferenciaPct(v.precio_unitario, principal?.precio_unitario);
  const autoriza = puedeAutorizar(rol);

  return (
    <section className="card" aria-label={`Versión ${v.version}`}>
      <div className="card__body col gap-8">
        <div className="row gap-8" style={{ alignItems: 'center', flexWrap: 'wrap' }}>
          <strong>Versión {v.version}</strong>
          <span className={`badge badge--${estado.tono}`}>{estado.etiqueta}</span>
          {v.elemento_clave && <span className="text-xs text-mute">Elemento {v.elemento_clave}</span>}
          <span style={{ marginLeft: 'auto' }}>
            <span className="mono">{Number(v.precio_unitario) > 0 ? fmtMXN(v.precio_unitario) : 'Sin precio'}</span>
            {pct !== null && (
              <span className="text-xs text-mute">
                {' '}
                {pct > 0 ? '+' : ''}
                {pct.toFixed(1)} % contra la principal
              </span>
            )}
          </span>
        </div>

        {v.motivo && <span className="text-sm">{v.motivo}</span>}
        {v.motivo_precio && <span className="text-sm">{v.motivo_precio}</span>}
        {heredado && <span className="text-sm">Cambió el elemento y este precio es el de antes. Falta que Costos lo revise.</span>}
        {v.nota && (
          <span className="text-sm">
            <strong>Control de obra la devolvió:</strong> {v.nota}
          </span>
        )}
        <span className="text-xs text-mute">
          {v.precio_destajo != null && <>Destajo {fmtMXN(v.precio_destajo)} · </>}
          {v.propuesta_por && <>Preparó {v.propuesta_por} · </>}
          {v.autorizada_por && <>Autorizó {v.autorizada_por} · </>}
          {fmtFecha(v.autorizada_en ?? v.propuesta_en ?? v.vigente_desde)}
        </span>

        {v.cambios.length > 0 && v.estado !== 'retirada' && !heredado && <Cambios cambios={v.cambios} />}

        <div className="row gap-8" style={{ flexWrap: 'wrap' }}>
          <button type="button" className="btn btn--sm" aria-expanded={verMatriz} onClick={() => setVerMatriz(!verMatriz)}>
            {verMatriz ? 'Ocultar matriz' : 'Ver matriz'}
          </button>
          {puedePreparar(rol) && (
            <button type="button" className="btn btn--sm" disabled={ocupado} onClick={onEditar}>
              {v.estado === 'activa' || v.estado === 'retirada' ? 'Preparar un precio nuevo' : 'Preparar el precio'}
            </button>
          )}
          {autoriza && v.estado === 'por_autorizar' && nota === null && (
            <>
              <button type="button" className="btn btn--sm btn--primary" disabled={ocupado} onClick={() => onPaso('autorizar')}>
                Autorizar
              </button>
              <button type="button" className="btn btn--sm" disabled={ocupado} onClick={() => setNota('')}>
                Devolver
              </button>
            </>
          )}
          {autoriza && v.estado === 'activa' && !v.es_principal && (
            <button type="button" className="btn btn--sm" disabled={ocupado} onClick={() => onPaso('principal')}>
              Usar como principal
            </button>
          )}
          {autoriza && !v.es_principal && v.estado !== 'retirada' && v.estado !== 'por_autorizar' && (
            <button type="button" className="btn btn--sm btn--ghost" disabled={ocupado} onClick={() => onPaso('retirar')}>
              Retirar
            </button>
          )}
        </div>

        {nota !== null && (
          <form
            className="col gap-8"
            onSubmit={(e) => {
              e.preventDefault();
              onPaso('devolver', nota.trim());
              setNota(null);
            }}
          >
            <label className="field">
              <span className="field__label">Qué hay que corregir</span>
              <textarea className="textarea" rows={2} maxLength={500} value={nota} onChange={(e) => setNota(e.target.value)} />
            </label>
            <div className="row gap-8">
              <button type="submit" className="btn btn--sm btn--primary" disabled={nota.trim().length < 3}>
                Devolver a Costos
              </button>
              <button type="button" className="btn btn--sm" onClick={() => setNota(null)}>
                Cancelar
              </button>
            </div>
          </form>
        )}

        {verMatriz && <Matriz version={v} onHistorial={onHistorial} />}
        {verMatriz && v.renglones != null && v.renglones.length > 0 && Number(v.precio_unitario) > 0 && (
          <div className="field">
            <span className="field__label">Análisis de su precio</span>
            <PdfOExcel pedir={(formato) => pedirAnalisis(v.id, { formato })} />
          </div>
        )}
      </div>
    </section>
  );
}

const ACCION: Record<string, string> = { agregado: 'Entra', quitado: 'Sale', cambiado: 'Cambia' };

function Cambios({ cambios }: { readonly cambios: readonly CambioDeRenglonRespuesta[] }) {
  return (
    <ul className="text-sm" style={{ margin: 0, paddingLeft: 18 }} aria-label="Cambios contra la principal">
      {cambios.map((c, i) => (
        <li key={`${c.clave}-${i}`}>
          {ACCION[c.accion] ?? c.accion} <span className="mono">{c.clave}</span>
          {c.accion === 'cambiado' && c.cantidad_antes !== c.cantidad_despues && (
            <>
              : cantidad {cantidad(c.cantidad_antes)} → {cantidad(c.cantidad_despues)}
            </>
          )}
          {c.accion === 'cambiado' && c.costo_antes !== c.costo_despues && (
            <>
              {c.cantidad_antes !== c.cantidad_despues ? ', ' : ': '}costo {c.costo_antes == null ? 'sin precio' : fmtMXN(c.costo_antes)} →{' '}
              {c.costo_despues == null ? 'sin precio' : fmtMXN(c.costo_despues)}
            </>
          )}
        </li>
      ))}
    </ul>
  );
}

/** Los rendimientos llevan hasta seis decimales: con dos, 0.0035 se leería como cero. */
function cantidad(valor: string | null | undefined): string {
  return valor == null ? '—' : Number(valor).toLocaleString('es-MX', { maximumFractionDigits: 6 });
}

function Matriz({ version: v, onHistorial }: { readonly version: VersionDelCatalogoRespuesta; readonly onHistorial: (insumo: InsumoElegido) => void }) {
  if (v.renglones == null) {
    return <span className="text-sm text-mute">Esta versión no guardó su matriz.</span>;
  }
  if (v.renglones.length === 0) {
    return <span className="text-sm text-mute">Precio capturado, sin matriz.</span>;
  }
  return (
    <div className="table-scroll">
      <table className="table">
        <thead>
          <tr>
            <th>Insumo o matriz</th>
            <th>Unidad</th>
            <th className="is-num">Cantidad</th>
            <th className="is-num">Costo</th>
            <th className="is-num">Importe</th>
          </tr>
        </thead>
        <tbody>
          {v.renglones.map((r, i) => (
            <tr key={`${r.clave}-${i}`}>
              <td>
                <span className="mono text-sm">{r.clave}</span>
                <div className="text-xs text-mute">{r.descripcion}</div>
              </td>
              <td className="text-sm">{r.unidad ?? '—'}</td>
              <td className="is-num mono">{cantidad(r.cantidad)}</td>
              <td className="is-num mono">
                {r.insumo_id && <BotonDeHistorial clave={r.clave} onClick={() => onHistorial({ id: r.insumo_id!, clave: r.clave })} />}{' '}
                {r.costo_unitario == null ? 'Sin precio' : fmtMXN(r.costo_unitario)}
              </td>
              <td className="is-num mono">{r.importe == null ? '—' : `$${fmtNum(r.importe)}`}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
