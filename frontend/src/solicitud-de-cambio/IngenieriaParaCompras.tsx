/**
 * Ingeniería para compras de una solicitud de cambio (S4, D-660).
 *
 * Al autorizar, el servidor calcula la ingeniería de **lo adicional** —el delta
 * autorizado, no la cantidad total— y deja dos salidas que se ven aquí:
 *
 *  1. **Lista de insumos** (materiales, mano de obra, equipo) de cada línea autorizada:
 *     la composición vigente del concepto × lo que se agrega. Lo fuera de catálogo no
 *     tiene composición: sale con su concepto e importe, sin inventar insumos.
 *  2. **Requisición por proveedor**: los materiales agrupados por el proveedor sugerido
 *     del catálogo (sin proveedor, su propio grupo). Es un borrador con folio por obra;
 *     no escribe en ningún ERP.
 *
 * Se bajan a CSV (uno por vista) o a un solo Excel con las hojas «Insumos» y «Requisiciones»: la lista
 * para compras es solo descarga mientras no haya catálogo de proveedores ni rol de Compras. Es el
 * puente hacia el ERP externo (S6).
 *
 * Sin reglas de negocio: todo viene calculado del servidor.
 */

import { useState } from 'react';

import {
  ingenieriaEnExcelApiV1SolicitudesCambioSolicitudIdIngenieriaIngenieriaXlsxGet,
  insumosEnCsvApiV1SolicitudesCambioSolicitudIdIngenieriaInsumosCsvGet,
  requisicionesEnCsvApiV1SolicitudesCambioSolicitudIdIngenieriaRequisicionesCsvGet,
  useIngenieriaDeLaSolicitudApiV1SolicitudesCambioSolicitudIdIngenieriaGet,
  useRecalcularIngenieriaApiV1SolicitudesCambioSolicitudIdIngenieriaRecalcularPost,
} from '@/api/generado/ingenieria-de-solicitud/ingenieria-de-solicitud';
import type { IngenieriaDeSolicitudRespuesta } from '@/api/generado/modelo';
import { guardarArchivo, type ArchivoDescargado, type ErrorApi } from '@/api/cliente';
import { ErrorBanner } from '@/lib/ErrorBanner';
import { useClavesPorRecurso } from '@/lib/idempotencia';
import { fmtMXN, fmtNum } from '@/lib/formato';

import {
  etiquetaMotivoSinInsumos,
  etiquetaProveedor,
  etiquetaTipoDeInsumo,
} from './reglas';

type Vista = 'insumos' | 'requisiciones';

