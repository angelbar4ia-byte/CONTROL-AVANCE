/**
 * El historial del presupuesto: qué cambió en cada versión y contra cuál se compara esta obra.
 *
 * Una versión nueva no cambia la obra sola: conserva la que tenía al generarse. Control de obra la
 * pasa a otra desde aquí. En una obra con árbol propio la versión se activa en el cuantificador.
 */

import { useMutation } from '@tanstack/react-query';
import { useState } from 'react';

import type { ErrorApi } from '@/api/cliente';
import type {
  ComparacionDeVersionesRespuesta,
  PresupuestoRespuesta,
  VersionRespuesta,
} from '@/api/generado/modelo';
import {
  elegirPresupuestoDeObraApiV1ObrasObraIdPresupuestoPut,
  useCambiosDeVersionApiV1PresupuestosPresupuestoIdCambiosGet,
  useVersionesDePresupuestoApiV1PrototiposPrototipoIdPresupuestosGet,
} from '@/api/generado/presupuesto/presupuesto';
import { ErrorBanner } from '@/lib/ErrorBanner';
import { fmtFecha, fmtMXN, fmtNum } from '@/lib/formato';
import { etiquetaCambio } from './reglas';

interface Props {
  readonly obraId: string;
  readonly presupuesto: PresupuestoRespuesta;
  readonly puedeElegir: boolean;
  readonly onElegida: () => void;
}

export function PestanaVersiones({ obraId, presupuesto, puedeElegir, onElegida }: Props) {
  const [abierta, setAbierta] = useState<string | null>(null);
  const versiones = useVersionesDePresupuestoApiV1PrototiposPrototipoIdPresupuestosGet<
    VersionRespuesta[],
    ErrorApi
  >(presupuesto.prototipo_id);
  const elegir = useMutation<void, ErrorApi, string>({
    mutationFn: (id) =>
      elegirPresupuestoDeObraApiV1ObrasObraIdPresupuestoPut(obraId, { presupuesto_id: id }),
    onSuccess: onElegida,
  });

  if (versiones.isLoading) return <div className="text-mute text-sm">Cargando…</div>;

  return (
    <div className="col gap-8">
      {versiones.error && <ErrorBanner mensaje={versiones.error.message} />}
      {elegir.error && <ErrorBanner mensaje={elegir.error.message} />}
      {presupuesto.arbol_propio && (
        <p className="text-sm text-mute">
          Esta obra tiene su propio presupuesto. Sus versiones se activan desde el cuantificador.
        </p>
      )}
      {(versiones.data ?? []).map((v) => {
        const esLaDeLaObra = v.id === presupuesto.id;
        const borrador = v.estado === 'borrador';
        return (
          <section key={v.id} className="card" aria-label={`Versión ${v.version}`}>
            <div className="card__body col gap-8">
              <div className="row gap-8" style={{ alignItems: 'center', flexWrap: 'wrap' }}>
                <strong>Versión {v.version}</strong>
                {esLaDeLaObra && <span className="badge badge--ok">La de esta obra</span>}
                {v.vigente && <span className="badge badge--info">Vigente</span>}
                {borrador && <span className="badge badge--warn">Borrador</span>}
                <span className="text-xs text-mute">{fmtFecha(v.created_at)}</span>
                <span className="mono" style={{ marginLeft: 'auto' }}>
                  {fmtMXN(v.monto_total)}
                </span>
              </div>
              {v.nota && <span className="text-sm">{v.nota}</span>}
              <div className="row gap-8">
                <button
                  type="button"
                  className="btn btn--sm"
                  aria-expanded={abierta === v.id}
                  onClick={() => setAbierta(abierta === v.id ? null : v.id)}
                >
                  {abierta === v.id ? 'Ocultar cambios' : 'Ver cambios'}
                </button>
                {puedeElegir && !presupuesto.arbol_propio && !esLaDeLaObra && !borrador && (
                  <button
                    type="button"
                    className="btn btn--sm"
                    disabled={elegir.isPending}
                    onClick={() => elegir.mutate(v.id)}
                  >
                    Usar en esta obra
                  </button>
                )}
              </div>
              {abierta === v.id && <Cambios presupuestoId={v.id} />}
            </div>
          </section>
        );
      })}
    </div>
  );
}

function Cambios({ presupuestoId }: { readonly presupuestoId: string }) {
  const consulta = useCambiosDeVersionApiV1PresupuestosPresupuestoIdCambiosGet<
    ComparacionDeVersionesRespuesta,
    ErrorApi
  >(presupuestoId);
  if (consulta.isLoading) return <div className="text-mute text-sm">Comparando…</div>;
  if (consulta.error) return <ErrorBanner mensaje={consulta.error.message} />;
  const datos = consulta.data;
  if (!datos) return null;
  if (datos.version_base == null) {
    return <p className="text-sm text-mute">Es la primera versión: no hay una anterior con la cual compararla.</p>;
  }
  if (datos.cambios.length === 0) {
    return <p className="text-sm text-mute">Sin cambios contra la versión {datos.version_base}.</p>;
  }
  return (
    <div className="table-scroll" style={{ maxHeight: 300 }}>
      <table className="table">
        <caption className="text-xs text-mute" style={{ textAlign: 'left' }}>
          Contra la versión {datos.version_base}: {conSigno(Number(datos.monto) - Number(datos.monto_base))}
        </caption>
        <thead>
          <tr>
            <th>Concepto</th>
            <th>Cambio</th>
            <th className="is-num">Cantidad</th>
            <th className="is-num">Diferencia</th>
          </tr>
        </thead>
        <tbody>
          {datos.cambios.map((c) => (
            <tr key={`${c.concepto_clave ?? ''}|${c.concepto_descripcion ?? ''}`}>
              <td>
                <div className="col gap-2">
                  <span>{c.concepto_descripcion ?? 'Sin concepto'}</span>
                  <span className="text-xs text-mute mono">{c.concepto_clave ?? ''}</span>
                </div>
              </td>
              <td className="text-sm">{etiquetaCambio(c.tipo)}</td>
              <td className="is-num mono">
                {c.cantidad_antes == null ? '—' : fmtNum(c.cantidad_antes)} →{' '}
                {c.cantidad_despues == null ? '—' : fmtNum(c.cantidad_despues)} {c.unidad_clave ?? ''}
              </td>
              <td className="is-num mono">{conSigno(Number(c.diferencia))}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function conSigno(valor: number): string {
  return `${valor > 0 ? '+' : ''}${fmtMXN(valor)}`;
}
