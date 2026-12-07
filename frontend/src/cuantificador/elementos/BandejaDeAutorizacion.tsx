/**
 * La bandeja de autorización (flujo único de conceptos nuevos, fase 1.4). El Cuantificador propone; aquí Control de obra revisa cada concepto nuevo
 * pendiente y lo autoriza (se da de alta en el catálogo con su clave definitiva: la siguiente libre del capítulo elegido) o lo rechaza con su motivo.
 * Costos y los demás roles que proponen ven la bandeja, sin botones.
 */

import { useState } from 'react';

import type { ErrorApi } from '@/api/cliente';
import {
  useAutorizarPropuestaApiV1PropuestasDeEstructuraPropuestaIdAutorizarPost,
  useBandejaDeAutorizacionApiV1PropuestasDeEstructuraBandejaGet,
  useCapitulosDelCatalogoApiV1PropuestasDeEstructuraCapitulosGet,
  useRechazarPropuestaApiV1PropuestasDeEstructuraPropuestaIdRechazarPost,
} from '@/api/generado/biblioteca-de-elementos/biblioteca-de-elementos';
import type { PropuestaDeEstructura } from '@/api/generado/modelo';
import { queryClient } from '@/app/queryClient';

interface Props {
  readonly rol?: string | null;
}

const ROLES_QUE_VEN = new Set(['control_obra', 'costos']);

export function BandejaDeAutorizacion({ rol }: Props) {
  const ve = rol != null && ROLES_QUE_VEN.has(rol);
  const bandeja = useBandejaDeAutorizacionApiV1PropuestasDeEstructuraBandejaGet(
    { estado: 'pendiente' },
    { query: { enabled: ve, staleTime: 5_000 } },
  );
  const capitulos = useCapitulosDelCatalogoApiV1PropuestasDeEstructuraCapitulosGet({ query: { enabled: ve, staleTime: 30_000 } });
  const autorizar = useAutorizarPropuestaApiV1PropuestasDeEstructuraPropuestaIdAutorizarPost<ErrorApi>();
  const rechazar = useRechazarPropuestaApiV1PropuestasDeEstructuraPropuestaIdRechazarPost<ErrorApi>();
  const [capituloElegido, setCapituloElegido] = useState<Record<string, string>>({});
  const [aviso, setAviso] = useState<string | null>(null);
  if (!ve) return null;

  const puedeDecidir = rol === 'control_obra';
  const pendientes = (bandeja.data ?? []).filter((p) => p.clase === 'concepto_nuevo');
  const recargar = () => queryClient.invalidateQueries();
  const fallo = (e: unknown, texto: string) => setAviso(e instanceof Error ? e.message : texto);

  const hayCapitulo = (prefijo: string) => (capitulos.data ?? []).some((c) => c.prefijo === prefijo);
  const prefijoDe = (p: PropuestaDeEstructura) => {
    const propio = capituloElegido[p.id] ?? p.prefijo ?? '';
    return hayCapitulo(propio) ? propio : '';
  };
  const claveQueRecibiria = (p: PropuestaDeEstructura) => (capitulos.data ?? []).find((c) => c.prefijo === prefijoDe(p))?.siguiente_clave;

  return (
    <section className="bandeja-autorizacion" aria-label="Bandeja de autorización" data-pendientes={pendientes.length}>
      <div className="row" style={{ gap: 6, alignItems: 'center', justifyContent: 'space-between' }}>
        <strong className="text-sm">Bandeja de autorización</strong>
        <span className={pendientes.length > 0 ? 'badge badge--warn' : 'badge badge--outline'}>{pendientes.length}</span>
      </div>
      {aviso && (
        <div className="text-xs" role="alert">
          {aviso}
        </div>
      )}
      {bandeja.isLoading && <p className="text-mute text-xs">Cargando la bandeja…</p>}
      {!bandeja.isLoading && pendientes.length === 0 && <p className="text-mute text-xs">Sin conceptos nuevos por autorizar.</p>}
      <ul style={{ display: 'grid', gap: 8, padding: 0, margin: 0, listStyle: 'none' }}>
        {pendientes.map((p) => (
          <li key={p.id} className="text-sm" data-propuesta={p.id} data-concepto-propuesto={p.concepto_clave}>
            <div>
              <span className="mono">{p.concepto_clave}</span> · {p.descripcion ?? p.resumen} {p.unidad ? <span className="text-mute">({p.unidad})</span> : null}
            </div>
            <div className="text-mute text-xs">
              {p.elemento_clave ? `Para ${p.elemento_clave} · ` : ''}propuso {p.propuso_nombre ?? '—'}
            </div>
            {puedeDecidir ? (
              <div className="row" style={{ gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>
                <label className="text-xs">
                  Capítulo del catálogo
                  <select
                    aria-label={`Capítulo de ${p.concepto_clave}`}
                    value={prefijoDe(p)}
                    onChange={(e) => setCapituloElegido({ ...capituloElegido, [p.id]: e.target.value })}
                  >
                    <option value="">Elige…</option>
                    {(capitulos.data ?? []).map((c) => (
                      <option key={c.prefijo} value={c.prefijo}>
                        {c.prefijo} · siguiente {c.siguiente_clave}
                      </option>
                    ))}
                  </select>
                </label>
                {claveQueRecibiria(p) && <span className="text-xs">recibiría {claveQueRecibiria(p)}</span>}
                <button
                  type="button"
                  className="btn btn--sm"
                  disabled={prefijoDe(p) === '' || autorizar.isPending}
                  onClick={() =>
                    void autorizar
                      .mutateAsync({ propuestaId: p.id, data: { prefijo: prefijoDe(p) } })
                      .then(() => {
                        setAviso(null);
                        return recargar();
                      }, (e: unknown) => fallo(e, 'No se pudo autorizar el concepto.'))
                  }
                >
                  Autorizar
                </button>
                <button
                  type="button"
                  className="btn btn--sm"
                  disabled={rechazar.isPending}
                  onClick={() => {
                    const motivo = window.prompt('¿Por qué se rechaza? (opcional)') ?? undefined;
                    void rechazar
                      .mutateAsync({ propuestaId: p.id, data: { motivo: motivo === '' ? null : motivo } })
                      .then(() => {
                        setAviso(null);
                        return recargar();
                      }, (e: unknown) => fallo(e, 'No se pudo rechazar el concepto.'));
                  }}
                >
                  Rechazar
                </button>
              </div>
            ) : (
              <div className="text-mute text-xs">Lo autoriza Control de obra.</div>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}