export function IngenieriaParaCompras({
  solicitudId,
  puedeRecalcular,
}: {
  readonly solicitudId: string;
  readonly puedeRecalcular: boolean;
}) {
  const idempotente = useClavesPorRecurso();
  const [vista, setVista] = useState<Vista>('insumos');
  const [error, setError] = useState<string | null>(null);
  const [bajando, setBajando] = useState<Vista | 'excel' | null>(null);

  const consulta = useIngenieriaDeLaSolicitudApiV1SolicitudesCambioSolicitudIdIngenieriaGet<
    IngenieriaDeSolicitudRespuesta,
    ErrorApi
  >(solicitudId);
  const recalcular =
    useRecalcularIngenieriaApiV1SolicitudesCambioSolicitudIdIngenieriaRecalcularPost<ErrorApi>({
      mutation: {
        onSuccess: () => {
          setError(null);
          void consulta.refetch();
        },
        onError: (err) => setError(err.message),
      },
      ...idempotente,
    });

  async function bajar(cual: Vista | 'excel') {
    setBajando(cual);
    setError(null);
    try {
      // Una descarga no es estado del servidor que haya que cachear: sin `useQuery`.
      const archivo = (await (cual === 'excel'
        ? ingenieriaEnExcelApiV1SolicitudesCambioSolicitudIdIngenieriaIngenieriaXlsxGet(solicitudId)
        : cual === 'insumos'
          ? insumosEnCsvApiV1SolicitudesCambioSolicitudIdIngenieriaInsumosCsvGet(solicitudId)
          : requisicionesEnCsvApiV1SolicitudesCambioSolicitudIdIngenieriaRequisicionesCsvGet(
              solicitudId,
            ))) as unknown as ArchivoDescargado;
      guardarArchivo(archivo);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'No se pudo bajar el archivo.');
    } finally {
      setBajando(null);
    }
  }

  if (consulta.isLoading) {
    return <span className="text-mute text-xs">Cargando la ingeniería para compras…</span>;
  }
  if (consulta.error) return <ErrorBanner mensaje={consulta.error.message} />;
  const ing = consulta.data;
  if (!ing) return null;

  const vigentes = ing.requisiciones.filter((r) => r.estatus !== 'anulada');
  const sinNada = ing.insumos.length === 0 && ing.lineas_sin_insumos.length === 0;

  return (
    <div className="col gap-2" data-testid="ingenieria-para-compras">
      <div className="row gap-8" style={{ alignItems: 'center', flexWrap: 'wrap' }}>
        <strong className="text-sm">Ingeniería para compras</strong>
        <span className="text-mute text-xs">
          Solo lo adicional autorizado (el delta), con la composición vigente del concepto. No
          escribe en ningún ERP.
        </span>
      </div>

      {error && <ErrorBanner mensaje={error} />}

      <div className="row gap-8" style={{ alignItems: 'center', flexWrap: 'wrap' }}>
        <div className="tabs" role="tablist" aria-label="Ingeniería para compras">
          <button
            type="button"
            role="tab"
            aria-selected={vista === 'insumos'}
            className={`tabs__tab${vista === 'insumos' ? ' is-active' : ''}`}
            data-testid="ingenieria-tab-insumos"
            onClick={() => setVista('insumos')}
          >
            Lista de insumos ({ing.insumos.length})
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={vista === 'requisiciones'}
            className={`tabs__tab${vista === 'requisiciones' ? ' is-active' : ''}`}
            data-testid="ingenieria-tab-requisiciones"
            onClick={() => setVista('requisiciones')}
          >
            Requisición por proveedor ({vigentes.length})
          </button>
        </div>
        <button
          type="button"
          className="btn btn--ghost btn--sm"
          data-testid="ingenieria-csv"
          disabled={bajando !== null}
          onClick={() => void bajar(vista)}
        >
          {bajando
            ? 'Descargando…'
            : vista === 'insumos'
              ? 'Descargar insumos (CSV)'
              : 'Descargar requisiciones (CSV)'}
        </button>
        <button
          type="button"
          className="btn btn--ghost btn--sm"
          data-testid="ingenieria-excel"
          disabled={bajando !== null}
          onClick={() => void bajar('excel')}
        >
          {bajando === 'excel' ? 'Descargando…' : 'Descargar Excel (insumos y requisiciones)'}
        </button>
        {puedeRecalcular && (
          <button
            type="button"
            className="btn btn--ghost btn--sm"
            data-testid="ingenieria-recalcular"
            disabled={recalcular.isPending}
            onClick={() => recalcular.mutate({ solicitudId })}
          >
            {recalcular.isPending ? 'Recalculando…' : 'Recalcular'}
          </button>
        )}
      </div>

      {sinNada && (
        <div className="text-mute text-xs">
          Ninguna línea autorizada produce insumos ni importe fuera de catálogo.
        </div>
      )}

      {vista === 'insumos' ? <ListaDeInsumos ing={ing} /> : <Requisiciones ing={ing} />}
    </div>
  );
}

