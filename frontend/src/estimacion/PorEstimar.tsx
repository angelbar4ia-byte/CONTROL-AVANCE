/**
 * Lo que falta por estimar: los cierres validados que ninguna estimación ha cobrado.
 *
 * Contesta antes de generar «¿qué va a entrar, y con qué modo?». Generar a ciegas era la
 * única forma de saberlo. Los importes los calcula el servidor con el mismo precio que
 * usará la estimación; aquí solo se agrupan por modo.
 */

import type { PorEstimarRespuesta } from '@/api/generado/modelo';
import { fmtFecha, fmtMXN, fmtNum, fmtSemana } from '@/lib/formato';
import { etiquetaModo, porModo } from './reglas';

export function PorEstimar({ datos }: { readonly datos: PorEstimarRespuesta }) {
  const grupos = porModo(datos.renglones);
  const rezagados = datos.renglones.filter((r) => r.rezagado).length;

  return (
    <section className="mb-8 mt-8" aria-label="Por estimar">
      <div className="row gap-8 mb-8" style={{ alignItems: 'baseline', flexWrap: 'wrap' }}>
        <strong>Por estimar</strong>
        <span className="text-mute text-sm">{fmtSemana(datos.semana, datos.anio)}</span>
        {grupos.map((g) => (
          <span key={g.modo} className="badge badge--outline">
            {etiquetaModo(g.modo)}: {g.renglones} · {fmtMXN(g.importe)}
          </span>
        ))}
      </div>
      {datos.periodo_bloqueado && (
        <p className="text-sm text-mute">
          Esta semana ya se cerró: lo que se valide ahora entra en la estimación de la siguiente.
        </p>
      )}
      {rezagados > 0 && (
        <p className="text-sm text-mute">
          {rezagados} de semanas anteriores que ninguna estimación cobró; entran en la próxima.
        </p>
      )}
      {datos.renglones.length === 0 ? (
        <p className="text-sm text-mute">No hay cierres validados pendientes de cobrar.</p>
      ) : (
        <details>
          <summary className="text-sm">Ver las {datos.renglones.length} actividades</summary>
          <div className="table-wrap mt-8">
            <div className="table-scroll">
              <table className="table">
                <thead>
                  <tr>
                    <th>Actividad</th>
                    <th>Modo</th>
                    <th className="is-num">Cantidad</th>
                    <th className="is-num">Importe</th>
                    <th>Validada</th>
                  </tr>
                </thead>
                <tbody>
                  {datos.renglones.map((r) => (
                    <tr key={r.cierre_id}>
                      <td>
                        {r.clave && <span className="mono text-xs">{r.clave} </span>}
                        {r.descripcion}{' '}
                        {r.rezagado && <span className="badge badge--warn">Rezagada</span>}
                      </td>
                      <td>{etiquetaModo(r.modo)}</td>
                      <td className="is-num tnum">
                        {fmtNum(r.cantidad)} {r.unidad ?? ''}
                      </td>
                      <td className="is-num tnum">{fmtMXN(r.importe)}</td>
                      <td className="text-xs">{fmtFecha(r.validado_en)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </details>
      )}
    </section>
  );
}
