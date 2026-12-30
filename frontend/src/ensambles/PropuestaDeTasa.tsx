/**
 * Lo que saldría de medir hoy la tasa de un ensamble, con todo lo que la
 * sostiene (skill `erp-parametrico` §5.7, reglas 9 y 12).
 *
 * Es una **propuesta**: nada de esto está publicado. La tasa nunca aparece sola:
 * junto a ella van su dispersión, sobre cuántos prototipos se midió, cuáles
 * entraron con qué cantidades y cuáles quedaron fuera y por qué. "Un precio
 * paramétrico sin su dispersión es un número disfrazado de certeza."
 *
 * Con menos de dos prototipos no hay dispersión que medir —con uno no es 0 %,
 * es indefinida—, así que no se pinta una tasa: se dice qué falta.
 *
 * Todo viene calculado del backend: aquí no se mide ni se descarta nada.
 */

import type { PropuestaTasaRespuesta } from '@/api/generado/modelo';
import { fmtMXN, fmtNum } from '@/lib/formato';
import { MINIMO_DE_PROTOTIPOS, etiquetaModo, etiquetaMotivoDescarte } from './reglas';

interface Props {
  readonly propuesta: PropuestaTasaRespuesta;
}

export function PropuestaDeTasa({ propuesta }: Props) {
  const { calculada, usadas, descartadas } = propuesta;

  return (
    <div className="col gap-12" data-testid="propuesta-tasa">
      {calculada != null ? (
        <div className="kpi-grid" style={{ marginBottom: 0 }}>
          <div className="kpi">
            <div className="kpi__label">Tasa</div>
            <div className="kpi__value">{fmtMXN(calculada.tasa)}</div>
            <div className="kpi__sub">por unidad del divisor</div>
          </div>
          <div className="kpi">
            <div className="kpi__label">Dispersión</div>
            <div className="kpi__value tnum">{fmtNum(calculada.dispersion)}%</div>
            <div className="kpi__sub">Sobre {calculada.n} prototipos</div>
          </div>
        </div>
      ) : (
        <div className="card" role="status" data-testid="sin-tasa">
          <div className="card__body col gap-4 text-sm">
            <strong>Todavía no hay con qué medir una tasa.</strong>
            <span>
              Entraron {usadas.length} de {propuesta.cohorte_declarada} prototipos declarados y se
              necesitan al menos {MINIMO_DE_PROTOTIPOS}: con uno solo la dispersión no es 0 %, es
              indefinida, y una tasa sin dispersión es un número disfrazado de certeza.
            </span>
          </div>
        </div>
      )}

      <section className="col gap-8" aria-label="Prototipos que entraron">
        <div className="text-sm">
          <strong>Prototipos que entraron</strong>{' '}
          <span className="text-mute">
            · cantidades {propuesta.modos_aceptados.map(etiquetaModo).join(', ').toLowerCase()}
          </span>
        </div>
        {usadas.length === 0 ? (
          <div className="text-mute text-sm">Ninguno.</div>
        ) : (
          <div className="table-wrap">
            <div className="table-scroll">
              <table className="table">
                <thead>
                  <tr>
                    <th>Prototipo</th>
                    <th className="is-num">Costo</th>
                    <th className="is-num">Divisor</th>
                    <th className="is-num">Costo ÷ divisor</th>
                  </tr>
                </thead>
                <tbody>
                  {usadas.map((u) => (
                    <tr key={u.prototipo_clave}>
                      <td className="is-key mono">
                        {u.prototipo_clave}
                        <div className="row gap-4" style={{ flexWrap: 'wrap' }}>
                          {u.modos.map((modo) => (
                            <span key={modo} className="badge badge--outline">
                              {etiquetaModo(modo)}
                            </span>
                          ))}
                        </div>
                      </td>
                      <td className="is-num">{fmtMXN(u.numerador)}</td>
                      <td className="is-num">{fmtNum(u.divisor)}</td>
                      <td className="is-num">{fmtMXN(u.razon)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </section>

      {descartadas.length > 0 && (
        <section className="col gap-8" aria-label="Prototipos que no entraron">
          <div className="text-sm">
            <strong>Prototipos que no entraron</strong>{' '}
            <span className="text-mute">· no se usaron y se dice por qué</span>
          </div>
          {descartadas.map((d) => (
            <div key={d.prototipo_clave} className="card" data-motivo={d.motivo}>
              <div className="card__header">
                <span className="mono is-key">{d.prototipo_clave}</span>
                <span className="badge badge--warn">{etiquetaMotivoDescarte(d.motivo)}</span>
              </div>
              <div className="card__body text-sm text-mute">{d.detalle}</div>
            </div>
          ))}
        </section>
      )}
    </div>
  );
}