function ListaDeInsumos({ ing }: { readonly ing: IngenieriaDeSolicitudRespuesta }) {
  return (
    <div className="col gap-2">
      {ing.insumos.length > 0 && (
        <div className="table-wrap">
          <div className="table-scroll">
            <table className="table" data-testid="lista-de-insumos" style={{ minWidth: 'max-content' }}>
              <thead>
                <tr>
                  <th>Línea</th>
                  <th>Tipo</th>
                  <th>Clave</th>
                  <th>Insumo</th>
                  <th>Unidad</th>
                  <th className="is-num">Por unidad</th>
                  <th className="is-num">Cantidad adicional</th>
                  <th>Proveedor</th>
                  <th className="is-num">Costo</th>
                  <th className="is-num">Importe</th>
                </tr>
              </thead>
              <tbody>
                {ing.insumos.map((i) => (
                  <tr key={`${i.linea_id}-${i.insumo_clave}`} data-testid="fila-de-insumo">
                    <td className="tnum">{(i.orden ?? 0) + 1}</td>
                    <td>
                      <span className="badge badge--outline">{etiquetaTipoDeInsumo(i.tipo)}</span>
                    </td>
                    <td className="mono text-xs">{i.insumo_clave}</td>
                    <td>{i.descripcion}</td>
                    <td className="text-xs">{i.unidad ?? '—'}</td>
                    <td className="is-num tnum">{fmtNum(i.cantidad_por_unidad)}</td>
                    <td className="is-num tnum">{fmtNum(i.cantidad)}</td>
                    <td className="text-xs">
                      {i.tipo === 'material' ? etiquetaProveedor(i.proveedor) : '—'}
                    </td>
                    <td className="is-num tnum">{fmtMXN(i.costo_unitario)}</td>
                    <td className="is-num tnum">{fmtMXN(i.importe)}</td>
                  </tr>
                ))}
              </tbody>
              <tfoot>
                <tr>
                  <td colSpan={9} className="text-xs text-mute">
                    Total de los insumos de lo adicional
                  </td>
                  <td className="is-num tnum" data-testid="total-de-insumos">
                    {fmtMXN(ing.importe_insumos)}
                  </td>
                </tr>
              </tfoot>
            </table>
          </div>
        </div>
      )}
      {ing.lineas_sin_insumos.map((s) => (
        <div key={s.linea_id} className="text-xs" data-testid="linea-sin-insumos">
          <span className="badge badge--warn">Sin insumos</span> {s.descripcion ?? '—'}
          {s.cantidad_adicional && Number(s.cantidad_adicional) > 0 && (
            <>
              {' '}
              · {fmtNum(s.cantidad_adicional)} {s.unidad ?? ''}
            </>
          )}
          {s.motivo === 'fuera_de_catalogo' && <> · importe {fmtMXN(s.importe)}</>}
          <span className="text-mute"> — {etiquetaMotivoSinInsumos(s.motivo)}</span>
        </div>
      ))}
    </div>
  );
}

function Requisiciones({ ing }: { readonly ing: IngenieriaDeSolicitudRespuesta }) {
  if (ing.requisiciones.length === 0) {
    return (
      <div className="text-mute text-xs">
        Sin materiales que pedir: ninguna línea autorizada trae materiales.
      </div>
    );
  }
  return (
    <div className="col gap-2">
      {ing.requisiciones.map((r) => (
        <div key={r.id} className="col gap-2" data-testid="requisicion">
          <div className="row gap-8" style={{ alignItems: 'center', flexWrap: 'wrap' }}>
            <span className="mono text-sm" data-testid="folio-de-requisicion">
              {r.folio_texto}
            </span>
            <strong className="text-sm">{etiquetaProveedor(r.proveedor)}</strong>
            <span className={`badge badge--${r.estatus === 'borrador' ? 'info' : 'outline'}`}>
              {r.estatus === 'borrador' ? 'Borrador' : 'Anulada'}
            </span>
            {r.orden_cambio && <span className="text-mute text-xs">OC {r.orden_cambio}</span>}
            <span className="text-mute text-xs tnum">{fmtMXN(r.importe)}</span>
          </div>
          {r.renglones.length > 0 && (
            <div className="table-wrap">
              <div className="table-scroll">
                <table className="table" style={{ minWidth: 'max-content' }}>
                  <thead>
                    <tr>
                      <th>Clave</th>
                      <th>Material</th>
                      <th>Unidad</th>
                      <th className="is-num">Cantidad</th>
                      <th className="is-num">Costo</th>
                      <th className="is-num">Importe</th>
                    </tr>
                  </thead>
                  <tbody>
                    {r.renglones.map((x) => (
                      <tr key={x.insumo_clave} data-testid="renglon-de-requisicion">
                        <td className="mono text-xs">{x.insumo_clave}</td>
                        <td>{x.descripcion}</td>
                        <td className="text-xs">{x.unidad ?? '—'}</td>
                        <td className="is-num tnum">{fmtNum(x.cantidad)}</td>
                        <td className="is-num tnum">{fmtMXN(x.costo_unitario)}</td>
                        <td className="is-num tnum">{fmtMXN(x.importe)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      ))}
    </div>
  );
}
