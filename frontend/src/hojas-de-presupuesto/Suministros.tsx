/** Cuánto se necesita de cada insumo en cada periodo (0234): la explosión de la hoja, repartida con su programa. */

import { useState } from 'react';

import type { ErrorApi } from '@/api/cliente';
import type { Cada, CategoriaExplosion, SuministrosRespuesta } from '@/api/generado/modelo';
import { useSuministrosDeHojaApiV1HojasDePresupuestoHojaIdSuministrosGet } from '@/api/generado/programa-de-hoja/programa-de-hoja';
import { ErrorBanner } from '@/lib/ErrorBanner';
import { fmtMXN } from '@/lib/formato';
import { BuscarInsumo, SobreLaExplosion, TipoDeInsumo } from './PiezasDeInsumos';
import { acumulado, buscarInsumos, fmtCantidad, fmtDelPeriodo, sumaPorPeriodo } from './reglas';
import { TablaDePeriodos } from './TablaDePeriodos';

/** Con cientos de insumos y decenas de periodos son miles de celdas: se pintan los que más cuestan y los demás si se piden. */
const DE_ENTRADA = 200;

export function Suministros({ hojaId, cada }: { readonly hojaId: string; readonly cada: Cada }) {
  const [texto, setTexto] = useState('');
  const [categoria, setCategoria] = useState<CategoriaExplosion | ''>('');
  const [enPesos, setEnPesos] = useState(false);
  const [todos, setTodos] = useState(false);
  const consulta = useSuministrosDeHojaApiV1HojasDePresupuestoHojaIdSuministrosGet<SuministrosRespuesta, ErrorApi>(hojaId, { cada });
  if (consulta.error) return <ErrorBanner mensaje={consulta.error.message} />;
  const s = consulta.data;
  if (!s) return <div className="text-mute text-sm">Cargando…</div>;

  const filas = buscarInsumos(s.suministros, texto, categoria);
  const aLaVista = todos ? filas : filas.slice(0, DE_ENTRADA);
  const deTodos = filas.length === s.suministros.length;
  const sumas: [string, readonly (string | number)[]][] = deTodos
    ? [
        ['Insumos', s.de_insumos],
        ...(s.sin_desglose.length > 0 ? [['Sin desglosar', s.de_sin_desglose] as [string, string[]]] : []),
      ]
    : [[filas.length === 1 ? 'El que se ve' : `Los ${filas.length} que se ven`, sumaPorPeriodo(filas.map((i) => i.importes))]];

  return (
    <div className="col gap-12">
      <div className="text-sm text-mute">Dice cuándo se usa cada insumo, no cuándo pedirlo.</div>
      <SobreLaExplosion insumos={s.suministros} total={s.total} costoDirecto={s.costo_directo} diferencia={s.diferencia} />
      {s.sin_desglose.length > 0 && (
        <div className="text-sm">
          <span className="badge badge--warn">
            {s.sin_desglose.length} concepto{s.sin_desglose.length === 1 ? '' : 's'} sin desglosar
          </span>{' '}
          No se sabe qué insumos piden. Están al final de «Explosión de insumos».
        </div>
      )}
      <div>
        <div className="filterbar">
          <BuscarInsumo texto={texto} onTexto={setTexto} />
          <TipoDeInsumo insumos={s.suministros} categoria={categoria} onCategoria={setCategoria} />
          <div className="row gap-4" role="group" aria-label="En qué">
            {([false, true] as const).map((pesos) => (
              <button key={String(pesos)} type="button" className={`chip${enPesos === pesos ? ' is-active' : ''}`} aria-pressed={enPesos === pesos} onClick={() => setEnPesos(pesos)}>
                {pesos ? 'Importes' : 'Cantidades'}
              </button>
            ))}
          </div>
        </div>
        <TablaDePeriodos
          etiqueta="Suministros por periodo"
          fijas={[300, 150]}
          periodos={s.periodos}
          titulos={
            <>
              <th>Insumo</th>
              <th className="is-num">Total</th>
            </>
          }
          pie={
            enPesos && (
              <>
                {sumas.map(([de, montos]) => (
                  <Suma key={de} de={de} montos={montos} total={acumulado(montos).at(-1)} />
                ))}
                {deTodos && <Suma de="Acumulado" montos={acumulado(sumaPorPeriodo([s.de_insumos, s.de_sin_desglose]))} />}
              </>
            )
          }
        >
          {filas.length === 0 && (
            <tr>
              <td colSpan={2 + s.periodos.length} className="text-mute text-sm">
                {s.suministros.length === 0 ? 'Ningún concepto de la hoja tiene matriz con insumos.' : 'Ninguno coincide.'}
              </td>
            </tr>
          )}
          {aLaVista.map((i) => (
            <tr key={i.clave} aria-label={i.clave}>
              <td className="text-sm">
                <span className="mono">{i.clave}</span>
                <div className="text-xs text-mute truncate" title={i.descripcion ?? undefined}>
                  {i.descripcion ?? '—'}
                </div>
              </td>
              <td className="is-num mono">
                {!enPesos ? (
                  <>
                    {fmtCantidad(i.cantidad)} <span className="text-xs text-mute">{i.unidad}</span>
                  </>
                ) : i.costo == null ? (
                  <span className="badge badge--danger">Sin costo</span>
                ) : (
                  fmtMXN(i.importe)
                )}
              </td>
              {(enPesos ? i.importes : i.cantidades).map((valor, n) => (
                <td key={n} className={`is-num mono${Number(valor) === 0 ? ' text-faint' : ''}`}>
                  {!enPesos ? fmtDelPeriodo(valor) : i.costo == null ? '—' : fmtMXN(valor)}
                </td>
              ))}
            </tr>
          ))}
          {aLaVista.length < filas.length && (
            <tr>
              <td colSpan={2 + s.periodos.length} className="text-sm">
                Se ven los {DE_ENTRADA} que más cuestan.{' '}
                <button type="button" className="btn btn--sm" onClick={() => setTodos(true)}>
                  Ver los {filas.length}
                </button>
              </td>
            </tr>
          )}
        </TablaDePeriodos>
      </div>
    </div>
  );
}

function Suma({ de, montos, total }: { readonly de: string; readonly montos: readonly (string | number)[]; readonly total?: number }) {
  return (
    <tr>
      <td>{de}</td>
      <td className="is-num mono">{total !== undefined && fmtMXN(total)}</td>
      {montos.map((m, i) => (
        <td key={i} className="is-num mono">
          {fmtMXN(m)}
        </td>
      ))}
    </tr>
  );
}
