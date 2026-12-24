/** Las partidas del presupuesto de la obra, por nivel y etapa. */

import { Download } from 'lucide-react';
import { Fragment, useMemo, useState } from 'react';

import type { ErrorApi } from '@/api/cliente';
import type { PresupuestoRespuesta } from '@/api/generado/modelo';
import { descargarCsv } from '@/lib/csv';
import { fmtMXN, fmtNum } from '@/lib/formato';
import { agruparPartidas, filtrarPartidas, partidasACsv } from './reglas';

interface Props {
  readonly obraClave: string;
  readonly consulta: { isLoading: boolean; error: ErrorApi | null; data?: PresupuestoRespuesta };
}

export function PestanaPartidas({ obraClave, consulta }: Props) {
  const [texto, setTexto] = useState('');
  const presupuesto = consulta.data;
  const visibles = useMemo(() => filtrarPartidas(presupuesto?.partidas ?? [], texto), [presupuesto, texto]);
  const grupos = useMemo(() => agruparPartidas(visibles), [visibles]);

  if (consulta.isLoading) return <div className="text-mute text-sm">Cargando…</div>;
  if (!presupuesto) return null;

  return (
    <div className="col gap-8">
      <div className="row gap-8" style={{ alignItems: 'center', flexWrap: 'wrap' }}>
        <input
          type="search"
          className="input"
          style={{ flex: 1, minWidth: 180 }}
          placeholder="Buscar concepto, nivel o etapa"
          aria-label="Buscar en las partidas"
          value={texto}
          onChange={(e) => setTexto(e.target.value)}
        />
        <span className="text-xs text-mute">
          {visibles.length} de {presupuesto.partidas.length} partidas
        </span>
        <button
          type="button"
          className="btn btn--sm"
          disabled={visibles.length === 0}
          onClick={() =>
            descargarCsv(`presupuesto-${obraClave}-v${presupuesto.version}.csv`, partidasACsv(visibles))
          }
        >
          <Download size={14} aria-hidden /> Exportar partidas
        </button>
      </div>
      <div className="table-scroll" style={{ maxHeight: 420 }}>
        <table className="table">
          <thead>
            <tr>
              <th>Concepto</th>
              <th className="is-num">Cantidad</th>
              <th className="is-num">Precio unitario</th>
              <th className="is-num">Importe</th>
            </tr>
          </thead>
          <tbody>
            {grupos.length === 0 && (
              <tr>
                <td colSpan={4} className="text-mute text-sm">
                  {texto === '' ? 'Esta versión no tiene partidas.' : 'Ninguna partida coincide con la búsqueda.'}
                </td>
              </tr>
            )}
            {grupos.map((grupo) => (
              <Fragment key={`${grupo.nivel}|${grupo.etapa}`}>
                <tr>
                  <th colSpan={3} scope="rowgroup" style={{ textAlign: 'left' }}>
                    {grupo.nivel} · {grupo.etapa}
                  </th>
                  <th className="is-num mono">{fmtMXN(grupo.importe)}</th>
                </tr>
                {grupo.partidas.map((p) => (
                  <tr key={p.id}>
                    <td>
                      <div className="col gap-2">
                        <span>{p.concepto_descripcion ?? 'Concepto que ya no está en el catálogo'}</span>
                        <span className="text-xs text-mute mono">{p.concepto_clave ?? ''}</span>
                      </div>
                    </td>
                    <td className="is-num mono">
                      {fmtNum(p.cantidad)} {p.unidad_clave ?? ''}
                    </td>
                    <td className="is-num mono">
                      {Number(p.precio_unitario) === 0 ? (
                        <span className="text-mute">Sin precio</span>
                      ) : (
                        fmtMXN(p.precio_unitario)
                      )}
                    </td>
                    <td className="is-num mono">{fmtMXN(p.importe)}</td>
                  </tr>
                ))}
              </Fragment>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
