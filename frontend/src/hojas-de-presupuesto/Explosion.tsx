/** Los insumos que lleva la hoja (0226), a costo directo y con la matriz de la versión con que se presupuestó cada renglón. */

import { Download } from 'lucide-react';
import { useState } from 'react';

import type { ErrorApi } from '@/api/cliente';
import { useExplosionDeHojaApiV1HojasDePresupuestoHojaIdExplosionGet } from '@/api/generado/hojas-de-presupuesto/hojas-de-presupuesto';
import type { ExplosionDeHojaRespuesta, HojaRespuesta } from '@/api/generado/modelo';
import { BotonDeHistorial, HistorialDeInsumo } from '@/catalogos/HistorialDeCosto';
import { descargarCsv } from '@/lib/csv';
import { ErrorBanner } from '@/lib/ErrorBanner';
import { fmtMXN } from '@/lib/formato';
import { CATEGORIAS, explosionACsv, fmtCantidad, porCategoria } from './reglas';

export function Explosion({ hoja }: { readonly hoja: HojaRespuesta }) {
  const [texto, setTexto] = useState('');
  const [insumo, setInsumo] = useState<{ id: string; clave: string } | null>(null);
  const consulta = useExplosionDeHojaApiV1HojasDePresupuestoHojaIdExplosionGet<ExplosionDeHojaRespuesta, ErrorApi>(hoja.id);
  if (consulta.error) return <ErrorBanner mensaje={consulta.error.message} />;
  const e = consulta.data;
  if (!e) return <div className="text-mute text-sm">Cargando…</div>;
  const buscado = texto.trim().toLowerCase();
  const filas = e.insumos.filter((i) => `${i.clave} ${i.descripcion ?? ''}`.toLowerCase().includes(buscado));
  const sinCosto = e.insumos.filter((i) => i.costo == null).length;

  return (
    <div className="col gap-12">
      <div className="row gap-12" style={{ flexWrap: 'wrap' }}>
        {porCategoria(e.insumos).map(({ categoria, importe }) => (
          <div key={categoria} className="card" style={{ minWidth: 150 }}>
            <div className="card__body col gap-2">
              <span className="text-xs text-mute">{CATEGORIAS[categoria]}</span>
              <strong className="mono">{fmtMXN(importe)}</strong>
            </div>
          </div>
        ))}
      </div>
      {sinCosto > 0 && (
        <p className="text-sm">
          <span className="badge badge--danger">{sinCosto} sin costo</span> No suman al importe.
        </p>
      )}
      {Math.abs(Number(e.diferencia)) >= 0.01 && (
        <p className="text-sm text-mute">
          La explosión suma {fmtMXN(e.total)} y el costo directo es {fmtMXN(e.costo_directo)}. La diferencia de {fmtMXN(e.diferencia)} viene de
          precios capturados a mano, matrices internas que cambiaron después o redondeo.
        </p>
      )}
      <div>
        <div className="filterbar">
          <input type="search" className="input" style={{ flex: 1 }} aria-label="Buscar insumo" placeholder="Buscar por clave o descripción" value={texto} onChange={(ev) => setTexto(ev.target.value)} />
          <button
            type="button"
            className="btn btn--sm"
            disabled={e.insumos.length + e.sin_desglose.length === 0}
            onClick={() => descargarCsv(`${hoja.folio}-insumos.csv`, explosionACsv(e))}
          >
            <Download size={14} aria-hidden /> Exportar insumos
          </button>
        </div>
        <div className="table-wrap">
          <div className="table-scroll">
            <table className="table" aria-label="Insumos de la hoja">
              <thead>
                <tr>
                  <th>Clave</th>
                  <th>Insumo</th>
                  <th>Tipo</th>
                  <th>Unidad</th>
                  <th className="is-num">Cantidad</th>
                  <th className="is-num">Costo</th>
                  <th className="is-num">Importe</th>
                  <th className="is-num">Conceptos</th>
                </tr>
              </thead>
              <tbody>
                {filas.length === 0 && (
                  <tr>
                    <td colSpan={8} className="text-mute text-sm">
                      {e.insumos.length === 0 ? 'Ningún concepto de la hoja tiene matriz con insumos.' : 'Ninguno coincide.'}
                    </td>
                  </tr>
                )}
                {filas.map((i) => (
                  <tr key={i.clave}>
                    <td className="is-key">{i.clave}</td>
                    <td className="text-sm">{i.descripcion ?? '—'}</td>
                    <td className="text-sm">{CATEGORIAS[i.categoria]}</td>
                    <td className="text-sm">{i.unidad ?? '—'}</td>
                    <td className="is-num mono">{fmtCantidad(i.cantidad)}</td>
                    <td className="is-num mono">
                      {i.insumo_id && <BotonDeHistorial clave={i.clave} onClick={() => setInsumo({ id: i.insumo_id!, clave: i.clave })} />}{' '}
                      {i.costo == null ? <span className="badge badge--danger">Sin costo</span> : fmtMXN(i.costo)}
                      {i.varios_costos && <div className="text-xs text-mute">promedio</div>}
                    </td>
                    <td className="is-num mono">{i.costo == null ? '—' : fmtMXN(i.importe)}</td>
                    <td className="is-num mono">{i.conceptos}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>
      {e.sin_desglose.length > 0 && (
        <div className="table-wrap">
          <div className="table-scroll">
            <table className="table" aria-label="Conceptos sin desglosar">
              <thead>
                <tr>
                  <th>Sin desglosar</th>
                  <th>Por qué</th>
                  <th className="is-num">Cantidad</th>
                  <th className="is-num">Importe</th>
                </tr>
              </thead>
              <tbody>
                {e.sin_desglose.map((s, i) => (
                  // La hoja puede repetir un concepto en varias partidas: solo el lugar los distingue.
                  <tr key={i}>
                    <td className="text-sm">
                      <span className="mono">{s.clave || 'Fuera de catálogo'}</span>
                      <div className="text-xs text-mute">{s.descripcion}</div>
                    </td>
                    <td className="text-sm">{s.motivo}</td>
                    <td className="is-num mono">{fmtCantidad(s.cantidad)}</td>
                    <td className="is-num mono">{s.importe == null ? '—' : fmtMXN(s.importe)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
      {insumo && <HistorialDeInsumo insumo={insumo} onCerrar={() => setInsumo(null)} />}
    </div>
  );
}
